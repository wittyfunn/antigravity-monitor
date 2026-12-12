<div align="center">

<img src="assets/logo.svg" alt="Antigravity Monitor Logo" width="84" height="84" />

# Antigravity Monitor

**Native, local-first live activity monitor & anti-freeze watchdog for Google Antigravity.**

[![CI](https://github.com/wittyfunn/antigravity-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/wittyfunn/antigravity-monitor/actions/workflows/ci.yml)
[![Live Demo](https://img.shields.io/badge/demo-interactive%20preview-4f8cff?style=flat-square&logo=githubpages&logoColor=white)](https://wittyfunn.github.io/antigravity-monitor/)
[![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-2b3137?style=flat-square)](#quick-install)
[![Python](https://img.shields.io/badge/python-3.9%2B%20(zero%20pip%20deps)-3776ab?style=flat-square&logo=python&logoColor=white)](#requirements)
[![License: MIT](https://img.shields.io/badge/license-MIT-3ad29f?style=flat-square)](LICENSE)

[**简体中文**](README.md) &nbsp;|&nbsp; **English**

<br />

[**Live Interactive Demo**](https://wittyfunn.github.io/antigravity-monitor/) &nbsp;·&nbsp;
[**Screenshots**](#screenshots) &nbsp;·&nbsp;
[**Why Monitor?**](#why-antigravity-monitor) &nbsp;·&nbsp;
[**Quick Install**](#quick-install) &nbsp;·&nbsp;
[**Architecture**](#architecture)

<br />

<a href="https://wittyfunn.github.io/antigravity-monitor/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/preview-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/preview-light.png" />
    <img alt="Antigravity Monitor Preview" src="docs/screenshots/preview-dark.png" width="100%" />
  </picture>
</a>

<sub>Adapts automatically to your GitHub theme (Obsidian Dark / Crystal Light) — <a href="https://wittyfunn.github.io/antigravity-monitor/">try the live interactive demo in your browser</a>.</sub>

</div>

---

## Why Antigravity Monitor?

Long agentic turns often feel like a black box — you do not know whether the model is actively thinking, waiting on a subagent, approaching context compaction, or silently stuck on a dead TCP stream. **Antigravity Monitor** brings full, zero-token telemetry directly into Antigravity's native side pane (`aux_pane`) and global sidebar (`global`).

| Without Monitor | With Antigravity Monitor |
| :--- | :--- |
| Blindly guessing what the agent is doing during long turns | Live **Thinking / Running Tools / Background / Completed / Error / Canceled** states with a ticking stopwatch & in-flight tool chips |
| Surprise auto-compaction or degraded prompt cache hits | Live **Context Token Gauge + Prompt Cache hit rate**, customizable alert threshold (`80k`–`260k`), and **one-click `/compact` copy** |
| Switching terminals just to inspect what changed | On-demand **Red/Green Unified Git Diff** (`git diff HEAD`, staged + unstaged) with syntax highlighting & 1-click copy |
| Silent stream freezes (`EOF` drops or half-open proxy TCP sockets) | **Two-layer Anti-Freeze Watchdog**: zero-proxy `Stop`-hook auto-resume for everyone + optional Mihomo zombie-stream auto-reset |
| Heavy external dashboards or cloud telemetry | **100% local, zero `pip` deps, zero build install**, strict SHA-256 CSP, and automatic secret redaction |

---

## Screenshots

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/preview-dark.png" alt="Obsidian Dark Desktop View" width="100%" />
      <br />
      <sub><b>Obsidian Dark · Global View</b> — Live thinking status, task steps, subagents & collapsible watchdog</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/preview-light.png" alt="Crystal Light with Red/Green Git Diff" width="100%" />
      <br />
      <sub><b>Crystal Light · On-Demand Git Diff</b> — Syntax-highlighted staged & unstaged unified diffs</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="35%" align="center" valign="top">
      <img src="docs/screenshots/preview-sidepane.png" alt="Compact Side Pane Mode" width="100%" />
      <br />
      <sub><b>Side Pane (<code>aux_pane</code>)</b> — Prism logo + glowing blue <code>LIVE</code> badge, compact switcher & zero clutter</sub>
    </td>
    <td width="65%" align="center" valign="top">
      <img src="docs/screenshots/preview-settings.png" alt="Preferences and Watchdog Drawer" width="100%" />
      <br />
      <sub><b>Preferences & Watchdog Drawer</b> — Instant EN/中文 switch, Dark/Light palettes, accent tones, <code>/compact</code> slider & optional Mihomo recovery settings</sub>
    </td>
  </tr>
</table>

---

## Quick Install

Prebuilt `ui/dist/monitor.html` is included in the repository and the backend uses **Python standard library only** — **no `npm install`, no `pip install` needed**.

### Requirements
- **Google Antigravity** (Desktop or CLI with Plugin / MCP App support)
- **Node.js 18+** (lifecycle hooks & cross-platform launcher)
- **Python 3.9+** (standard library only)
- *(Optional)* Any Mihomo / Clash Meta client if you want automatic zombie TCP stream resets

### macOS / Linux

```bash
git clone https://github.com/wittyfunn/antigravity-monitor.git
cd antigravity-monitor
bash scripts/install.sh
```

### Windows (PowerShell)

```powershell
git clone https://github.com/wittyfunn/antigravity-monitor.git
cd antigravity-monitor
.\scripts\install.ps1
```

*(Optional)* Also register the background watchdog Sidecar on Windows:

```powershell
.\scripts\install.ps1 -InstallSidecar
```

> **Open the panel**: Restart Antigravity (or reload plugins), then open **Antigravity Monitor** from the chat side-pane **`+`** menu (`aux_pane`) or the left global sidebar (`global`).

---

## Key Features

- **Zero-Blocking Hybrid Telemetry**: Lightweight lifecycle hooks (`SessionStart`, `PreInvocation`, `PostInvocation`, `Stop`) paired with `(mtime_ns, size)`-cached `transcript.jsonl` parsing — never intercepts tool approval flows.
- **Context Gauge & Reliable `/compact` Copy**: Tracks active context tokens and prompt cache hit rate. Clicking **Compact** copies `/compact` via a **dual-channel clipboard** (native OS clipboard via `app_copy_clipboard` — Win32 Unicode / `pbcopy` / `wl-copy` / `xclip` / `xsel` — with Web Clipboard fallback) so it works reliably inside sandboxed MCP App iframes without wasting a model turn.
- **Two-Layer Anti-Freeze Watchdog (Proxy Optional)**:
  - **Layer 1 — Zero-Proxy EOF Auto-Resume (All Platforms)**: When a turn terminates with a transient network error (`unexpected EOF`, connection reset, stream idle timeout), the `Stop` hook automatically resumes execution (up to 2 retries per turn; never overrides user cancellation or quota errors).
  - **Layer 2 — Optional Mihomo / Clash Meta Zombie Reset**: Auto-discovers Clash Party, Clash Verge Rev, Clash Nyanpasu, FlClash, or `~/.config/mihomo` (or uses a custom loopback controller URL). Only triggers when a session stalls in `thinking` with `0B` downlink for the full threshold and no safety monitor is active — **never interrupts active long outputs**. Direct users with no proxy gracefully stay in clean **Standby** mode with zero red warnings.
- **Crafted Bilingual UI**:
  - Instant **English / 中文** switching persisted to `~/.gemini/antigravity-monitor/ui_prefs.json`.
  - **4 Theme Presets** (Obsidian, Warm, Crystal, Alabaster) + **4 Accent Tones** (Cobalt, Iris, Amber, Monochrome) + automatic sync with `obsidian-prism` if installed.
  - **Render Fingerprinting** prevents 1.2s polling from wiping your text selection, plus one-click copy on commands, outputs, diffs, and replies.

---

## Architecture

```mermaid
flowchart LR
    AG["Google Antigravity<br/>(Desktop / CLI)"] -->|Lifecycle Hooks| HT["hook_telemetry.cjs<br/>(Non-blocking + EOF Resume)"]
    HT --> LIVE["~/.gemini/antigravity-monitor/<br/>live/*.json"]
    AG -->|Conversation Logs| TR["~/.gemini/antigravity/brain/<br/>transcript.jsonl"]

    LIVE --> SR["session_reader.py<br/>(LRU Cache + Redaction + Git Diff)"]
    TR --> SR
    SR --> MCP["server.py<br/>(Stdio MCP App + Native Clipboard)"]
    MCP -->|ui://monitor.html| UI["Sandboxed MCP App UI<br/>(Side Pane / Global View)"]

    WD["watchdog.py<br/>(Optional Zombie Stream Guard)"] -.->|Read State| LIVE
    WD -.->|Auto-Detect Loopback API| MI["Mihomo / Clash Meta<br/>(Optional)"]
    WD --> MCP
```

---

## Configuration & FAQ

Click the **⚙ Settings** button in the top-right corner of the panel to adjust language, dark/light theme, palettes, `/compact` alert threshold (`80k`–`260k`), and watchdog mode (`Auto-detect` / `Custom URL` / `Off`).

<details>
<summary><b>Optional Environment Variables</b></summary>

| Variable | Purpose |
| :--- | :--- |
| `ANTIGRAVITY_MONITOR_PYTHON` | Explicit Python 3.9+ binary path |
| `ANTIGRAVITY_MONITOR_DATA_DIR` | Override runtime state directory (default `~/.gemini/antigravity-monitor`) |
| `ANTIGRAVITY_MONITOR_BRAIN_DIR` | Override Antigravity brain directory (default `~/.gemini/antigravity/brain`) |
| `ANTIGRAVITY_LS_LOG` | Override `language_server.log` path |
| `MIHOMO_CTRL_URL` / `MIHOMO_SECRET` | Override Mihomo controller endpoint and bearer secret |

</details>

<details>
<summary><b>Why does the Compact button copy <code>/compact</code> instead of auto-sending it?</b></summary>

Antigravity's MCP App `app.sendMessage()` injects plain text into the conversation and bypasses the chat box's `/` slash-command parser, which would wake the model on a wasted turn without actually compacting. Copying `/compact` through our native OS clipboard tool lets you paste (`Ctrl+V` / `⌘V`) and hit `Enter` to trigger Antigravity's genuine host-side compaction reliably.

</details>

<details>
<summary><b>Frequent EOF / Model Unavailable during 30–60s thinking? Why no built-in MITM keep-alive proxy?</b></summary>

- **Root-cause separation**: Mihomo zombie recovery targets silent half-open dead sockets (default 120s+ 0B downlink), while the `Stop` hook resumes after a dropped stream. If your proxy node drops idle connections after 20–75s during deep thinking, Monitor surfaces a "Suspected short-idle EOF" diagnostic hint in the watchdog drawer—consider raising your node's `connIdle` (≥300s), switching nodes, or using an external keep-alive launcher.
- **Zero-MITM boundary**: To preserve our strict "100% local read-only observability, zero TLS interception, no custom CA" security promise, Antigravity Monitor deliberately does not bundle a local MITM proxy.
- **External gateway coexistence guard**: When Antigravity is launched with `AGY_LLM_GATEWAY_PROXY_URL`, Monitor detects the config clue and automatically mutes Mihomo auto-break by default (keeping `Stop` auto-resume active) so shared multiplexed HTTP/2 streams are never interrupted.

</details>

<details>
<summary><b>Security & Privacy Guarantees</b></summary>

- **100% Local**: Zero external network calls or analytics; all state lives under `~/.gemini/antigravity-monitor/`.
- **Secret Redaction**: Built-in regex redaction masks API keys, bearer tokens, PEM private keys, and URL credentials before rendering.
- **Hardened Single-File UI**: Enforces strict `Content-Security-Policy` (`default-src 'none'; script-src 'sha256-...'`).
- **Loopback-Only Proxy Control**: Custom Mihomo URLs are restricted to local loopback HTTP with environment proxies and redirects disabled; controller secrets are never exposed to the UI or error logs (`0600` on POSIX).

</details>

---

## Development

```bash
# 1. Build single-file UI bundle (ui/dist/monitor.html) & GitHub Pages demo (docs/index.html)
cd ui && npm install && npm run build

# 2. Run unit test suite (18 tests)
cd .. && python -m unittest discover -s tests -p "test_*.py" -v

# 3. Verify launcher & plugin health
node launcher.cjs --doctor
```

---

## License

Released under the [MIT License](LICENSE). If this plugin improves your Antigravity workflow, consider giving the repo a ⭐!
