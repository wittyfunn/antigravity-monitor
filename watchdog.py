"""Antigravity Watchdog — Cross-platform anti-freeze engine (Python stdlib only).

Closed-loop safety design:
1. Reads live hook telemetry to identify active sessions in the `thinking` phase;
2. Cross-checks transcript.jsonl tail & mtime so tool-execution turns are never touched;
3. Optionally connects to a local Mihomo / Clash Meta controller API (auto-detected across
   Clash Party, Clash Verge Rev, Clash Nyanpasu, FlClash, ~/.config/mihomo, or custom URL)
   to monitor downlink bytes on Google Antigravity API connections;
4. Only when a session stalls in `thinking`, all target connections stay at +0B downlink,
   and no cloud safety monitor evaluation is in progress, closes the zombie TCP connection
   via `DELETE /connections/{id}` to trigger Antigravity's native retry.

Users without Mihomo/Clash still get universal Stop-hook EOF auto-resume cleanly in standby mode.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

TARGET_HOSTS = (
    "daily-cloudcode-pa.googleapis.com",
    "cloudcode-pa.googleapis.com",
)
FALLBACK_GROUP_NAMES = (
    "Proxies",
    "Proxy",
    "PROXY",
    "🚀 节点选择",
    "🔰 节点选择",
    "节点选择",
    "GLOBAL",
)
DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "auto_break_zombie": True,
    "auto_continue_on_error": True,
    "stall_threshold_sec": 135,
    "downlink_idle_sec": 120,
    "max_breaks_per_turn": 2,
    "max_stop_retries": 2,
    "break_cooldown_sec": 45,
    "notify_desktop": True,
    "respect_external_gateway": True,
    "proxy_mode": "auto",  # auto | custom | disabled
    "controller_url": "",
    "controller_secret": "",
    "proxy_group": "",
}
ERROR_LOG_PAT = re.compile(
    r"(unexpected EOF|streamGenerateContent\?alt=sse\": EOF|loadCodeAssist\": EOF|fetchUserInfo\": EOF|"
    r"use of closed network connection|stream idle timeout|connection reset by peer)",
    re.I,
)
SECRET_RE = re.compile(r"^\s*secret:\s*([^\r\n#]+)", re.M)
CTRL_RE = re.compile(r"^\s*external-controller:\s*([^\r\n#]+)", re.M)


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def parse_iso(value: Any) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return None


def data_dir() -> Path:
    env = os.environ.get("ANTIGRAVITY_MONITOR_DATA_DIR")
    if env:
        return Path(env).resolve()
    live_env = os.environ.get("ANTIGRAVITY_MONITOR_LIVE_DIR")
    if live_env:
        return Path(live_env).resolve().parent
    return Path.home() / ".gemini" / "antigravity-monitor"


def live_dir() -> Path:
    env = os.environ.get("ANTIGRAVITY_MONITOR_LIVE_DIR")
    if env:
        return Path(env).resolve()
    return data_dir() / "live"


def brain_dir() -> Path:
    env = os.environ.get("ANTIGRAVITY_MONITOR_BRAIN_DIR")
    if env:
        return Path(env).resolve()
    return Path.home() / ".gemini" / "antigravity" / "brain"


def ls_log_path() -> Path:
    env = os.environ.get("ANTIGRAVITY_LS_LOG")
    if env:
        return Path(env).resolve()
    sys_name = platform.system()
    if sys_name == "Windows":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "Antigravity" / "logs" / "language_server.log"
    if sys_name == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Antigravity" / "logs" / "language_server.log"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "Antigravity" / "logs" / "language_server.log"


def discover_mihomo_config_candidates() -> list[tuple[str, Path]]:
    """Return ordered (client_label, config_path) candidates across Windows, macOS, and Linux."""
    candidates: list[tuple[str, Path]] = []
    env_dir = os.environ.get("MIHOMO_PARTY_DIR")
    if env_dir:
        base = Path(env_dir).resolve()
        for rel in ("work/config.yaml", "mihomo.yaml", "config.yaml"):
            candidates.append(("Mihomo (env)", base / rel))

    sys_name = platform.system()
    home = Path.home()
    if sys_name == "Windows":
        appdata = Path(os.environ["APPDATA"]) if os.environ.get("APPDATA") else home / "AppData" / "Roaming"
        roots = [
            ("Clash Party", appdata / "mihomo-party", ("work/config.yaml", "mihomo.yaml")),
            ("Clash Verge Rev", appdata / "io.github.clash-verge-rev.clash-verge-rev", ("clash-verge.yaml", "config.yaml")),
            ("Clash Nyanpasu", appdata / "clash-nyanpasu", ("clash-config.yaml", "config.yaml")),
            ("FlClash", appdata / "flclash", ("config.yaml",)),
            ("Mihomo", home / ".config" / "mihomo", ("config.yaml",)),
        ]
    elif sys_name == "Darwin":
        app_sup = home / "Library" / "Application Support"
        roots = [
            ("Clash Party", app_sup / "mihomo-party", ("work/config.yaml", "mihomo.yaml")),
            ("Clash Verge Rev", app_sup / "io.github.clash-verge-rev.clash-verge-rev", ("clash-verge.yaml", "config.yaml")),
            ("Clash Nyanpasu", app_sup / "clash-nyanpasu", ("clash-config.yaml", "config.yaml")),
            ("Mihomo", home / ".config" / "mihomo", ("config.yaml",)),
            ("Clash", home / ".config" / "clash", ("config.yaml",)),
        ]
    else:
        xdg_cfg = Path(os.environ["XDG_CONFIG_HOME"]) if os.environ.get("XDG_CONFIG_HOME") else home / ".config"
        xdg_data = Path(os.environ["XDG_DATA_HOME"]) if os.environ.get("XDG_DATA_HOME") else home / ".local" / "share"
        roots = [
            ("Clash Party", xdg_cfg / "mihomo-party", ("work/config.yaml", "mihomo.yaml")),
            ("Clash Verge Rev", xdg_data / "io.github.clash-verge-rev.clash-verge-rev", ("clash-verge.yaml", "config.yaml")),
            ("Clash Nyanpasu", xdg_cfg / "clash-nyanpasu", ("clash-config.yaml", "config.yaml")),
            ("Mihomo", xdg_cfg / "mihomo", ("config.yaml",)),
            ("Clash", xdg_cfg / "clash", ("config.yaml",)),
        ]

    for label, root, rels in roots:
        for rel in rels:
            candidates.append((label, root / rel))
    return candidates


def config_path() -> Path:
    return data_dir() / "watchdog_config.json"


def state_path() -> Path:
    return data_dir() / "watchdog_state.json"


def events_path() -> Path:
    return data_dir() / "watchdog_events.jsonl"


def pid_path() -> Path:
    return data_dir() / "watchdog.pid"


def _atomic_write_json(path: Path, payload: dict[str, Any], restricted: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp"
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if restricted and os.name != "nt":
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
        os.replace(tmp, path)
        if restricted and os.name != "nt":
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _clamp_int(val: Any, default: int, lo: int, hi: int) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return default
    return max(lo, min(hi, int(val)))


def _sanitize_secret(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", raw).strip()
    return cleaned[:256]


def _normalize_controller_url(raw: Any) -> str:
    """Validate and normalize a local loopback HTTP controller URL (prevents SSRF & secret leaks)."""
    if not isinstance(raw, str):
        return ""
    s = re.sub(r"[\x00-\x1f\x7f]", "", raw).strip()
    if not s:
        return ""
    if s.startswith(":"):
        s = "127.0.0.1" + s
    if not s.startswith(("http://", "https://")):
        s = "http://" + s
    try:
        parsed = urllib.parse.urlsplit(s)
    except ValueError:
        return ""
    if parsed.scheme != "http" or parsed.username or parsed.password or parsed.query or parsed.fragment:
        return ""
    host = (parsed.hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1"):
        return ""
    try:
        port = parsed.port
    except ValueError:
        return ""
    if port is not None and not (1 <= port <= 65535):
        return ""
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc = f"{netloc}:{port}"
    return f"http://{netloc}"[:200]


def _sanitize_gateway_proxy_hint(raw: Any) -> str:
    """Redact an external gateway proxy URL down to scheme://host[:port] with no credentials/path/query."""
    if not isinstance(raw, str):
        return ""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", raw).strip()
    if not cleaned:
        return ""
    candidate = cleaned if "://" in cleaned else f"http://{cleaned}"
    try:
        parsed = urllib.parse.urlsplit(candidate)
    except ValueError:
        return ""
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https", "socks5", "socks4", "socks"):
        return ""
    host = (parsed.hostname or "").lower()
    if not host:
        return ""
    try:
        port = parsed.port
    except ValueError:
        return ""
    if port is not None and not (1 <= port <= 65535):
        return ""
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc = f"{netloc}:{port}"
    return f"{scheme}://{netloc}"[:120]


def _detect_external_gateway_clue(now: float, cfg: dict[str, Any]) -> dict[str, Any]:
    """Detect whether Antigravity is configured with an external gateway proxy (config clue only)."""
    env_hint = _sanitize_gateway_proxy_hint(os.environ.get("AGY_LLM_GATEWAY_PROXY_URL") or "")
    env_ca = bool(
        (os.environ.get("AGY_LLM_GATEWAY_CA_CERT") or "").strip()
        or (os.environ.get("AGY_CA_CERT") or "").strip()
    )
    proxy_hint = env_hint
    has_ca = env_ca
    source = "env" if env_hint else ""

    if not proxy_hint:
        ld = live_dir()
        if ld.is_dir():
            newest_ts = -1.0
            for fp in ld.glob("*.json"):
                try:
                    rec = json.loads(fp.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(rec, dict):
                    continue
                upd = parse_iso(rec.get("updated_at"))
                if upd is None or (now - upd) > 1800.0 or upd < newest_ts:
                    continue
                hint = _sanitize_gateway_proxy_hint(rec.get("external_gateway_proxy") or "")
                newest_ts = upd
                if hint:
                    proxy_hint = hint
                    has_ca = bool(rec.get("external_gateway_has_ca"))
                    source = "session"
                else:
                    proxy_hint = ""
                    has_ca = False
                    source = ""

    detected = bool(proxy_hint)
    auto_break_muted = bool(detected and cfg.get("respect_external_gateway", True))
    return {
        "detected": detected,
        "proxy_hint": proxy_hint,
        "has_custom_ca": has_ca,
        "source": source,
        "auto_break_muted": auto_break_muted,
    }


def _analyze_short_idle_eof(events: list[dict[str, Any]], now: float) -> dict[str, Any]:
    """Aggregate recent network EOFs to surface suspected short-idle proxy timeouts without over-claiming."""
    window_sec = 1800.0
    recent_eof = 0
    short_idle_eof = 0
    sessions: set[str] = set()
    last_phase_sec: float | None = None

    for ev in events:
        if ev.get("kind") not in ("stop_continue", "net_eof"):
            continue
        ts = parse_iso(ev.get("ts"))
        if ts is None or not (0.0 <= (now - ts) <= window_sec):
            continue
        recent_eof += 1
        elapsed = ev.get("phase_elapsed_sec")
        if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool):
            sec = float(elapsed)
            if 20.0 <= sec <= 75.0:
                short_idle_eof += 1
                last_phase_sec = round(sec, 1)
                cid = ev.get("conversation_id")
                if isinstance(cid, str) and cid:
                    sessions.add(cid)

    return {
        "suspected_short_idle": short_idle_eof >= 2,
        "short_idle_eof_count_30m": short_idle_eof,
        "recent_eof_count_30m": recent_eof,
        "affected_sessions": len(sessions),
        "last_phase_sec": last_phase_sec,
    }


def load_config() -> dict[str, Any]:
    raw: dict[str, Any] = {}
    p = config_path()
    if p.is_file():
        try:
            parsed = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                raw = parsed
        except (OSError, ValueError):
            pass
    cfg = dict(DEFAULT_CONFIG)
    for k in ("enabled", "auto_break_zombie", "auto_continue_on_error", "respect_external_gateway"):
        if isinstance(raw.get(k), bool):
            cfg[k] = raw[k]
    if isinstance(raw.get("notify_desktop"), bool):
        cfg["notify_desktop"] = raw["notify_desktop"]
    elif isinstance(raw.get("notify_windows"), bool):
        cfg["notify_desktop"] = raw["notify_windows"]

    pm = raw.get("proxy_mode")
    if isinstance(pm, str) and pm in ("auto", "custom", "disabled"):
        cfg["proxy_mode"] = pm

    cfg["controller_url"] = _normalize_controller_url(raw.get("controller_url") or "")
    cfg["controller_secret"] = _sanitize_secret(raw.get("controller_secret") or "")
    grp = raw.get("proxy_group")
    cfg["proxy_group"] = grp.strip()[:120] if isinstance(grp, str) else ""

    cfg["stall_threshold_sec"] = _clamp_int(raw.get("stall_threshold_sec"), DEFAULT_CONFIG["stall_threshold_sec"], 35, 300)
    cfg["downlink_idle_sec"] = _clamp_int(raw.get("downlink_idle_sec"), DEFAULT_CONFIG["downlink_idle_sec"], 30, 240)
    if cfg["downlink_idle_sec"] > cfg["stall_threshold_sec"]:
        cfg["downlink_idle_sec"] = cfg["stall_threshold_sec"]
    cfg["max_breaks_per_turn"] = _clamp_int(raw.get("max_breaks_per_turn"), DEFAULT_CONFIG["max_breaks_per_turn"], 1, 5)
    cfg["max_stop_retries"] = _clamp_int(raw.get("max_stop_retries"), DEFAULT_CONFIG["max_stop_retries"], 0, 3)
    cfg["break_cooldown_sec"] = _clamp_int(raw.get("break_cooldown_sec"), DEFAULT_CONFIG["break_cooldown_sec"], 15, 300)
    return cfg


def public_config(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return a frontend-safe config copy with controller_secret redacted."""
    c = dict(cfg if cfg is not None else load_config())
    has_secret = bool(c.pop("controller_secret", ""))
    c["has_secret"] = has_secret
    return c


def save_config(patch: dict[str, Any]) -> dict[str, Any]:
    cur = load_config()
    merged = dict(cur)
    if patch.get("clear_secret") is True:
        merged["controller_secret"] = ""
    for k, v in patch.items():
        if k == "notify_windows" and isinstance(v, bool):
            merged["notify_desktop"] = v
        elif k == "controller_secret":
            merged["controller_secret"] = _sanitize_secret(v)
        elif k == "controller_url":
            merged["controller_url"] = _normalize_controller_url(v)
        elif k in DEFAULT_CONFIG:
            merged[k] = v
    _atomic_write_json(config_path(), merged, restricted=True)
    return load_config()


def append_event(event: dict[str, Any]) -> None:
    p = events_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": iso_now(), **event}
    try:
        with p.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def load_recent_events(limit: int = 20) -> list[dict[str, Any]]:
    p = events_path()
    if not p.is_file():
        return []
    try:
        size = p.stat().st_size
        with p.open("rb") as fp:
            if size > 65536:
                fp.seek(size - 65536)
            lines = fp.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                out.append(item)
        except ValueError:
            continue
    return out[-limit:]


def is_pid_alive(pid: int) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong(0)
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return True
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _terminate_pid(pid: int) -> None:
    if not isinstance(pid, int) or pid <= 0 or pid == os.getpid():
        return
    if os.name == "nt":
        PROCESS_TERMINATE = 0x0001
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if handle:
            try:
                ctypes.windll.kernel32.TerminateProcess(handle, 0)
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "Redirect blocked", headers, fp)


_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())


def _safe_proxy_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, urllib.error.URLError):
        return "Controller unreachable"
    if isinstance(exc, TimeoutError):
        return "Controller timed out"
    return type(exc).__name__


class MihomoClient:
    """Read-only config discovery + local Mihomo controller API (secret stays in memory)."""

    def __init__(self, base_url: str | None = None, secret: str | None = None):
        self._explicit_url = _normalize_controller_url(base_url) if base_url is not None else None
        self._explicit_secret = _sanitize_secret(secret) if secret is not None else None
        self._cached_path: str = ""
        self._cached_mtime: float = -1.0
        self._cached_url: str = ""
        self._cached_secret: str = ""
        self._cached_source: str = ""

    def resolve_endpoint(self, cfg: dict[str, Any] | None = None) -> tuple[str, str, str]:
        """Return (url, secret, source_label). Empty url means disabled."""
        if self._explicit_url is not None:
            return self._explicit_url, self._explicit_secret or "", "explicit"

        active_cfg = cfg if cfg is not None else load_config()
        mode = active_cfg.get("proxy_mode", "auto")
        if mode == "disabled":
            return "", "", "disabled"

        if mode == "custom":
            custom_url = _normalize_controller_url(active_cfg.get("controller_url") or "")
            if custom_url:
                return custom_url, _sanitize_secret(active_cfg.get("controller_secret") or ""), "custom"
            return "", "", "custom-invalid"

        env_url = _normalize_controller_url(os.environ.get("MIHOMO_CTRL_URL") or "")
        if env_url:
            return env_url, _sanitize_secret(os.environ.get("MIHOMO_SECRET", "")), "env"

        for label, p in discover_mihomo_config_candidates():
            if not p.is_file():
                continue
            try:
                st = p.stat()
                if str(p) == self._cached_path and st.st_mtime == self._cached_mtime and self._cached_url:
                    return self._cached_url, self._cached_secret, self._cached_source
                txt = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            sec_m = SECRET_RE.search(txt)
            ctrl_m = CTRL_RE.search(txt)
            sec = _sanitize_secret(sec_m.group(1).strip().strip("'\"") if sec_m else "")
            ctrl = _normalize_controller_url(ctrl_m.group(1).strip().strip("'\"") if ctrl_m else "127.0.0.1:9090")
            if not ctrl:
                continue
            self._cached_path = str(p)
            self._cached_mtime = st.st_mtime
            self._cached_url = ctrl
            self._cached_secret = sec
            self._cached_source = label
            return self._cached_url, self._cached_secret, self._cached_source

        return "http://127.0.0.1:9090", "", "default-probe"

    def _request(self, method: str, path: str, timeout: float = 3.0, cfg: dict[str, Any] | None = None) -> tuple[int, Any]:
        url, secret, _ = self.resolve_endpoint(cfg)
        if not url:
            raise OSError("Proxy watchdog disabled")
        headers = {"Authorization": f"Bearer {secret}"} if secret else {}
        req = urllib.request.Request(f"{url}{path}", headers=headers, method=method)
        with _LOCAL_OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if not raw.strip():
                return resp.status, None
            return resp.status, json.loads(raw)

    def get_proxy_info(self, preferred_group: str = "", conns: list[dict[str, Any]] | None = None, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
        _, data = self._request("GET", "/proxies", timeout=3.0, cfg=cfg)
        proxies = (data or {}).get("proxies") or {}

        # 1. Explicit user-selected group
        group_name = preferred_group.strip() if isinstance(preferred_group, str) else ""
        if group_name and group_name in proxies:
            group = proxies[group_name]
            return {
                "proxy_group": group_name,
                "proxy_type": group.get("type") or "",
                "current_node": group.get("now") or "",
                "candidates": (group.get("all") or [])[:40],
            }

        # 2. Infer real active group & exit node directly from live Google connections' chains
        if conns:
            for c in conns:
                chains = c.get("chains") or []
                if not isinstance(chains, list) or not chains:
                    continue
                exit_node = str(chains[0])
                entry_group = str(chains[-1]) if len(chains) > 1 else ""
                grp = proxies.get(entry_group) or {}
                return {
                    "proxy_group": entry_group,
                    "proxy_type": grp.get("type") or "Auto",
                    "current_node": exit_node,
                    "candidates": (grp.get("all") or [])[:40],
                }

        # 3. Common group names across mainstream Mihomo subscriptions
        for cand in FALLBACK_GROUP_NAMES:
            if cand in proxies and isinstance(proxies[cand], dict) and proxies[cand].get("now"):
                grp = proxies[cand]
                return {
                    "proxy_group": cand,
                    "proxy_type": grp.get("type") or "",
                    "current_node": grp.get("now") or "",
                    "candidates": (grp.get("all") or [])[:40],
                }

        # 4. First Selector/URLTest group pointing to a real proxy node
        for name, grp in proxies.items():
            if not isinstance(grp, dict):
                continue
            gtype = grp.get("type") or ""
            now_node = grp.get("now") or ""
            if gtype in ("Selector", "URLTest", "Fallback", "LoadBalance") and now_node and now_node not in ("DIRECT", "REJECT"):
                return {
                    "proxy_group": name,
                    "proxy_type": gtype,
                    "current_node": now_node,
                    "candidates": (grp.get("all") or [])[:40],
                }

        return {"proxy_group": "", "proxy_type": "", "current_node": "", "candidates": []}

    def get_target_connections(self, cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        _, data = self._request("GET", "/connections", timeout=3.0, cfg=cfg)
        conns = (data or {}).get("connections") or []
        hits: list[dict[str, Any]] = []
        for c in conns:
            md = c.get("metadata") or {}
            host = (md.get("host") or "").lower()
            if any(host == th or host.endswith("." + th) for th in TARGET_HOSTS):
                hits.append({
                    "id": str(c.get("id") or ""),
                    "host": host,
                    "upload": int(c.get("upload") or 0),
                    "download": int(c.get("download") or 0),
                    "start": c.get("start") or "",
                    "chains": c.get("chains") or [],
                })
        return hits

    def close_connection(self, conn_id: str, cfg: dict[str, Any] | None = None) -> bool:
        if not conn_id:
            return False
        try:
            status, _ = self._request("DELETE", f"/connections/{conn_id}", timeout=3.0, cfg=cfg)
            return 200 <= status < 300
        except (urllib.error.URLError, OSError, ValueError):
            return False


def _inspect_transcript_waiting_for_sse(transcript_path: Path, now: float) -> tuple[bool, float]:
    """Verify transcript.jsonl is truly waiting for an SSE reply, returning (waiting_for_sse, idle_sec)."""
    if not transcript_path.is_file():
        return True, 0.0
    try:
        st = transcript_path.stat()
        idle_sec = max(0.0, now - st.st_mtime)
        size = st.st_size
        with transcript_path.open("rb") as fp:
            if size > 16384:
                fp.seek(size - 16384)
            tail = fp.read().decode("utf-8", errors="replace")
    except OSError:
        return False, 0.0
    lines = [ln.strip() for ln in tail.splitlines() if ln.strip()]
    if not lines:
        return True, idle_sec
    last_obj = None
    for ln in reversed(lines):
        try:
            parsed = json.loads(ln)
            if isinstance(parsed, dict):
                last_obj = parsed
                break
        except ValueError:
            continue
    if last_obj is None:
        return True, idle_sec
    step_type = str(last_obj.get("type") or "")
    step_status = str(last_obj.get("status") or "")
    if step_status == "RUNNING":
        return False, idle_sec
    if step_type == "PLANNER_RESPONSE" and last_obj.get("tool_calls"):
        return False, idle_sec
    return True, idle_sec


def _inspect_ls_log_signals(now: float) -> tuple[bool, int]:
    """Read tail of language_server.log for active safety monitor evaluation and 15m network errors."""
    p = ls_log_path()
    if not p.is_file():
        return False, 0
    try:
        st = p.stat()
        size = st.st_size
        log_age = max(0.0, now - st.st_mtime)
        with p.open("rb") as fp:
            if size > 65536:
                fp.seek(size - 65536)
            tail = fp.read().decode("utf-8", errors="replace")
    except OSError:
        return False, 0

    lines = tail.splitlines()
    monitor_busy = False
    if log_age <= 20.0:
        last_call = -1
        last_done = -1
        for i, ln in enumerate(lines[-40:]):
            if "LLM Monitor" in ln and "Calling LLM" in ln:
                last_call = i
            elif "LLM Monitor" in ln and ("Evaluation complete" in ln or "FINISHED:" in ln):
                last_done = i
        if last_call > last_done:
            monitor_busy = True

    recent_errors = 0
    local_now = dt.datetime.now()
    for ln in lines[-300:]:
        if "http_helpers.go:787]" in ln or "Monitor sir_flash_lite FINISHED" in ln:
            continue
        if not ERROR_LOG_PAT.search(ln):
            continue
        tm = re.search(r"[IWEF](\d{2})(\d{2})\s+(\d{2}):(\d{2}):(\d{2})", ln)
        if not tm:
            continue
        try:
            ts = dt.datetime(
                local_now.year,
                int(tm.group(1)),
                int(tm.group(2)),
                int(tm.group(3)),
                int(tm.group(4)),
                int(tm.group(5)),
            )
            diff = (local_now - ts).total_seconds()
            if 0 <= diff <= 900:
                recent_errors += 1
        except ValueError:
            continue
    return monitor_busy, recent_errors


def _notify_desktop(title: str, body: str) -> None:
    safe_title = title.replace("'", "").replace('"', "").replace("\n", " ")[:80]
    safe_body = body.replace("'", "").replace('"', "").replace("\n", " ")[:200]
    sys_name = platform.system()
    try:
        if sys_name == "Windows":
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$n = New-Object System.Windows.Forms.NotifyIcon; "
                "$n.Icon = [System.Drawing.SystemIcons]::Information; "
                "$n.Visible = $true; "
                f"$n.ShowBalloonTip(4500, '{safe_title}', '{safe_body}', [System.Windows.Forms.ToolTipIcon]::Warning); "
                "Start-Sleep -Milliseconds 4800; $n.Dispose()"
            )
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
            subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
        elif sys_name == "Darwin":
            script = f'display notification "{safe_body}" with title "{safe_title}"'
            subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("notify-send"):
            subprocess.Popen(["notify-send", safe_title, safe_body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


class WatchdogEngine:
    def __init__(self, client: MihomoClient | None = None):
        self.client = client or MihomoClient()
        self.started_at = iso_now()
        self._conn_seen: dict[str, dict[str, Any]] = {}
        self._breaks_by_turn: dict[str, int] = {}
        self._last_break_ts: float = 0.0
        self._stats = self._load_initial_stats()

    def _load_initial_stats(self) -> dict[str, Any]:
        prev = read_state()
        st = prev.get("stats") if isinstance(prev.get("stats"), dict) else {}
        return {
            "auto_breaks": int(st.get("auto_breaks") or 0),
            "manual_breaks": int(st.get("manual_breaks") or 0),
            "stop_continues": int(st.get("stop_continues") or 0),
            "last_break_at": st.get("last_break_at") or None,
        }

    def _scan_thinking_sessions(
        self,
        now: float,
        cfg: dict[str, Any],
        *,
        proxy_ok: bool = False,
        downlink_idle: float = 0.0,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        ld = live_dir()
        if not ld.is_dir():
            return [], []
        active: list[dict[str, Any]] = []
        stalled: list[dict[str, Any]] = []
        stall_thr = float(cfg["stall_threshold_sec"])
        dl_thr = float(cfg["downlink_idle_sec"])
        # When Mihomo telemetry is active, only mark stalled if downlink is genuinely idle
        # so long streaming code generations (downlink actively growing) never trigger false red alarms.
        downlink_stalled = (not proxy_ok) or (downlink_idle >= dl_thr)

        for fp in sorted(ld.glob("*.json")):
            try:
                rec = json.loads(fp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(rec, dict):
                continue
            if rec.get("state") != "running" or rec.get("phase") != "thinking":
                continue
            cid = str(rec.get("conversation_id") or fp.stem)
            phase_ts = parse_iso(rec.get("phase_started_at") or rec.get("updated_at"))
            if phase_ts is None:
                continue
            thinking_sec = max(0.0, now - phase_ts)
            if thinking_sec > 900.0:
                continue
            tpath_str = rec.get("transcript_path")
            tpath = Path(tpath_str) if isinstance(tpath_str, str) and tpath_str else (
                brain_dir() / cid / ".system_generated" / "logs" / "transcript.jsonl"
            )
            waiting_sse, transcript_idle = _inspect_transcript_waiting_for_sse(tpath, now)
            if not waiting_sse:
                continue
            turn_key = f"{cid}:{rec.get('turn_started_at') or ''}:{rec.get('invocation_num') or 0}"
            is_stalled = (
                thinking_sec >= stall_thr
                and (not tpath.is_file() or transcript_idle >= dl_thr)
                and downlink_stalled
            )
            info = {
                "conversation_id": cid,
                "thinking_sec": round(thinking_sec, 1),
                "transcript_idle_sec": round(transcript_idle, 1),
                "turn_key": turn_key,
                "breaks_in_turn": self._breaks_by_turn.get(turn_key, 0),
                "stalled": is_stalled,
            }
            active.append(info)
            if is_stalled:
                stalled.append(info)
        return active, stalled

    def _update_conn_tracker(self, conns: list[dict[str, Any]], now: float) -> tuple[float, int, int]:
        live_ids = {c["id"] for c in conns if c.get("id")}
        for old_id in list(self._conn_seen):
            if old_id not in live_ids:
                del self._conn_seen[old_id]

        total_dl = 0
        total_ul = 0
        idle_candidates: list[float] = []
        for c in conns:
            cid = c["id"]
            if not cid:
                continue
            dl = int(c.get("download") or 0)
            ul = int(c.get("upload") or 0)
            total_dl += dl
            total_ul += ul
            prev = self._conn_seen.get(cid)
            if prev is None:
                self._conn_seen[cid] = {
                    "download": dl,
                    "upload": ul,
                    "first_seen": now,
                    "last_dl_change": now,
                }
                idle_candidates.append(0.0)
            else:
                if dl > prev["download"]:
                    prev["last_dl_change"] = now
                prev["download"] = dl
                prev["upload"] = ul
                idle_candidates.append(max(0.0, now - prev["last_dl_change"]))

        downlink_idle = min(idle_candidates) if idle_candidates else 0.0
        return downlink_idle, total_ul, total_dl

    def tick(self, now: float | None = None, write_disk: bool = True) -> dict[str, Any]:
        ts = time.time() if now is None else now
        cfg = load_config()
        proxy_ok = False
        proxy_source = "disabled"
        proxy_info = {"proxy_group": "", "proxy_type": "", "current_node": "", "candidates": []}
        conns: list[dict[str, Any]] = []
        proxy_error = ""

        url, _, proxy_source = self.client.resolve_endpoint(cfg)
        if url:
            try:
                conns = self.client.get_target_connections(cfg=cfg)
                proxy_info = self.client.get_proxy_info(
                    preferred_group=cfg.get("proxy_group", ""),
                    conns=conns,
                    cfg=cfg,
                )
                proxy_ok = True
            except Exception as exc:
                proxy_error = _safe_proxy_error(exc)

        downlink_idle, total_ul, total_dl = self._update_conn_tracker(conns, ts)
        thinking_sessions, stalled_sessions = self._scan_thinking_sessions(
            ts,
            cfg,
            proxy_ok=proxy_ok,
            downlink_idle=downlink_idle,
        )
        monitor_busy, recent_errors = _inspect_ls_log_signals(ts)
        ext_gw = _detect_external_gateway_clue(ts, cfg)

        action_taken = ""
        if (
            cfg["enabled"]
            and cfg["auto_break_zombie"]
            and not ext_gw["auto_break_muted"]
            and proxy_ok
            and stalled_sessions
            and not monitor_busy
            and downlink_idle >= float(cfg["downlink_idle_sec"])
            and (ts - self._last_break_ts) >= float(cfg["break_cooldown_sec"])
        ):
            eligible = [s for s in stalled_sessions if s["breaks_in_turn"] < int(cfg["max_breaks_per_turn"])]
            targets = [c for c in conns if int(c.get("upload") or 0) > 0]
            if eligible and targets:
                closed = sum(1 for c in targets if self.client.close_connection(c["id"], cfg=cfg))
                if closed > 0:
                    self._last_break_ts = ts
                    for s in eligible:
                        self._breaks_by_turn[s["turn_key"]] = self._breaks_by_turn.get(s["turn_key"], 0) + 1
                    self._conn_seen.clear()
                    self._stats["auto_breaks"] += 1
                    self._stats["last_break_at"] = iso_now()
                    max_think = max(s["thinking_sec"] for s in eligible)
                    node_name = proxy_info["current_node"] or "unknown"
                    msg = (
                        f"Thinking stalled {int(max_think)}s with 0B downlink for {int(downlink_idle)}s; "
                        f"closed {closed} zombie connection(s) on {node_name} to trigger auto-retry."
                    )
                    append_event({
                        "kind": "auto_break",
                        "closed": closed,
                        "node": proxy_info["current_node"],
                        "thinking_sec": max_think,
                        "downlink_idle_sec": round(downlink_idle, 1),
                        "sessions": [s["conversation_id"] for s in eligible],
                        "message": msg,
                    })
                    action_taken = msg
                    if cfg.get("notify_desktop"):
                        _notify_desktop("Antigravity Watchdog Auto-Recovery", msg)

        disk_st = read_state()
        disk_stats = disk_st.get("stats") if isinstance(disk_st.get("stats"), dict) else {}
        for stat_key in ("auto_breaks", "manual_breaks", "stop_continues"):
            disk_val = int(disk_stats.get(stat_key) or 0)
            if disk_val > self._stats[stat_key]:
                self._stats[stat_key] = disk_val
        disk_last = disk_stats.get("last_break_at")
        if isinstance(disk_last, str) and disk_last:
            cur_last = self._stats.get("last_break_at")
            if not cur_last or (parse_iso(disk_last) or 0.0) > (parse_iso(cur_last) or 0.0):
                self._stats["last_break_at"] = disk_last

        recent_events_all = load_recent_events(60)
        eof_diagnosis = _analyze_short_idle_eof(recent_events_all, ts)
        recent_events = recent_events_all[-20:]
        for ev_kind, stat_key in (("manual_break", "manual_breaks"), ("stop_continue", "stop_continues")):
            cnt = sum(1 for e in recent_events if e.get("kind") == ev_kind)
            if cnt > self._stats[stat_key]:
                self._stats[stat_key] = cnt
        for ev in reversed(recent_events):
            if ev.get("kind") in ("auto_break", "manual_break") and isinstance(ev.get("ts"), str):
                cur_last = self._stats.get("last_break_at")
                if not cur_last or (parse_iso(ev["ts"]) or 0.0) > (parse_iso(cur_last) or 0.0):
                    self._stats["last_break_at"] = ev["ts"]
                break

        status_level = "ok"
        if not cfg["enabled"]:
            status_level = "paused"
        elif not proxy_ok:
            # Graceful standby for direct/non-Mihomo users instead of alarming red error
            status_level = "offline" if cfg.get("proxy_mode") == "custom" else "standby"
        elif stalled_sessions and not ext_gw["auto_break_muted"]:
            status_level = "danger"
        elif thinking_sessions and not ext_gw["auto_break_muted"] and downlink_idle >= float(cfg["downlink_idle_sec"]) * 0.5:
            status_level = "warn"

        snapshot = {
            "daemon_pid": os.getpid(),
            "daemon_alive": True,
            "started_at": self.started_at,
            "heartbeat_at": iso_now(),
            "status_level": status_level,
            "proxy_ok": proxy_ok,
            "proxy_source": proxy_source,
            "proxy_error": proxy_error,
            "proxy_group": proxy_info["proxy_group"],
            "proxy_type": proxy_info["proxy_type"],
            "current_node": proxy_info["current_node"],
            "google_conns_count": len(conns),
            "total_upload_bytes": total_ul,
            "total_download_bytes": total_dl,
            "downlink_idle_sec": round(downlink_idle, 1),
            "monitor_busy": monitor_busy,
            "recent_log_errors_15m": recent_errors,
            "thinking_sessions": thinking_sessions,
            "stalled_count": len(stalled_sessions),
            "action_taken": action_taken,
            "external_gateway": ext_gw,
            "eof_diagnosis": eof_diagnosis,
            "stats": dict(self._stats),
            "recent_events": recent_events[-12:],
            "config": public_config(cfg),
        }
        if write_disk:
            _atomic_write_json(state_path(), snapshot)
        return snapshot


def read_state() -> dict[str, Any]:
    p = state_path()
    if not p.is_file():
        return {}
    try:
        parsed = json.loads(p.read_text(encoding="utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except (OSError, ValueError):
        return {}


def is_daemon_healthy(max_age_sec: float = 18.0, exclude_pid: int | None = None) -> tuple[bool, dict[str, Any]]:
    st = read_state()
    pid = st.get("daemon_pid")
    hb = parse_iso(st.get("heartbeat_at"))
    if isinstance(pid, int) and hb is not None and (exclude_pid is None or pid != exclude_pid) and is_pid_alive(pid):
        if (time.time() - hb) <= max_age_sec:
            return True, st
    return False, st


_IN_PROC_STARTED = False
_IN_PROC_LOCK = threading.Lock()


def start_in_process_watchdog(interval_sec: float = 5.0) -> bool:
    """Run watchdog loop inside MCP server; yields automatically if a Sidecar daemon is active."""
    global _IN_PROC_STARTED
    if os.environ.get("ANTIGRAVITY_WATCHDOG_NO_AUTOSPAWN") == "1":
        return False
    with _IN_PROC_LOCK:
        if _IN_PROC_STARTED:
            return True
        _IN_PROC_STARTED = True

    def _loop() -> None:
        engine = WatchdogEngine()
        while True:
            try:
                ext_alive, _ = is_daemon_healthy(max_age_sec=15.0, exclude_pid=os.getpid())
                if not ext_alive:
                    engine.tick(write_disk=True)
            except Exception:
                pass
            time.sleep(max(1.0, interval_sec))

    t = threading.Thread(target=_loop, name="antigravity-watchdog", daemon=True)
    t.start()
    return True


def ensure_daemon_running() -> bool:
    if os.environ.get("ANTIGRAVITY_WATCHDOG_NO_AUTOSPAWN") == "1":
        return False
    cfg = load_config()
    if not cfg.get("enabled", True):
        return False
    alive, _ = is_daemon_healthy()
    if alive:
        return True
    script = Path(__file__).resolve()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    try:
        subprocess.Popen(
            [sys.executable, str(script), "--daemon", "--role", "mcp-fallback"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        return True
    except OSError:
        return False


def get_watchdog_status(auto_start: bool = True, force_probe: bool = False) -> dict[str, Any]:
    cfg = load_config()
    alive, st = is_daemon_healthy()
    if not alive and auto_start and cfg.get("enabled", True):
        ensure_daemon_running()
    if force_probe or not alive or not st:
        engine = WatchdogEngine()
        snap = engine.tick(write_disk=False)
        snap["daemon_alive"] = alive
        snap["config"] = public_config(cfg)
        snap["recent_events"] = load_recent_events(12)
        return snap
    st["daemon_alive"] = True
    st["config"] = public_config(cfg)
    st["recent_events"] = load_recent_events(12)
    return st


def manual_break_connections(client: MihomoClient | None = None) -> dict[str, Any]:
    cfg = load_config()
    ext_gw = _detect_external_gateway_clue(time.time(), cfg)
    cli = client or MihomoClient()
    try:
        conns = cli.get_target_connections(cfg=cfg)
        proxy_info = cli.get_proxy_info(preferred_group=cfg.get("proxy_group", ""), conns=conns, cfg=cfg)
    except Exception as exc:
        return {"ok": False, "closed": 0, "node": "", "message": f"Mihomo API unreachable ({_safe_proxy_error(exc)})"}

    closed = sum(1 for c in conns if cli.close_connection(c["id"], cfg=cfg))
    node = proxy_info.get("current_node") or "active node"
    msg = (
        f"Closed {closed} Google API connection(s) on {node}; stalled turn will retry in ~4s."
        if closed > 0
        else f"No active Google API connections found on {node}."
    )
    if closed > 0 and ext_gw["detected"]:
        msg += f" Note: external gateway clue ({ext_gw['proxy_hint']}) active; closing shared connections may also reset concurrent streams."
    if closed > 0:
        append_event({"kind": "manual_break", "closed": closed, "node": node, "message": msg})
        st = read_state()
        if st:
            stats = st.get("stats") if isinstance(st.get("stats"), dict) else {}
            stats["manual_breaks"] = int(stats.get("manual_breaks") or 0) + 1
            stats["last_break_at"] = iso_now()
            st["stats"] = stats
            st["recent_events"] = load_recent_events(12)
            _atomic_write_json(state_path(), st)
    return {"ok": True, "closed": closed, "node": node, "message": msg}


def run_daemon(interval_sec: float = 5.0, role: str = "sidecar") -> int:
    # Yield cleanly if another healthy watchdog instance is already ticking (never force-kill arbitrary PIDs)
    alive, _ = is_daemon_healthy(max_age_sec=18.0, exclude_pid=os.getpid())
    if alive:
        return 0

    pf = pid_path()
    _atomic_write_json(pf, {"pid": os.getpid(), "role": role, "started_at": iso_now()})
    engine = WatchdogEngine()
    try:
        while True:
            try:
                engine.tick(write_disk=True)
            except Exception:
                pass
            time.sleep(max(1.0, interval_sec))
    except KeyboardInterrupt:
        return 0
    finally:
        try:
            if pf.is_file():
                cur = json.loads(pf.read_text(encoding="utf-8"))
                if cur.get("pid") == os.getpid():
                    pf.unlink()
        except (OSError, ValueError):
            pass


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Antigravity anti-freeze watchdog")
    parser.add_argument("--daemon", action="store_true", help="Run continuously in background")
    parser.add_argument("--once", action="store_true", help="Run one probe tick and print JSON")
    parser.add_argument("--manual-break", action="store_true", help="Close active Google API connections via Mihomo")
    parser.add_argument("--interval", type=float, default=5.0, help="Polling interval in seconds")
    parser.add_argument("--role", default="sidecar", choices=("sidecar", "mcp-fallback"))
    args = parser.parse_args()

    if args.manual_break:
        res = manual_break_connections()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if args.once:
        snap = WatchdogEngine().tick(write_disk=False)
        print(json.dumps(snap, ensure_ascii=False, indent=2))
        return 0
    if args.daemon:
        return run_daemon(interval_sec=args.interval, role=args.role)
    print(json.dumps(get_watchdog_status(auto_start=False), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
