from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from session_reader import (
    brain_dir,
    get_prism_theme,
    get_session_detail,
    list_sessions,
    live_dir,
    load_ui_prefs,
    save_ui_prefs,
)
from watchdog import (
    get_watchdog_status,
    load_config as load_watchdog_config,
    manual_break_connections,
    public_config as public_watchdog_config,
    save_config as save_watchdog_config,
    start_in_process_watchdog,
)


VERSION = "1.2.1"
URI = "ui://antigravity-monitor/monitor.html"
MIME = "text/html;profile=mcp-app"
UI_META = {"ui": {"prefersBorder": False}}
PROTOCOL_VERSIONS = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
APP_META = {"ui": {"visibility": ["app"]}}
WRITE_LOCK = threading.Lock()
WATCHDOG_LOCK = threading.Lock()
PREFS_LOCK = threading.Lock()
CLIPBOARD_LOCK = threading.Lock()
MAX_CLIPBOARD_CHARS = 200_000


def tool(name, description, props, *, required=(), meta=APP_META):
    schema = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": name, "description": description, "inputSchema": schema, "_meta": meta}


LIMIT = {"limit": {"type": "integer"}}
APP_LIMIT = {"limit": {"type": "integer", "minimum": 1, "maximum": 50}}
DETAIL_ARGS = {
    "session_id": {"type": "string"},
    "include_git": {"type": "boolean"},
}
PREFS_SAVE_ARGS = {
    "lang": {"type": "string"},
    "theme": {"type": "string"},
    "palette": {"type": "string"},
    "light_preset": {"type": "string"},
    "accent_tone": {"type": "string"},
    "corner_style": {"type": "string"},
    "compact_threshold": {"type": "integer", "minimum": 50000, "maximum": 500000},
    "watchdog_view": {"type": "string"},
}
WATCHDOG_ACTION_ARGS = {
    "action": {"type": "string"},
    "value": {"type": "boolean"},
    "threshold_sec": {"type": "integer", "minimum": 35, "maximum": 300},
    "proxy_mode": {"type": "string"},
    "controller_url": {"type": "string"},
    "controller_secret": {"type": "string"},
    "clear_secret": {"type": "boolean"},
    "proxy_group": {"type": "string"},
    "notify_desktop": {"type": "boolean"},
    "respect_external_gateway": {"type": "boolean"},
}
CLIPBOARD_ARGS = {
    "text": {"type": "string"},
}
TOOLS = [
    tool("open_antigravity_monitor", "Open Antigravity Monitor live activity panel / 打开反重力实时工作监控面板", LIMIT, meta={
        "ui": {"resourceUri": URI},
        "com.google.antigravity/ui": {"entrypoints": [
            {"type": "aux_pane", "title": "Antigravity Monitor"},
            {"type": "global", "title": "Antigravity Monitor"},
        ]},
    }),
    tool("app_get_sessions", "List recent Antigravity sessions", APP_LIMIT),
    tool("app_get_session_detail", "Read live timeline, subagents, and optional Git diff for a session", DETAIL_ARGS, required=("session_id",)),
    tool("app_get_preferences", "Read UI preferences and optional Obsidian Prism theme tokens", {}),
    tool("app_save_preferences", "Persist monitor UI preferences locally", PREFS_SAVE_ARGS),
    tool("app_get_watchdog", "Read anti-freeze watchdog status and optional proxy link telemetry", {}),
    tool("app_watchdog_action", "Configure watchdog settings or trigger manual zombie connection recovery", WATCHDOG_ACTION_ARGS, required=("action",)),
    tool("app_copy_clipboard", "Copy text reliably to the local OS clipboard for sandboxed UI frames", CLIPBOARD_ARGS, required=("text",)),
]
TOOL_SCHEMAS = {entry["name"]: entry["inputSchema"] for entry in TOOLS}
RESOURCE = {"uri": URI, "name": "Antigravity Monitor", "mimeType": MIME, "_meta": UI_META}


class RpcError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def ui_path() -> Path:
    override = os.environ.get("ANTIGRAVITY_MONITOR_HTML")
    return Path(override) if override else Path(__file__).parent / "ui" / "dist" / "monitor.html"


def _encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _write(message) -> None:
    encoded = _encode(message) + b"\n"
    with WRITE_LOCK:
        sys.stdout.buffer.write(encoded)
        sys.stdout.buffer.flush()


def _copy_windows_win32(text: str) -> tuple[bool, str]:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = ctypes.c_int
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_int

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p

    raw = (text + "\x00").encode("utf-16-le")
    hmem = kernel32.GlobalAlloc(0x0002, len(raw))  # GMEM_MOVEABLE
    if not hmem:
        return False, "GlobalAlloc failed"
    ptr = kernel32.GlobalLock(hmem)
    if not ptr:
        kernel32.GlobalFree(hmem)
        return False, "GlobalLock failed"
    try:
        ctypes.memmove(ptr, raw, len(raw))
    finally:
        kernel32.GlobalUnlock(hmem)

    opened = False
    for _ in range(4):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.025)
    if not opened:
        kernel32.GlobalFree(hmem)
        return False, "OpenClipboard busy"

    try:
        user32.EmptyClipboard()
        # CF_UNICODETEXT = 13; on success Windows owns hmem
        if not user32.SetClipboardData(13, hmem):
            kernel32.GlobalFree(hmem)
            return False, "SetClipboardData failed"
        return True, "win32"
    finally:
        user32.CloseClipboard()


def copy_to_clipboard(text: str) -> tuple[bool, str]:
    with CLIPBOARD_LOCK:
        if sys.platform == "win32":
            try:
                ok, backend = _copy_windows_win32(text)
                if ok:
                    return True, backend
            except Exception:
                pass
            clip_bin = shutil.which("clip")
            if clip_bin:
                try:
                    proc = subprocess.run(
                        [clip_bin],
                        input=text.encode("utf-16-le"),
                        capture_output=True,
                        timeout=3,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if proc.returncode == 0:
                        return True, "clip"
                except Exception:
                    pass
            return False, "windows clipboard unavailable"

        if sys.platform == "darwin":
            pbcopy = shutil.which("pbcopy")
            if not pbcopy:
                return False, "pbcopy not found"
            try:
                env = dict(os.environ)
                env.setdefault("LANG", "en_US.UTF-8")
                proc = subprocess.run([pbcopy], input=text.encode("utf-8"), capture_output=True, timeout=3, env=env)
                return (proc.returncode == 0), ("pbcopy" if proc.returncode == 0 else "pbcopy failed")
            except Exception as exc:
                return False, str(exc)

        candidates = [
            (["wl-copy"], "wl-copy"),
            (["xclip", "-selection", "clipboard"], "xclip"),
            (["xsel", "--clipboard", "--input"], "xsel"),
        ]
        for cmd, label in candidates:
            exe = shutil.which(cmd[0])
            if not exe:
                continue
            try:
                proc = subprocess.run([exe, *cmd[1:]], input=text.encode("utf-8"), capture_output=True, timeout=3)
                if proc.returncode == 0:
                    return True, label
            except Exception:
                continue
        return False, "no clipboard tool found"


def _session_list(limit: int) -> dict:
    sessions = list_sessions(limit)
    size = len(_encode({"sessions": []}))
    for idx, item in enumerate(sessions):
        size += len(_encode(item)) + (1 if idx else 0)
        if size > 256 * 1024:
            return {"sessions": sessions[:idx]}
    return {"sessions": sessions}


def _call_tool(params: dict) -> dict:
    name = params.get("name")
    schema = TOOL_SCHEMAS.get(name) if isinstance(name, str) else None
    if schema is None:
        raise RpcError(-32602, "Unknown tool")
    args = params.get("arguments", {})
    if not isinstance(args, dict):
        raise RpcError(-32602, "Invalid tool arguments")
    props = schema["properties"]
    types = {"integer": int, "boolean": bool, "string": str}
    if (
        any(k not in args for k in schema.get("required", []))
        or any(k not in props or type(v) is not types[props[k]["type"]] for k, v in args.items())
    ):
        raise RpcError(-32602, "Invalid tool arguments")

    message = "OK"
    if name == "open_antigravity_monitor":
        limit = args.get("limit", 30)
        if not 1 <= limit <= 50:
            limit = 30
        data = _session_list(limit)
        data["prism"] = get_prism_theme()
        data["prefs"] = load_ui_prefs()
        data["watchdog"] = get_watchdog_status(auto_start=False)
        message = "Antigravity Monitor"
    elif name == "app_get_sessions":
        limit = args.get("limit", 30)
        if not 1 <= limit <= 50:
            raise RpcError(-32602, "limit must be between 1 and 50")
        data = _session_list(limit)
    elif name == "app_get_session_detail":
        data = get_session_detail(args["session_id"], include_git=args.get("include_git", False))
        if data is None:
            return {"isError": True, "content": [{"type": "text", "text": "Session not found"}]}
    elif name == "app_get_preferences":
        data = {"prism": get_prism_theme(), "prefs": load_ui_prefs()}
    elif name == "app_save_preferences":
        with PREFS_LOCK:
            saved = save_ui_prefs(args)
        data = {"prism": get_prism_theme(), "prefs": saved}
        message = "Preferences saved"
    elif name == "app_get_watchdog":
        with WATCHDOG_LOCK:
            data = {"watchdog": get_watchdog_status(auto_start=False)}
    elif name == "app_watchdog_action":
        action = args["action"]
        with WATCHDOG_LOCK:
            if action == "manual_break":
                res = manual_break_connections()
                data = {"result": res, "watchdog": get_watchdog_status(auto_start=False, force_probe=True)}
                message = res.get("message") or "Done"
            elif action in ("toggle_enabled", "toggle_auto_break", "toggle_auto_continue", "toggle_notify"):
                cur = load_watchdog_config()
                key_map = {
                    "toggle_enabled": "enabled",
                    "toggle_auto_break": "auto_break_zombie",
                    "toggle_auto_continue": "auto_continue_on_error",
                    "toggle_notify": "notify_desktop",
                }
                key = key_map[action]
                new_val = args["value"] if "value" in args else (not bool(cur.get(key, True)))
                patch = {key: new_val}
                # Turning on either sub-feature also re-enables master switch so UI toggle never feels stuck
                if key in ("auto_break_zombie", "auto_continue_on_error") and new_val and not cur.get("enabled", True):
                    patch["enabled"] = True
                updated = save_watchdog_config(patch)
                if updated.get("enabled"):
                    start_in_process_watchdog(interval_sec=5.0)
                data = {"result": {"ok": True, "config": public_watchdog_config(updated)}, "watchdog": get_watchdog_status(auto_start=False)}
                message = "Watchdog config updated"
            elif action == "set_threshold":
                thr = args.get("threshold_sec")
                if not isinstance(thr, int) or not 35 <= thr <= 300:
                    raise RpcError(-32602, "threshold_sec must be between 35 and 300")
                updated = save_watchdog_config({
                    "stall_threshold_sec": thr,
                    "downlink_idle_sec": max(30, thr - 15),
                })
                data = {"result": {"ok": True, "config": public_watchdog_config(updated)}, "watchdog": get_watchdog_status(auto_start=False)}
                message = f"Stall threshold updated to {thr}s"
            elif action == "save_config":
                patch = {}
                if "proxy_mode" in args:
                    if args["proxy_mode"] not in ("auto", "custom", "disabled"):
                        raise RpcError(-32602, "Invalid proxy_mode")
                    patch["proxy_mode"] = args["proxy_mode"]
                if "controller_url" in args:
                    patch["controller_url"] = args["controller_url"]
                if "controller_secret" in args and args["controller_secret"]:
                    patch["controller_secret"] = args["controller_secret"]
                if args.get("clear_secret") is True:
                    patch["clear_secret"] = True
                if "proxy_group" in args:
                    patch["proxy_group"] = args["proxy_group"]
                if "notify_desktop" in args:
                    patch["notify_desktop"] = args["notify_desktop"]
                if "respect_external_gateway" in args:
                    patch["respect_external_gateway"] = args["respect_external_gateway"]
                if "threshold_sec" in args:
                    thr = args["threshold_sec"]
                    if not 35 <= thr <= 300:
                        raise RpcError(-32602, "threshold_sec must be between 35 and 300")
                    patch["stall_threshold_sec"] = thr
                    patch["downlink_idle_sec"] = max(30, thr - 15)
                updated = save_watchdog_config(patch)
                data = {
                    "result": {"ok": True, "config": public_watchdog_config(updated)},
                    "watchdog": get_watchdog_status(auto_start=False, force_probe=True),
                }
                message = "Watchdog config saved"
            else:
                raise RpcError(-32602, "Unsupported watchdog action")
    elif name == "app_copy_clipboard":
        text = args["text"]
        if not text or len(text) > MAX_CLIPBOARD_CHARS:
            raise RpcError(-32602, "text must be between 1 and 200000 characters")
        ok, info = copy_to_clipboard(text)
        data = {"ok": ok, "backend": info if ok else "", "error": "" if ok else info}
        message = "Copied" if ok else "Clipboard unavailable"
    else:
        raise RpcError(-32602, "Unknown tool")
    return {"content": [{"type": "text", "text": message}], "structuredContent": data}


def _dispatch(method: str, params):
    if not isinstance(params, dict):
        raise RpcError(-32602, "Invalid params")
    if method == "initialize":
        requested = params.get("protocolVersion")
        return {
            "protocolVersion": requested if isinstance(requested, str) and requested in PROTOCOL_VERSIONS else "2025-11-25",
            "capabilities": {"tools": {}, "resources": {}},
            "serverInfo": {"name": "antigravity-monitor", "version": VERSION},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "resources/list":
        return {"resources": [RESOURCE]}
    if method == "resources/read":
        if params.get("uri") != URI:
            raise RpcError(-32002, "Resource not found")
        try:
            html = ui_path().read_text(encoding="utf-8")
        except (OSError, ValueError):
            raise RpcError(-32002, "Monitor bundle is unavailable") from None
        return {"contents": [{"uri": URI, "mimeType": MIME, "text": html, "_meta": UI_META}]}
    if method == "tools/call":
        return _call_tool(params)
    raise RpcError(-32601, "Method not found")


def _error(request_id, code: int, message: str) -> None:
    _write({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


def _respond(request_id, method: str, params) -> None:
    try:
        result = _dispatch(method, params)
        _write({"jsonrpc": "2.0", "id": request_id, "result": result})
    except RpcError as exc:
        _error(request_id, exc.code, str(exc))
    except Exception:
        _error(request_id, -32603, "Internal error")


def serve() -> None:
    try:
        start_in_process_watchdog(interval_sec=5.0)
    except Exception:
        pass
    with ThreadPoolExecutor(max_workers=4) as executor:
        for line in sys.stdin.buffer:
            if not line.strip():
                continue
            try:
                request = json.loads(line)
            except ValueError:
                _error(None, -32700, "Parse error")
                continue
            request_id = request.get("id") if isinstance(request, dict) else None
            if (
                not isinstance(request, dict)
                or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)
                or ("id" in request and type(request_id) not in (str, int))
            ):
                _error(None, -32600, "Invalid request")
                continue
            if "id" not in request:
                continue
            args = (request["id"], request["method"], request.get("params", {}))
            if request["method"] == "tools/call":
                executor.submit(_respond, *args)
            else:
                _respond(*args)


def doctor() -> int:
    bundle = ui_path()
    try:
        size = bundle.stat().st_size if bundle.is_file() else 0
    except OSError:
        size = 0
    prism = get_prism_theme()
    prefs = load_ui_prefs()
    wd = get_watchdog_status(auto_start=False)
    result = {
        "ok": sys.version_info >= (3, 9) and size > 0,
        "version": VERSION,
        "python_version": sys.version.split()[0],
        "ui_bundle": {"path": str(bundle), "exists": bundle.is_file(), "bytes": size},
        "brain_dir": str(brain_dir()),
        "live_dir": str(live_dir()),
        "prism_source": prism.get("source"),
        "prefs": prefs,
        "watchdog": {
            "daemon_alive": wd.get("daemon_alive"),
            "status_level": wd.get("status_level"),
            "proxy_ok": wd.get("proxy_ok"),
            "proxy_source": wd.get("proxy_source"),
            "current_node": wd.get("current_node"),
            "google_conns_count": wd.get("google_conns_count"),
            "enabled": (wd.get("config") or {}).get("enabled"),
        },
    }
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--doctor", action="store_true")
    if parser.parse_args().doctor:
        sys.exit(doctor())
    serve()
