from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SECRET_NAME = (
    r"[\w-]*(?:api[_-]?key|access[_-]?token|refresh[_-]?token|auth[_-]?token|"
    r"client[_-]?secret|private[_-]?key|authorization|password|passwd|secret|token|credential)[\w-]*"
)
PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)")
AUTH_VALUE = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+")
SECRET_ASSIGN = re.compile(
    rf"""(?i)(?<![\w-])({SECRET_NAME}["']?(?:\s*[:=]\s*|--\s+))"""
    r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|(?:Bearer |Basic )?[^\s,;&?}\]"']+)"""
)
TOKEN_VALUE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|(?:AKIA|ASIA)[A-Z0-9]{16}|"
    r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b"
)
URL_AUTH = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)[^/\s@]+:[^/\s@]+@")
USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*([\s\S]*?)\s*</USER_REQUEST>", re.IGNORECASE)
SUBAGENT_CID_RE = re.compile(r"(?:conversationId|conversation_id)[\"'=:\s]+([0-9a-fA-F-]{16,64})")
TS_HEADER_RE = re.compile(r"^(?:Created At|Completed At):\s*([^\r\n]+)$", re.MULTILINE)
VALID_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
DEFAULT_COMPACT_THRESHOLD = 150_000

DEFAULT_UI_PREFS: dict[str, Any] = {
    "lang": "auto",
    "theme": "auto",
    "palette": "auto",
    "light_preset": "auto",
    "accent_tone": "auto",
    "corner_style": "auto",
    "compact_threshold": DEFAULT_COMPACT_THRESHOLD,
    "watchdog_view": "auto",
}

_TRANSCRIPT_CACHE_LOCK = threading.Lock()
_TRANSCRIPT_CACHE: OrderedDict[tuple[str, bool], tuple[int, int, dict[str, Any]]] = OrderedDict()
_TRANSCRIPT_CACHE_MAX = 128

_PRUNE_LOCK = threading.Lock()
_LAST_PRUNE_TS = 0.0
_LIVE_MAX_FILES = 200
_LIVE_MAX_AGE_SEC = 30 * 86400


def redact(text: str) -> str:
    if not isinstance(text, str) or not text:
        return ""
    text = PRIVATE_KEY.sub("[REDACTED]", text)
    text = SECRET_ASSIGN.sub(r"\1[REDACTED]", text)
    text = AUTH_VALUE.sub(r"\1 [REDACTED]", text)
    text = TOKEN_VALUE.sub("[REDACTED]", text)
    return URL_AUTH.sub(r"\1[REDACTED]@", text)


def valid_id(value: Any) -> bool:
    return isinstance(value, str) and value != "." and ".." not in value and VALID_ID_RE.fullmatch(value) is not None


def data_dir() -> Path:
    override = os.environ.get("ANTIGRAVITY_MONITOR_DATA_DIR")
    if override:
        return Path(override).resolve()
    live_override = os.environ.get("ANTIGRAVITY_MONITOR_LIVE_DIR")
    if live_override:
        return Path(live_override).resolve().parent
    return Path.home() / ".gemini" / "antigravity-monitor"


def brain_dir() -> Path:
    override = os.environ.get("ANTIGRAVITY_MONITOR_BRAIN_DIR")
    return Path(override).resolve() if override else Path.home() / ".gemini" / "antigravity" / "brain"


def live_dir() -> Path:
    override = os.environ.get("ANTIGRAVITY_MONITOR_LIVE_DIR")
    return Path(override).resolve() if override else data_dir() / "live"


def prefs_path() -> Path:
    return data_dir() / "ui_prefs.json"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp"
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def load_ui_prefs() -> dict[str, Any]:
    raw = _read_json(prefs_path())
    prefs = dict(DEFAULT_UI_PREFS)
    allowed: dict[str, tuple[str, ...]] = {
        "lang": ("auto", "zh", "zh-TW", "en"),
        "theme": ("auto", "dark", "light"),
        "palette": ("auto", "obsidian", "warm", "host"),
        "light_preset": ("auto", "crystal", "alabaster"),
        "accent_tone": ("auto", "follow", "cobalt", "iris", "amber", "mono"),
        "corner_style": ("auto", "balanced", "sharp", "soft"),
        "watchdog_view": ("auto", "expanded", "collapsed"),
    }
    for k, opts in allowed.items():
        val = raw.get(k)
        if isinstance(val, str) and val in opts:
            prefs[k] = val
    thr = raw.get("compact_threshold")
    if isinstance(thr, int) and not isinstance(thr, bool):
        prefs["compact_threshold"] = max(50_000, min(500_000, thr))
    return prefs


def save_ui_prefs(patch: dict[str, Any]) -> dict[str, Any]:
    cur = load_ui_prefs()
    for k, v in patch.items():
        if k in DEFAULT_UI_PREFS:
            cur[k] = v
    _atomic_write_json(prefs_path(), cur)
    return load_ui_prefs()


def get_prism_theme() -> dict[str, Any]:
    source = "obsidian-prism"
    try:
        override = os.environ.get("OBSIDIAN_PRISM_CONFIG")
        path = Path(override) if override else Path(__file__).resolve().parent.parent / "obsidian-prism" / "config.json"
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RuntimeError):
        config = None
    if not isinstance(config, dict):
        config, source = {}, "default"

    def choice(key: str, default: str, *options: str) -> str:
        val = config.get(key)
        return val if val in (default, *options) else default

    intensity_map = {
        0: "0", 35: "0.35", 0.35: "0.35", 70: "0.7", 0.7: "0.7", 100: "1", 1: "1",
        "0": "0", "35": "0.35", "0.35": "0.35", "70": "0.7", "0.7": "0.7", "100": "1", "1": "1",
    }
    raw_int = config.get("ambientIntensity")
    custom_font = config.get("codeFontCustom")
    custom_font = re.sub(r"""[^\w ,'"-]""", "", custom_font).strip()[:120] if isinstance(custom_font, str) else ""
    palette = choice("palette", "obsidian", "warm", "host", "claude")
    return {
        "source": source,
        "palette": "warm" if palette == "claude" else palette,
        "light_preset": choice("lightPreset", "crystal", "alabaster"),
        "accent_tone": choice("accentTone", "follow", "cobalt", "iris", "amber", "mono"),
        "corner_style": choice("cornerStyle", "balanced", "sharp", "soft"),
        "ambient_intensity": intensity_map.get(raw_int, "1") if type(raw_int) in (int, float, str) else "1",
        "motion_level": choice("motionLevel", "standard", "off", "subtle", "ultra"),
        "code_font": choice("codeFont", "default", "jetbrains", "cascadia", "sfmono", "custom"),
        "code_font_custom": custom_font,
        "code_ligatures": config.get("codeLigatures") is True,
        "sidebar_compact": config.get("sidebarCompact") is True,
    }


def _parse_ts(value: Any) -> float | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (ValueError, OSError, OverflowError):
        return None


def _iso_from_ts(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _clean_user_text(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    match = USER_REQ_RE.search(raw)
    text = match.group(1) if match else raw
    text = re.sub(r"<ADDITIONAL_METADATA>[\s\S]*?</ADDITIONAL_METADATA>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<USER_SETTINGS_CHANGE>[\s\S]*?</USER_SETTINGS_CHANGE>", "", text, flags=re.IGNORECASE)
    return redact(text.strip())


def _decode_tool_args(args: Any) -> dict[str, Any]:
    if not isinstance(args, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in args.items():
        if isinstance(v, str):
            s = v.strip()
            if (
                (s.startswith('"') and s.endswith('"'))
                or (s.startswith("{") and s.endswith("}"))
                or (s.startswith("[") and s.endswith("]"))
                or s in ("true", "false", "null")
            ):
                try:
                    out[k] = json.loads(s)
                    continue
                except ValueError:
                    pass
            out[k] = v
        else:
            out[k] = v
    return out


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _tool_summary(name: str, args: dict[str, Any]) -> tuple[str, str | None, str | None, bool]:
    cmd = None
    fpath = None
    is_shell = False
    if name == "run_command":
        raw_cmd = str(args.get("CommandLine") or "")
        cmd = redact(raw_cmd) if raw_cmd else None
        summary = str(args.get("toolSummary") or (cmd[:90] if cmd else "") or "run_command")
        is_shell = True
    elif name in ("read_file", "write_file", "edit_file"):
        fpath = str(args.get("Path") or "")
        summary = f"{name} {Path(fpath).name}" if fpath else name
    elif name == "update_focus":
        summary = str(args.get("focus") or "update_focus")
    elif name == "update_steps":
        steps = args.get("steps")
        n = len(steps) if isinstance(steps, list) else 0
        summary = f"update_steps ({n})"
    elif name == "invoke_subagent":
        role = args.get("Role") or args.get("TypeName") or "subagent"
        summary = f"subagent · {role}"
    elif name == "ask_question":
        summary = "ask_question"
    elif name.startswith("mcp_"):
        summary = str(args.get("toolSummary") or name.split("_")[-1])
        fpath = str(args.get("cwd") or "") or None
    else:
        summary = str(args.get("toolSummary") or name)
    return redact(summary)[:160], (cmd[:1600] if cmd else None), (redact(fpath)[:500] if fpath else None), is_shell


def _parse_step_output(content: Any) -> tuple[str, float | None, bool]:
    if not isinstance(content, str):
        return "", None, False
    times: list[float] = []
    for m in TS_HEADER_RE.finditer(content[:400]):
        ts = _parse_ts(m.group(1))
        if ts is not None:
            times.append(ts)
    dur = round(max(0.0, times[-1] - times[0]), 2) if len(times) >= 2 else None
    lines = content.splitlines()
    idx = 0
    while idx < len(lines) and (lines[idx].startswith("Created At:") or lines[idx].startswith("Completed At:")):
        idx += 1
    body = "\n".join(lines[idx:]).strip()
    is_err = bool(re.search(r"(?:^|\n)(?:Command exited with code [1-9]|Error:|Traceback \(most recent call last\)|FATAL|Exception:)", body))
    return redact(body)[:4000], dur, is_err


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _transcript_path(session_id: str, live: dict[str, Any]) -> Path | None:
    hint = live.get("transcript_path")
    if isinstance(hint, str) and hint:
        p = Path(hint)
        if p.is_file():
            return p
    candidate = brain_dir() / session_id / ".system_generated" / "logs" / "transcript.jsonl"
    return candidate if candidate.is_file() else None


def _read_transcript(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    rows: list[dict[str, Any]] = []
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        rows.append(obj)
                except ValueError:
                    continue
    except OSError:
        return []
    return rows


def _extract_workspace_from_system(rows: list[dict[str, Any]]) -> str | None:
    for r in rows[:5]:
        if r.get("type") == "SYSTEM_MESSAGE":
            m = re.search(r"Workspace:\s*([^\r\n]+)", str(r.get("content") or ""))
            if m:
                return m.group(1).strip()
    return None


def _parse_transcript_cached(tpath: Path | None, full_detail: bool) -> dict[str, Any]:
    """Parse transcript.jsonl with (path, mtime_ns, size, full_detail) LRU caching."""
    if tpath is None:
        return {
            "turns": [],
            "timeline": [],
            "current_focus": None,
            "latest_steps": [],
            "subagent_refs": {},
            "first_user": "",
            "last_user": "",
            "model": "",
            "started_at": None,
            "updated_at": None,
            "last_event_summary": None,
            "total_tools": 0,
            "latest_usage": None,
            "last_step_idx": -1,
            "last_row_type": None,
            "workspace_hint": None,
            "mtime": None,
        }

    try:
        st = tpath.stat()
        cache_key = (str(tpath), bool(full_detail))
        mtime_ns = st.st_mtime_ns
        size = st.st_size
        mtime = st.st_mtime
    except OSError:
        return _parse_transcript_cached(None, full_detail)

    cached_obj: dict[str, Any] | None = None
    with _TRANSCRIPT_CACHE_LOCK:
        entry = _TRANSCRIPT_CACHE.get(cache_key)
        if entry is not None and entry[0] == mtime_ns and entry[1] == size:
            _TRANSCRIPT_CACHE.move_to_end(cache_key)
            cached_obj = entry[2]
    if cached_obj is not None:
        return copy.deepcopy(cached_obj)

    rows = _read_transcript(tpath)
    turns: list[dict[str, Any]] = []
    timeline: list[dict[str, Any]] = []
    current_focus = None
    latest_steps: list[dict[str, str]] = []
    subagent_refs: dict[str, str] = {}
    first_user = ""
    last_user = ""
    model = ""
    started_at = None
    updated_at = None
    last_event_summary = None
    total_tools = 0
    latest_usage: dict[str, Any] | None = None
    active_turn_obj: dict[str, Any] | None = None
    pending_tool_idx = 0

    for row in rows:
        rtype = row.get("type")
        created_at = row.get("created_at")
        if created_at and not started_at:
            started_at = created_at
        if created_at:
            if not updated_at or (_parse_ts(created_at) or 0) > (_parse_ts(updated_at) or 0):
                updated_at = created_at

        if rtype == "USER_INPUT":
            text = _clean_user_text(row.get("content") or "")
            if text:
                if not first_user:
                    first_user = text
                last_user = text
                last_event_summary = text[:90]
                if full_detail:
                    timeline.append({"kind": "user", "step_index": row.get("step_index"), "ts": created_at, "text": text[:2400]})
            active_turn_obj = None
        elif rtype == "PLANNER_RESPONSE":
            if row.get("model"):
                model = str(row["model"])
            in_tok = _safe_int(row.get("input_tokens"))
            cache_tok = _safe_int(row.get("cache_read_tokens"))
            out_tok = _safe_int(row.get("output_tokens"))
            ctx_tok = in_tok + cache_tok
            if ctx_tok > 0 or out_tok > 0:
                hit_rate = round((cache_tok / ctx_tok) * 100, 1) if ctx_tok > 0 else 0.0
                latest_usage = {
                    "input_tokens": in_tok,
                    "cache_read_tokens": cache_tok,
                    "output_tokens": out_tok,
                    "context_tokens": ctx_tok,
                    "cache_hit_rate": hit_rate,
                }
            thinking = redact(str(row.get("thinking") or "").strip())
            content = redact(str(row.get("content") or "").strip())
            raw_calls = row.get("tool_calls") if isinstance(row.get("tool_calls"), list) else []
            parsed_tools: list[dict[str, Any]] = []
            for tc in raw_calls:
                if not isinstance(tc, dict):
                    continue
                tname = str(tc.get("name") or "tool")
                targs = _decode_tool_args(tc.get("args"))
                summary, cmd, fpath, is_shell = _tool_summary(tname, targs)
                if tname == "update_focus" and targs.get("focus"):
                    current_focus = redact(str(targs["focus"]))[:160]
                elif tname == "update_steps" and isinstance(targs.get("steps"), list):
                    latest_steps = [
                        {"title": redact(str(s.get("title") or ""))[:80], "status": str(s.get("status") or "pending")}
                        for s in targs["steps"] if isinstance(s, dict) and s.get("title")
                    ]
                total_tools += 1
                parsed_tools.append({
                    "name": tname,
                    "summary": summary,
                    "command": cmd,
                    "file_path": fpath,
                    "is_shell": is_shell,
                    "role": redact(str(targs.get("Role") or ""))[:60] if tname == "invoke_subagent" else None,
                    "status": "running",
                    "duration_sec": None,
                    "output": None,
                })
            turn = {
                "kind": "turn",
                "turn_index": len(turns) + 1,
                "step_index": row.get("step_index"),
                "ts": created_at,
                "model": model,
                "thinking": thinking[:3000] if full_detail else thinking[:300],
                "content": content[:3000] if full_detail else content[:200],
                "usage": dict(latest_usage) if latest_usage else None,
                "tools": parsed_tools,
            }
            turns.append(turn)
            if full_detail:
                timeline.append(turn)
            active_turn_obj = turn
            pending_tool_idx = 0
            if parsed_tools:
                last_event_summary = parsed_tools[-1]["summary"]
            elif content:
                last_event_summary = content.splitlines()[0][:100]
        elif rtype == "GENERIC" and active_turn_obj and pending_tool_idx < len(active_turn_obj["tools"]):
            t = active_turn_obj["tools"][pending_tool_idx]
            body, dur, is_err = _parse_step_output(row.get("content") or "")
            t["status"] = "error" if is_err else "done"
            t["duration_sec"] = dur
            if full_detail and t["name"] not in ("update_focus", "update_steps"):
                t["output"] = body
            if t["name"] == "invoke_subagent" and body:
                m = SUBAGENT_CID_RE.search(body)
                if m and valid_id(m.group(1)):
                    subagent_refs[m.group(1)] = t.get("role") or "subagent"
            pending_tool_idx += 1

    parsed = {
        "turns": turns,
        "timeline": timeline[-120:],
        "current_focus": current_focus,
        "latest_steps": latest_steps,
        "subagent_refs": subagent_refs,
        "first_user": first_user,
        "last_user": last_user,
        "model": model,
        "started_at": started_at,
        "updated_at": updated_at,
        "last_event_summary": last_event_summary,
        "total_tools": total_tools,
        "latest_usage": latest_usage,
        "last_step_idx": rows[-1].get("step_index", -1) if rows else -1,
        "last_row_type": rows[-1].get("type") if rows else None,
        "workspace_hint": _extract_workspace_from_system(rows),
        "mtime": mtime,
    }

    snapshot = copy.deepcopy(parsed)
    with _TRANSCRIPT_CACHE_LOCK:
        _TRANSCRIPT_CACHE[cache_key] = (mtime_ns, size, snapshot)
        _TRANSCRIPT_CACHE.move_to_end(cache_key)
        while len(_TRANSCRIPT_CACHE) > _TRANSCRIPT_CACHE_MAX:
            _TRANSCRIPT_CACHE.popitem(last=False)

    return parsed


def _prune_old_live_files(now: float) -> None:
    global _LAST_PRUNE_TS
    with _PRUNE_LOCK:
        if now - _LAST_PRUNE_TS < 600.0:
            return
        _LAST_PRUNE_TS = now

    ldir = live_dir()
    if not ldir.is_dir():
        return
    entries: list[tuple[float, Path]] = []
    for p in ldir.glob("*.json"):
        try:
            entries.append((p.stat().st_mtime, p))
        except OSError:
            continue
    if len(entries) <= _LIVE_MAX_FILES and all((now - m) <= _LIVE_MAX_AGE_SEC for m, _ in entries):
        return
    entries.sort(key=lambda item: item[0], reverse=True)
    for idx, (mtime, p) in enumerate(entries):
        if idx < _LIVE_MAX_FILES and (now - mtime) <= _LIVE_MAX_AGE_SEC:
            continue
        if not valid_id(p.stem):
            continue
        rec = _read_json(p)
        if rec.get("conversation_id") != p.stem:
            continue
        if rec.get("state") == "running" and (now - mtime) < 3600:
            continue
        try:
            cur_mtime = p.stat().st_mtime
            if cur_mtime != mtime:
                continue
            p.unlink()
        except OSError:
            pass


def _parse_session(
    session_id: str,
    live: dict[str, Any],
    tpath: Path | None,
    full_detail: bool = False,
    compact_threshold: int = DEFAULT_COMPACT_THRESHOLD,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    parsed = _parse_transcript_cached(tpath, full_detail=full_detail)
    turns = parsed["turns"]
    timeline = parsed["timeline"]
    current_focus = parsed["current_focus"]
    latest_steps = parsed["latest_steps"]
    subagent_refs = parsed["subagent_refs"]

    first_user = _clean_user_text(live.get("first_user_input") or "") or parsed["first_user"]
    last_user = parsed["last_user"] or _clean_user_text(live.get("last_user_input") or "")
    model = parsed["model"] or live.get("model_name") or ""
    started_at = live.get("started_at") or parsed["started_at"]
    updated_at = live.get("updated_at")
    if parsed["updated_at"]:
        if not updated_at or (_parse_ts(parsed["updated_at"]) or 0) > (_parse_ts(updated_at) or 0):
            updated_at = parsed["updated_at"]

    latest_usage = dict(parsed["latest_usage"]) if parsed["latest_usage"] else None
    if latest_usage is not None:
        latest_usage["compact_warning"] = latest_usage["context_tokens"] >= compact_threshold
        latest_usage["compact_threshold"] = compact_threshold

    now = time.time()
    t_mtime = parsed["mtime"]
    if t_mtime and (not updated_at or t_mtime > (_parse_ts(updated_at) or 0)):
        updated_at = _iso_from_ts(t_mtime)

    live_state = live.get("state")
    live_phase = live.get("phase")
    live_upd = _parse_ts(live.get("updated_at")) or 0
    in_flight = [t for t in (turns[-1]["tools"] if turns else []) if t["status"] == "running"]
    last_step_idx = parsed["last_step_idx"]
    pre_steps = live.get("initial_num_steps") if isinstance(live.get("initial_num_steps"), int) else None
    inv_num = live.get("invocation_num") if isinstance(live.get("invocation_num"), int) else len(turns)

    is_stale = live_state == "running" and (now - max(live_upd, t_mtime or 0)) > 1200

    if live_state == "running" and not is_stale:
        state = "running"
        if live_phase == "background":
            phase = "background"
            phase_label = "Background / Subagent"
        elif in_flight:
            phase = "running_tools"
            names = " · ".join(dict.fromkeys(t["summary"] for t in in_flight[:2]))
            phase_label = f"Running · {names}"
        elif live_phase == "thinking" or (pre_steps is not None and last_step_idx < pre_steps):
            phase = "thinking"
            phase_label = f"Thinking · Turn {max(inv_num, len(turns) + 1)}"
        else:
            phase = "thinking"
            phase_label = f"Processing · Turn {max(inv_num, len(turns))}"
    elif live_state in ("completed", "failed", "canceled"):
        state = live_state
        phase = live_phase or ("idle" if state == "completed" else state)
        phase_label = {"completed": "Completed", "failed": "Error", "canceled": "Canceled"}[state]
        for t in in_flight:
            t["status"] = "done"
        in_flight = []
    else:
        recent = t_mtime is not None and (now - t_mtime) < 45
        if in_flight and recent:
            state, phase = "running", "running_tools"
            phase_label = f"Running · {in_flight[0]['summary']}"
        elif recent and parsed["last_row_type"] in ("USER_INPUT", "GENERIC"):
            state, phase = "running", "thinking"
            phase_label = f"Thinking · Turn {len(turns) + 1}"
        else:
            state, phase, phase_label = "completed", "idle", "Completed"
            for t in in_flight:
                t["status"] = "done"
            in_flight = []

    cwd = live.get("cwd") or parsed["workspace_hint"] or ""
    project_name = Path(cwd).name if cwd else ""
    title_src = first_user or current_focus or parsed["last_event_summary"] or project_name
    display_title = re.split(r"[\r\n]", title_src.strip(), maxsplit=1)[0][:64] if title_src else session_id[:12]
    start_ts = _parse_ts(started_at)
    upd_ts = _parse_ts(updated_at)
    phase_start = live.get("phase_started_at") or (turns[-1]["ts"] if turns else started_at)
    elapsed = round(max(0.0, (now if state == "running" else (upd_ts or now)) - start_ts), 1) if start_ts else 0.0

    steps_done = sum(1 for s in latest_steps if s.get("status") == "done")
    session = {
        "session_id": session_id,
        "display_title": display_title,
        "first_user_input": first_user[:600],
        "last_user_input": last_user[:600],
        "state": state,
        "stale": is_stale,
        "phase": phase,
        "phase_label": phase_label,
        "turn_number": max(inv_num, len(turns) + (1 if phase == "thinking" else 0)),
        "current_focus": current_focus,
        "steps": latest_steps,
        "steps_done": steps_done,
        "steps_total": len(latest_steps),
        "active_tools": [{"name": t["name"], "summary": t["summary"], "command": t["command"]} for t in in_flight[:6]],
        "model": model or "Antigravity",
        "cwd": cwd,
        "project_name": project_name,
        "started_at": started_at,
        "updated_at": updated_at,
        "phase_started_at": phase_start,
        "elapsed_sec": elapsed,
        "turns_count": len(turns),
        "tools_count": parsed["total_tools"],
        "usage": latest_usage,
        "last_event_summary": parsed["last_event_summary"] or current_focus or phase_label,
        "termination_reason": live.get("termination_reason"),
        "error": redact(str(live.get("error") or ""))[:500] or None,
        "subagent_count": len(subagent_refs),
    }

    subagents: list[dict[str, Any]] = []
    if full_detail and subagent_refs:
        for scid, role in list(subagent_refs.items())[:12]:
            slive = _read_json(live_dir() / f"{scid}.json")
            stpath = _transcript_path(scid, slive)
            if slive or stpath:
                smeta, _, _ = _parse_session(scid, slive, stpath, full_detail=False, compact_threshold=compact_threshold)
                smeta["role"] = role
                subagents.append(smeta)
            else:
                subagents.append({"session_id": scid, "role": role, "display_title": role, "state": "completed", "phase": "idle", "phase_label": "Recorded"})

    return session, timeline, subagents


def list_sessions(limit: int = 30) -> list[dict[str, Any]]:
    if type(limit) is not int:
        raise ValueError("limit must be an integer")
    _prune_old_live_files(time.time())
    compact_threshold = int(load_ui_prefs().get("compact_threshold") or DEFAULT_COMPACT_THRESHOLD)
    candidates: dict[str, tuple[dict[str, Any], Path | None, float]] = {}

    ldir = live_dir()
    if ldir.is_dir():
        for p in ldir.glob("*.json"):
            cid = p.stem
            if not valid_id(cid):
                continue
            live = _read_json(p)
            tpath = _transcript_path(cid, live)
            try:
                p_mtime = p.stat().st_mtime
            except OSError:
                continue
            t_mtime = 0.0
            if tpath:
                try:
                    t_mtime = tpath.stat().st_mtime
                except OSError:
                    t_mtime = 0.0
            candidates[cid] = (live, tpath, max(p_mtime, t_mtime))

    bdir = brain_dir()
    if bdir.is_dir():
        for tpath in bdir.glob("*/.system_generated/logs/transcript.jsonl"):
            cid = tpath.parents[2].name
            if not valid_id(cid) or cid in candidates:
                continue
            try:
                mtime = tpath.stat().st_mtime
            except OSError:
                continue
            candidates[cid] = ({}, tpath, mtime)

    ordered = sorted(candidates.items(), key=lambda kv: kv[1][2], reverse=True)[:max(1, min(limit, 50))]
    sessions: list[dict[str, Any]] = []
    for cid, (live, tpath, _) in ordered:
        s, _, _ = _parse_session(cid, live, tpath, full_detail=False, compact_threshold=compact_threshold)
        sessions.append(s)
    sessions.sort(key=lambda s: (0 if s["state"] == "running" else 1, -(_parse_ts(s.get("updated_at")) or 0)))
    return sessions[:max(0, limit)]


def _git_audit(cwd: str) -> dict[str, Any] | None:
    if not cwd or not Path(cwd).is_dir():
        return None
    try:
        top = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=2.5, encoding="utf-8", errors="replace",
        )
        if top.returncode != 0:
            return None
        repo = top.stdout.strip()
        st = subprocess.run(
            ["git", "-C", repo, "status", "--porcelain=v1"],
            capture_output=True, text=True, timeout=2.5, encoding="utf-8", errors="replace",
        )
        files = []
        for line in st.stdout.splitlines()[:120]:
            if len(line) < 4:
                continue
            code = line[:2].strip() or "M"
            path = line[3:].strip().strip('"')
            files.append({"status": code, "path": redact(path)})

        # Prefer diff against HEAD so both staged and unstaged changes are visible; fallback to plain diff on unborn repos
        has_head = subprocess.run(
            ["git", "-C", repo, "rev-parse", "--verify", "HEAD"],
            capture_output=True, text=True, timeout=2.0, encoding="utf-8", errors="replace",
        ).returncode == 0
        diff_args = ["git", "-C", repo, "diff", "HEAD"] if has_head else ["git", "-C", repo, "diff"]
        diff_stat = subprocess.run(
            [*diff_args, "--stat"],
            capture_output=True, text=True, timeout=2.5, encoding="utf-8", errors="replace",
        ).stdout
        patch = subprocess.run(
            [*diff_args, "--no-color"],
            capture_output=True, text=True, timeout=3.0, encoding="utf-8", errors="replace",
        ).stdout
        patch_bytes = redact(patch).encode("utf-8", errors="replace")[:40 * 1024].decode("utf-8", errors="ignore")
        return {
            "repo_root": repo,
            "changed_files": files,
            "diff_stat": redact(diff_stat)[:6000],
            "patch_preview": patch_bytes,
        }
    except (OSError, subprocess.SubprocessError):
        return None


def get_session_detail(session_id: str, include_git: bool = False) -> dict[str, Any] | None:
    if not valid_id(session_id):
        return None
    live = _read_json(live_dir() / f"{session_id}.json")
    tpath = _transcript_path(session_id, live)
    if not live and tpath is None:
        return None
    compact_threshold = int(load_ui_prefs().get("compact_threshold") or DEFAULT_COMPACT_THRESHOLD)
    session, timeline, subagents = _parse_session(
        session_id, live, tpath, full_detail=True, compact_threshold=compact_threshold
    )
    return {
        "session": session,
        "timeline": timeline,
        "subagents": subagents,
        "git_audit": _git_audit(session["cwd"]) if include_git else None,
    }
