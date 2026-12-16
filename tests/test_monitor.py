import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT))

import session_reader  # noqa: E402
import server  # noqa: E402
from unittest import mock  # noqa: E402


class AntigravityMonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.brain = self.root / "brain"
        self.live = self.data / "live"
        self.brain.mkdir(parents=True)
        self.live.mkdir(parents=True)
        self.env_patch = {
            "ANTIGRAVITY_MONITOR_DATA_DIR": str(self.data),
            "ANTIGRAVITY_MONITOR_BRAIN_DIR": str(self.brain),
            "ANTIGRAVITY_MONITOR_LIVE_DIR": str(self.live),
            "ANTIGRAVITY_WATCHDOG_NO_AUTOSPAWN": "1",
        }
        self._old_env = {k: os.environ.get(k) for k in self.env_patch}
        os.environ.update(self.env_patch)
        with session_reader._TRANSCRIPT_CACHE_LOCK:
            session_reader._TRANSCRIPT_CACHE.clear()

    def tearDown(self):
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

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

    def _write_transcript(self, cid: str, rows: list[dict]) -> Path:
        tdir = self.brain / cid / ".system_generated" / "logs"
        tdir.mkdir(parents=True, exist_ok=True)
        tpath = tdir / "transcript.jsonl"
        tpath.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        return tpath

    def test_hook_lifecycle_transitions(self):
        cid = "conv-hook-001"
        tpath = self.brain / cid / ".system_generated" / "logs" / "transcript.jsonl"
        self.assertEqual(self._run_hook({
            "hookEventName": "SessionStart",
            "conversationId": cid,
            "cwd": str(self.root),
            "transcriptPath": str(tpath),
        }), {})
        live_file = self.live / f"{cid}.json"
        self.assertTrue(live_file.is_file())
        data = json.loads(live_file.read_text(encoding="utf-8"))
        self.assertEqual(data["state"], "running")
        self.assertEqual(data["phase"], "starting")

        self.assertEqual(self._run_hook({
            "hookEventName": "PreInvocation",
            "conversationId": cid,
            "invocationNum": 2,
            "initialNumSteps": 5,
            "cwd": str(self.root),
        }), {})
        data = json.loads(live_file.read_text(encoding="utf-8"))
        self.assertEqual(data["state"], "running")
        self.assertEqual(data["phase"], "thinking")
        self.assertEqual(data["invocation_num"], 2)

        self.assertEqual(self._run_hook({
            "hookEventName": "Stop",
            "conversationId": cid,
            "terminationReason": "NO_TOOL_CALL",
            "fullyIdle": False,
        }), {})
        data = json.loads(live_file.read_text(encoding="utf-8"))
        self.assertEqual(data["state"], "running")
        self.assertEqual(data["phase"], "background")

        self.assertEqual(self._run_hook({
            "hookEventName": "Stop",
            "conversationId": cid,
            "terminationReason": "USER_CANCELED",
            "fullyIdle": True,
        }), {})
        data = json.loads(live_file.read_text(encoding="utf-8"))
        self.assertEqual(data["state"], "canceled")

    def test_session_parsing_cache_prefs_and_redaction(self):
        cid = "conv-parse-002"
        sub_cid = "11111111-2222-3333-4444-555555555555"
        self._write_transcript(sub_cid, [
            {
                "step_index": 0,
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>Analyze payment service</USER_REQUEST>",
                "created_at": "2026-12-02T15:01:00Z",
            },
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-3-pro",
                "content": "Analysis done",
                "created_at": "2026-12-02T15:01:05Z",
            },
        ])
        tpath = self._write_transcript(cid, [
            {
                "step_index": 0,
                "type": "USER_INPUT",
                "content": "<USER_REQUEST>Refactor order service and check API_KEY=sk-secret1234567890abcdef</USER_REQUEST>",
                "created_at": "2026-12-02T15:00:00Z",
            },
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-3-pro",
                "input_tokens": 95000,
                "cache_read_tokens": 35000,
                "output_tokens": 1200,
                "thinking": "Update steps first, then dispatch subagent.",
                "content": "",
                "created_at": "2026-12-02T15:00:02Z",
                "tool_calls": [
                    {"name": "update_focus", "args": {"focus": json.dumps("Refactoring order core")}},
                    {"name": "update_steps", "args": {"steps": json.dumps([
                        {"title": "Map dependencies", "status": "done"},
                        {"title": "Refactor core logic", "status": "in_progress"},
                    ])}},
                    {"name": "invoke_subagent", "args": {"Role": json.dumps("Code Reviewer"), "TypeName": json.dumps("research")}},
                    {"name": "run_command", "args": {"CommandLine": json.dumps("pytest -q"), "toolSummary": json.dumps("Run unit tests")}},
                ],
            },
            {"step_index": 2, "type": "GENERIC", "content": "Created At: 2026-12-02T15:00:02Z\nCompleted At: 2026-12-02T15:00:02Z\nOK"},
            {"step_index": 3, "type": "GENERIC", "content": "Created At: 2026-12-02T15:00:02Z\nCompleted At: 2026-12-02T15:00:02Z\nOK"},
            {"step_index": 4, "type": "GENERIC", "content": f"Created At: 2026-12-02T15:00:03Z\nCompleted At: 2026-12-02T15:00:04Z\nStarted subagent conversationId: {sub_cid}"},
        ])
        self._run_hook({
            "hookEventName": "PreInvocation",
            "conversationId": cid,
            "cwd": str(self.root),
            "transcriptPath": str(tpath),
            "invocationNum": 1,
            "initialNumSteps": 0,
        })

        # Custom threshold 120k should trigger compact_warning for 130k context
        saved = session_reader.save_ui_prefs({"lang": "en", "compact_threshold": 120000})
        self.assertEqual(saved["lang"], "en")
        self.assertEqual(saved["compact_threshold"], 120000)
        saved_tw = session_reader.save_ui_prefs({"lang": "zh-TW"})
        self.assertEqual(saved_tw["lang"], "zh-TW")
        saved_invalid = session_reader.save_ui_prefs({"lang": "xx-INVALID"})
        self.assertEqual(saved_invalid["lang"], "auto")

        items = session_reader.list_sessions(10)
        self.assertEqual(items[0]["session_id"], cid)
        self.assertEqual(items[0]["state"], "running")
        self.assertEqual(items[0]["phase"], "running_tools")
        self.assertEqual(items[0]["current_focus"], "Refactoring order core")
        self.assertTrue(items[0]["usage"]["compact_warning"])
        self.assertNotIn("sk-secret1234567890abcdef", items[0]["display_title"])

        # Second call hits transcript LRU cache
        with session_reader._TRANSCRIPT_CACHE_LOCK:
            self.assertGreaterEqual(len(session_reader._TRANSCRIPT_CACHE), 1)

        detail = session_reader.get_session_detail(cid)
        self.assertIsNotNone(detail)
        self.assertEqual(detail["session"]["steps_done"], 1)
        self.assertEqual(detail["session"]["steps_total"], 2)
        self.assertEqual(len(detail["subagents"]), 1)
        self.assertEqual(detail["subagents"][0]["session_id"], sub_cid)
        self.assertEqual(detail["subagents"][0]["role"], "Code Reviewer")

    def test_resilient_malformed_tokens_and_colon_password_redaction(self):
        cid = "conv-malformed-003"
        self._write_transcript(cid, [
            {"step_index": 0, "type": "USER_INPUT", "content": "password=abc:def:ghi", "created_at": "2026-12-02T16:00:00Z"},
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "input_tokens": "bad-number",
                "cache_read_tokens": None,
                "output_tokens": 50,
                "content": "ok",
                "created_at": "2026-12-02T16:00:01Z",
            },
        ])
        detail = session_reader.get_session_detail(cid)
        self.assertIsNotNone(detail)
        self.assertNotIn("def:ghi", detail["session"]["display_title"])
        self.assertEqual(detail["session"]["usage"]["output_tokens"], 50)

    def test_cross_platform_launcher_and_mcp_rpc(self):
        env = os.environ.copy()
        env.update(self.env_patch)
        doc = subprocess.run(
            ["node", str(PLUGIN_ROOT / "launcher.cjs"), "--doctor"],
            capture_output=True, text=True, env=env, timeout=15, encoding="utf-8",
        )
        self.assertEqual(doc.returncode, 0, doc.stderr + doc.stdout)
        doc_json = json.loads(doc.stdout)
        self.assertTrue(doc_json["ok"])
        self.assertEqual(doc_json["version"], "1.2.1")
        self.assertGreater(doc_json["ui_bundle"]["bytes"], 10000)

        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "ui://antigravity-monitor/monitor.html"}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "app_save_preferences", "arguments": {"lang": "zh-TW", "accent_tone": "iris"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "open_antigravity_monitor", "arguments": {"limit": 10}}},
        ]
        proc = subprocess.run(
            ["node", str(PLUGIN_ROOT / "launcher.cjs")],
            input="\n".join(json.dumps(r) for r in requests) + "\n",
            capture_output=True, text=True, env=env, timeout=15, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        responses = {json.loads(line)["id"]: json.loads(line) for line in proc.stdout.strip().splitlines()}
        self.assertEqual(responses[1]["result"]["serverInfo"]["version"], "1.2.1")
        tool_names = [t["name"] for t in responses[2]["result"]["tools"]]
        self.assertIn("open_antigravity_monitor", tool_names)
        self.assertIn("app_save_preferences", tool_names)
        self.assertIn("app_copy_clipboard", tool_names)
        self.assertIn("<!doctype html>", responses[3]["result"]["contents"][0]["text"])
        self.assertIn('<option value="zh-TW">繁體中文</option>', responses[3]["result"]["contents"][0]["text"])
        self.assertEqual(responses[4]["result"]["structuredContent"]["prefs"]["lang"], "zh-TW")
        self.assertEqual(responses[4]["result"]["structuredContent"]["prefs"]["accent_tone"], "iris")
        self.assertIn("prefs", responses[5]["result"]["structuredContent"])

    def test_app_copy_clipboard_dispatch_and_validation(self):
        with mock.patch.object(server, "copy_to_clipboard", return_value=(True, "mock")) as mocked:
            res = server._call_tool({"name": "app_copy_clipboard", "arguments": {"text": "/compact"}})
        mocked.assert_called_once_with("/compact")
        self.assertTrue(res["structuredContent"]["ok"])
        self.assertEqual(res["structuredContent"]["backend"], "mock")

        with self.assertRaises(server.RpcError):
            server._call_tool({"name": "app_copy_clipboard", "arguments": {"text": ""}})
        with self.assertRaises(server.RpcError):
            server._call_tool({"name": "app_copy_clipboard", "arguments": {"text": "x" * (server.MAX_CLIPBOARD_CHARS + 1)}})


if __name__ == "__main__":
    unittest.main()
