import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

import watchdog  # noqa: E402


class FakeMihomoClient:
    def __init__(self, node: str = "Proxy-Node-01", group: str = "Proxy", reachable: bool = True):
        self.node = node
        self.group = group
        self.reachable = reachable
        self.conns: list[dict] = []
        self.closed_ids: list[str] = []

    def resolve_endpoint(self, cfg=None):
        if cfg and cfg.get("proxy_mode") == "disabled":
            return "", "", "disabled"
        return "http://127.0.0.1:9090", "", "mock"

    def get_proxy_info(self, preferred_group: str = "", conns=None, cfg=None):
        if not self.reachable:
            raise OSError("connection refused")
        if conns:
            chains = conns[0].get("chains") or []
            if chains:
                return {
                    "proxy_group": chains[-1] if len(chains) > 1 else self.group,
                    "proxy_type": "Auto",
                    "current_node": chains[0],
                    "candidates": [chains[0]],
                }
        return {
            "proxy_group": preferred_group or self.group,
            "proxy_type": "Selector",
            "current_node": self.node,
            "candidates": [self.node],
        }

    def get_target_connections(self, cfg=None):
        if not self.reachable:
            raise OSError("connection refused")
        return list(self.conns)

    def close_connection(self, conn_id: str, cfg=None) -> bool:
        self.closed_ids.append(conn_id)
        self.conns = [c for c in self.conns if c["id"] != conn_id]
        return True


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.live = self.data / "live"
        self.brain = self.root / "brain"
        self.ls_log = self.root / "language_server.log"
        self.live.mkdir(parents=True)
        self.brain.mkdir(parents=True)
        self.ls_log.write_text("", encoding="utf-8")

        self.env_patch = {
            "ANTIGRAVITY_MONITOR_DATA_DIR": str(self.data),
            "ANTIGRAVITY_MONITOR_LIVE_DIR": str(self.live),
            "ANTIGRAVITY_MONITOR_BRAIN_DIR": str(self.brain),
            "ANTIGRAVITY_LS_LOG": str(self.ls_log),
            "ANTIGRAVITY_WATCHDOG_NO_AUTOSPAWN": "1",
        }
        self._cleared_env_keys = (
            "AGY_LLM_GATEWAY_PROXY_URL",
            "AGY_LLM_GATEWAY_CA_CERT",
            "AGY_CA_CERT",
        )
        self._old_env = {k: os.environ.get(k) for k in (*self.env_patch.keys(), *self._cleared_env_keys)}
        for k in self._cleared_env_keys:
            os.environ.pop(k, None)
        os.environ.update(self.env_patch)
        watchdog.save_config({
            "enabled": True,
            "auto_break_zombie": True,
            "auto_continue_on_error": True,
            "stall_threshold_sec": 75,
            "downlink_idle_sec": 60,
            "max_breaks_per_turn": 2,
            "max_stop_retries": 2,
            "break_cooldown_sec": 45,
            "notify_desktop": False,
            "proxy_mode": "auto",
        })

    def tearDown(self):
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def _iso(self, ts: float) -> str:
        return dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).isoformat().replace("+00:00", "Z")

    def _write_live_thinking(self, cid: str, started_ts: float, tpath: Path, inv: int = 1):
        rec = {
            "conversation_id": cid,
            "state": "running",
            "phase": "thinking",
            "phase_started_at": self._iso(started_ts),
            "turn_started_at": self._iso(started_ts),
            "updated_at": self._iso(started_ts),
            "invocation_num": inv,
            "transcript_path": str(tpath),
        }
        (self.live / f"{cid}.json").write_text(json.dumps(rec), encoding="utf-8")

    def _write_transcript(self, cid: str, rows: list[dict], mtime: float) -> Path:
        tdir = self.brain / cid / ".system_generated" / "logs"
        tdir.mkdir(parents=True, exist_ok=True)
        tpath = tdir / "transcript.jsonl"
        tpath.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        os.utime(tpath, (mtime, mtime))
        return tpath

    def _run_hook(self, payload: dict) -> dict:
        env = os.environ.copy()
        env.update(self.env_patch)
        proc = subprocess.run(
            ["node", str(PLUGIN_ROOT / "hook_telemetry.cjs")],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            env=env,
            timeout=10,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip())

    def test_standby_mode_without_proxy_and_secret_redaction(self):
        watchdog.save_config({"proxy_mode": "auto", "controller_secret": "super-secret-token"})
        pub = watchdog.public_config()
        self.assertNotIn("controller_secret", pub)
        self.assertTrue(pub["has_secret"])

        cli = FakeMihomoClient(reachable=False)
        eng = watchdog.WatchdogEngine(client=cli)
        snap = eng.tick(now=1_760_000_000.0, write_disk=False)
        self.assertFalse(snap["proxy_ok"])
        self.assertEqual(snap["status_level"], "standby")
        self.assertNotIn("controller_secret", snap["config"])

    def test_loopback_validation_and_auto_mode_ignores_stale_url(self):
        # Non-loopback / malformed URLs must be rejected
        self.assertEqual(watchdog._normalize_controller_url("http://evil.example.com:9090"), "")
        self.assertEqual(watchdog._normalize_controller_url("http://user:pass@127.0.0.1:9090"), "")
        self.assertEqual(watchdog._normalize_controller_url("http://127.0.0.1:9090?foo=1"), "")
        self.assertEqual(watchdog._normalize_controller_url("127.0.0.1:9090"), "http://127.0.0.1:9090")
        self.assertEqual(watchdog._sanitize_secret("abc\r\nX-Injected: 1"), "abcX-Injected: 1")

        # Switching back to auto must NOT keep using stale controller_url
        watchdog.save_config({
            "proxy_mode": "auto",
            "controller_url": "http://127.0.0.1:19999",
        })
        cli = watchdog.MihomoClient()
        url, _, src = cli.resolve_endpoint()
        self.assertNotEqual(src, "custom")
        self.assertNotEqual(url, "http://127.0.0.1:19999")

    def test_auto_infer_node_from_connection_chains(self):
        t0 = 1_760_000_000.0
        cli = FakeMihomoClient()
        cli.conns = [{
            "id": "c-chain",
            "host": "daily-cloudcode-pa.googleapis.com",
            "upload": 1024,
            "download": 2048,
            "chains": ["SG-Direct-02", "MyCustomGroup"],
        }]
        eng = watchdog.WatchdogEngine(client=cli)
        snap = eng.tick(now=t0, write_disk=False)
        self.assertTrue(snap["proxy_ok"])
        self.assertEqual(snap["current_node"], "SG-Direct-02")
        self.assertEqual(snap["proxy_group"], "MyCustomGroup")

    def test_no_false_positive_when_downlink_active_or_running_tools(self):
        t0 = 1_760_000_000.0
        cid = "conv-healthy-01"
        tpath = self._write_transcript(cid, [{"type": "USER_INPUT", "status": "DONE"}], mtime=t0)
        self._write_live_thinking(cid, t0, tpath)

        cli = FakeMihomoClient()
        cli.conns = [{"id": "c-1", "host": "daily-cloudcode-pa.googleapis.com", "upload": 4096, "download": 100}]
        eng = watchdog.WatchdogEngine(client=cli)

        eng.tick(now=t0, write_disk=False)
        cli.conns[0]["download"] = 250
        eng.tick(now=t0 + 50, write_disk=False)
        # Long streaming response (> stall_threshold_sec & > downlink_idle_sec) with active downlink
        # must stay green ("ok") and never flag stalled/danger.
        cli.conns[0]["download"] = 900
        snap = eng.tick(now=t0 + 90, write_disk=False)
        self.assertEqual(cli.closed_ids, [])
        self.assertEqual(snap["action_taken"], "")
        self.assertEqual(snap["status_level"], "ok")
        self.assertEqual(snap["stalled_count"], 0)
        self.assertEqual(len(snap["thinking_sessions"]), 1)
        self.assertFalse(snap["thinking_sessions"][0]["stalled"])

        self._write_transcript(
            cid,
            [{"type": "PLANNER_RESPONSE", "status": "DONE", "tool_calls": [{"name": "run_command"}]}],
            mtime=t0,
        )
        snap2 = eng.tick(now=t0 + 140, write_disk=False)
        self.assertEqual(cli.closed_ids, [])
        self.assertEqual(snap2["thinking_sessions"], [])

    def test_no_false_positive_during_safety_monitor(self):
        t0 = 1_760_000_000.0
        cid = "conv-mon-02"
        tpath = self._write_transcript(cid, [{"type": "USER_INPUT", "status": "DONE"}], mtime=t0)
        self._write_live_thinking(cid, t0, tpath)
        self.ls_log.write_text(
            "I1203 01:20:00.000000 1 llm_monitor.go:859] LLM Monitor severe_internal_risks_agy: Calling LLM\n",
            encoding="utf-8",
        )
        os.utime(self.ls_log, (t0 + 95, t0 + 95))

        cli = FakeMihomoClient()
        cli.conns = [{"id": "c-mon", "host": "daily-cloudcode-pa.googleapis.com", "upload": 5000, "download": 200}]
        eng = watchdog.WatchdogEngine(client=cli)
        eng.tick(now=t0, write_disk=False)
        snap = eng.tick(now=t0 + 100, write_disk=False)
        self.assertTrue(snap["monitor_busy"])
        self.assertEqual(cli.closed_ids, [])

    def test_auto_break_true_zombie_with_cooldown_and_cap(self):
        t0 = 1_760_000_000.0
        cid = "conv-zombie-03"
        tpath = self._write_transcript(cid, [{"type": "USER_INPUT", "status": "DONE"}], mtime=t0)
        self._write_live_thinking(cid, t0, tpath)

        cli = FakeMihomoClient()
        cli.conns = [{"id": "c-dead-1", "host": "daily-cloudcode-pa.googleapis.com", "upload": 120000, "download": 312}]
        eng = watchdog.WatchdogEngine(client=cli)

        eng.tick(now=t0, write_disk=True)
        snap1 = eng.tick(now=t0 + 80, write_disk=True)
        self.assertEqual(cli.closed_ids, ["c-dead-1"])
        self.assertEqual(snap1["stats"]["auto_breaks"], 1)
        self.assertIn("closed 1 zombie connection", snap1["action_taken"])

        cli.conns = [{"id": "c-dead-2", "host": "daily-cloudcode-pa.googleapis.com", "upload": 120000, "download": 312}]
        eng.tick(now=t0 + 85, write_disk=True)
        eng.tick(now=t0 + 100, write_disk=True)
        self.assertEqual(cli.closed_ids, ["c-dead-1"])

        snap2 = eng.tick(now=t0 + 150, write_disk=True)
        self.assertEqual(cli.closed_ids, ["c-dead-1", "c-dead-2"])
        self.assertEqual(snap2["stats"]["auto_breaks"], 2)

        cli.conns = [{"id": "c-dead-3", "host": "daily-cloudcode-pa.googleapis.com", "upload": 120000, "download": 312}]
        eng.tick(now=t0 + 155, write_disk=True)
        eng.tick(now=t0 + 230, write_disk=True)
        self.assertEqual(cli.closed_ids, ["c-dead-1", "c-dead-2"])

    def test_manual_break_connections(self):
        t0 = 1_760_000_000.0
        cli = FakeMihomoClient()
        cli.conns = [
            {"id": "c-m1", "host": "daily-cloudcode-pa.googleapis.com", "upload": 100, "download": 200},
            {"id": "c-m2", "host": "daily-cloudcode-pa.googleapis.com", "upload": 300, "download": 400},
        ]
        eng = watchdog.WatchdogEngine(client=cli)
        eng.tick(now=t0, write_disk=True)

        res = watchdog.manual_break_connections(client=cli)
        self.assertTrue(res["ok"])
        self.assertEqual(res["closed"], 2)
        self.assertEqual(cli.closed_ids, ["c-m1", "c-m2"])

        # Subsequent daemon ticks must preserve manual_breaks & last_break_at instead of resetting to 0
        snap_after = eng.tick(now=t0 + 5, write_disk=True)
        self.assertEqual(snap_after["stats"]["manual_breaks"], 1)
        self.assertIsNotNone(snap_after["stats"]["last_break_at"])

    def test_stop_hook_auto_continue_for_network_errors_only(self):
        cid = "conv-stop-04"
        self.assertEqual(self._run_hook({"hookEventName": "PreInvocation", "conversationId": cid}), {})

        out1 = self._run_hook({
            "hookEventName": "Stop",
            "conversationId": cid,
            "terminationReason": "ERROR",
            "error": "API error: stream reading error: unexpected EOF",
        })
        self.assertEqual(out1.get("decision"), "continue")
        self.assertIn("1/2", out1.get("reason", ""))

        out2 = self._run_hook({
            "hookEventName": "Stop",
            "conversationId": cid,
            "terminationReason": "ERROR",
            "error": "write tcp 127.0.0.1->127.0.0.1:7890: use of closed network connection",
        })
        self.assertEqual(out2.get("decision"), "continue")
        self.assertIn("2/2", out2.get("reason", ""))

        out3 = self._run_hook({
            "hookEventName": "Stop",
            "conversationId": cid,
            "terminationReason": "ERROR",
            "error": "stream reading error: unexpected EOF",
        })
        self.assertEqual(out3, {})

        cid2 = "conv-stop-05"
        self._run_hook({"hookEventName": "PreInvocation", "conversationId": cid2})
        self.assertEqual(
            self._run_hook({
                "hookEventName": "Stop",
                "conversationId": cid2,
                "terminationReason": "USER_CANCELED",
                "error": "unexpected EOF",
            }),
            {},
        )

        cid3 = "conv-stop-06"
        self._run_hook({"hookEventName": "PreInvocation", "conversationId": cid3})
        self.assertEqual(
            self._run_hook({
                "hookEventName": "Stop",
                "conversationId": cid3,
                "terminationReason": "ERROR",
                "error": "RESOURCE_EXHAUSTED: quota exceeded",
            }),
            {},
        )

    def test_mcp_watchdog_save_config_and_redaction(self):
        env = os.environ.copy()
        env.update(self.env_patch)
        proc = subprocess.Popen(
            [sys.executable, str(PLUGIN_ROOT / "server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
            encoding="utf-8",
        )
        assert proc.stdin and proc.stdout

        def rpc(req: dict) -> dict:
            proc.stdin.write(json.dumps(req) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            self.assertTrue(line, "empty RPC response")
            return json.loads(line)["result"]

        try:
            rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
            r2 = rpc({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "app_watchdog_action",
                    "arguments": {
                        "action": "save_config",
                        "proxy_mode": "disabled",
                        "controller_secret": "my-secret-123",
                        "threshold_sec": 150,
                        "respect_external_gateway": False,
                    },
                },
            })
            cfg = r2["structuredContent"]["watchdog"]["config"]
            self.assertEqual(cfg["proxy_mode"], "disabled")
            self.assertEqual(cfg["stall_threshold_sec"], 150)
            self.assertFalse(cfg["respect_external_gateway"])
            self.assertTrue(cfg["has_secret"])
            self.assertNotIn("controller_secret", cfg)
            self.assertEqual(r2["structuredContent"]["watchdog"]["status_level"], "standby")
        finally:
            proc.stdin.close()
            err_text = proc.stderr.read() if proc.stderr else ""
            proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
            proc.wait(timeout=10)
            self.assertEqual(proc.returncode, 0, err_text)

    def test_external_gateway_clue_mutes_auto_break_and_warns_manual_break(self):
        t0 = 1_760_000_000.0
        cid = "conv-ext-gw-01"
        tpath = self._write_transcript(cid, [{"type": "USER_INPUT", "status": "DONE"}], mtime=t0)
        self._write_live_thinking(cid, t0, tpath)

        os.environ["AGY_LLM_GATEWAY_PROXY_URL"] = "http://user:secret@127.0.0.1:18765/proxy?token=xyz"
        os.environ["AGY_CA_CERT"] = "/tmp/local-ca.pem"

        cli = FakeMihomoClient()
        cli.conns = [{"id": "c-h2-pool", "host": "daily-cloudcode-pa.googleapis.com", "upload": 4096, "download": 512}]
        eng = watchdog.WatchdogEngine(client=cli)

        eng.tick(now=t0, write_disk=False)
        snap = eng.tick(now=t0 + 90, write_disk=False)
        ext = snap["external_gateway"]
        self.assertTrue(ext["detected"])
        self.assertEqual(ext["proxy_hint"], "http://127.0.0.1:18765")
        self.assertTrue(ext["has_custom_ca"])
        self.assertEqual(ext["source"], "env")
        self.assertTrue(ext["auto_break_muted"])
        self.assertEqual(cli.closed_ids, [])
        self.assertEqual(snap["status_level"], "ok")

        res = watchdog.manual_break_connections(client=cli)
        self.assertTrue(res["ok"])
        self.assertEqual(res["closed"], 1)
        self.assertIn("http://127.0.0.1:18765", res["message"])
        self.assertIn("concurrent streams", res["message"])

        # Disabling the coexistence guard restores auto-break behavior
        watchdog.save_config({"respect_external_gateway": False})
        cli.conns = [{"id": "c-h2-pool-2", "host": "daily-cloudcode-pa.googleapis.com", "upload": 4096, "download": 512}]
        eng2 = watchdog.WatchdogEngine(client=cli)
        eng2.tick(now=t0, write_disk=False)
        snap2 = eng2.tick(now=t0 + 90, write_disk=False)
        self.assertFalse(snap2["external_gateway"]["auto_break_muted"])
        self.assertEqual(cli.closed_ids, ["c-h2-pool", "c-h2-pool-2"])

    def test_external_gateway_clue_detected_from_hook_session_file(self):
        cid = "conv-hook-gw-01"
        env = os.environ.copy()
        env.update(self.env_patch)
        env["AGY_LLM_GATEWAY_PROXY_URL"] = "http://secret:pass@127.0.0.1:18765/v1?a=1"
        env["AGY_LLM_GATEWAY_CA_CERT"] = "C:\\temp\\ca.pem"
        proc = subprocess.run(
            ["node", str(PLUGIN_ROOT / "hook_telemetry.cjs")],
            input=json.dumps({"hookEventName": "PreInvocation", "conversationId": cid}),
            text=True,
            capture_output=True,
            env=env,
            timeout=10,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

        # Sidecar process itself has no AGY_LLM_GATEWAY_PROXY_URL in os.environ
        cli = FakeMihomoClient()
        eng = watchdog.WatchdogEngine(client=cli)
        snap = eng.tick(write_disk=False)
        self.assertTrue(snap["external_gateway"]["detected"])
        self.assertEqual(snap["external_gateway"]["proxy_hint"], "http://127.0.0.1:18765")
        self.assertTrue(snap["external_gateway"]["has_custom_ca"])
        self.assertEqual(snap["external_gateway"]["source"], "session")
        self.assertTrue(snap["external_gateway"]["auto_break_muted"])

        # A newer session without the gateway env clears the stale clue
        cid2 = "conv-hook-gw-02"
        rec = json.loads((self.live / f"{cid}.json").read_text(encoding="utf-8"))
        rec["updated_at"] = self._iso(1_760_000_000.0)
        (self.live / f"{cid}.json").write_text(json.dumps(rec), encoding="utf-8")
        self._run_hook({"hookEventName": "PreInvocation", "conversationId": cid2})
        snap2 = eng.tick(write_disk=False)
        self.assertFalse(snap2["external_gateway"]["detected"])

    def test_short_idle_eof_diagnosis_thresholds(self):
        t_now = 1_760_000_500.0
        # 1 short-idle EOF alone must NOT trigger suspected_short_idle
        events_single = [
            {"ts": self._iso(t_now - 60), "kind": "stop_continue", "conversation_id": "c1", "phase_elapsed_sec": 34.2},
            {"ts": self._iso(t_now - 50), "kind": "net_eof", "conversation_id": "c1", "phase_elapsed_sec": 5.0},
            {"ts": self._iso(t_now - 40), "kind": "net_eof", "conversation_id": "c1", "phase_elapsed_sec": 120.0},
        ]
        diag1 = watchdog._analyze_short_idle_eof(events_single, t_now)
        self.assertFalse(diag1["suspected_short_idle"])
        self.assertEqual(diag1["short_idle_eof_count_30m"], 1)
        self.assertEqual(diag1["recent_eof_count_30m"], 3)

        # >=2 short-idle EOFs within 30m (20s-75s) triggers diagnosis
        events_multi = [
            {"ts": self._iso(t_now - 300), "kind": "stop_continue", "conversation_id": "c1", "phase_elapsed_sec": 31.5},
            {"ts": self._iso(t_now - 120), "kind": "net_eof", "conversation_id": "c2", "phase_elapsed_sec": 58.7},
            {"ts": self._iso(t_now - 2400), "kind": "net_eof", "conversation_id": "c3", "phase_elapsed_sec": 35.0},
        ]
        diag2 = watchdog._analyze_short_idle_eof(events_multi, t_now)
        self.assertTrue(diag2["suspected_short_idle"])
        self.assertEqual(diag2["short_idle_eof_count_30m"], 2)
        self.assertEqual(diag2["recent_eof_count_30m"], 2)
        self.assertEqual(diag2["affected_sessions"], 2)
        self.assertEqual(diag2["last_phase_sec"], 58.7)

    def test_hook_records_phase_elapsed_and_net_eof_after_retry_cap(self):
        cid = "conv-short-eof-hook"
        self._run_hook({"hookEventName": "PreInvocation", "conversationId": cid})
        # Backdate phase_started_at by 38 seconds so Stop computes ~38s elapsed
        live_file = self.live / f"{cid}.json"
        rec = json.loads(live_file.read_text(encoding="utf-8"))
        rec["phase_started_at"] = self._iso(dt.datetime.now(dt.timezone.utc).timestamp() - 38.0)
        rec["auto_continue_count"] = 2
        live_file.write_text(json.dumps(rec), encoding="utf-8")

        out = self._run_hook({
            "hookEventName": "Stop",
            "conversationId": cid,
            "terminationReason": "ERROR",
            "error": "stream reading error: unexpected EOF",
        })
        self.assertEqual(out, {})
        evs = watchdog.load_recent_events(10)
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0]["kind"], "net_eof")
        self.assertGreaterEqual(evs[0]["phase_elapsed_sec"], 30.0)
        self.assertLessEqual(evs[0]["phase_elapsed_sec"], 50.0)


if __name__ == "__main__":
    unittest.main()
