# Antigravity Monitor

[简体中文](README_ZH.md) · [Interactive Demo](https://wittyfunn.github.io/antigravity-monitor/)

A native, local-first **real-time activity monitor & anti-freeze watchdog** plugin for **Google Antigravity** (Desktop & CLI).

Inspect live thinking turns, in-flight tools, task checklist progress, subagent sessions, context token & prompt-cache hit rates, red/green Git diffs, one-click `/compact`, and optional anti-freeze recovery — all in a sleek side pane or full global view.

---

## Highlights

- **Real-Time Hybrid Telemetry (Zero Blocking)**: Lightweight lifecycle hooks (`SessionStart`, `PreInvocation`, `PostInvocation`, `Stop`) paired with `(mtime, size)`-cached `transcript.jsonl` parsing accurately distinguish **Thinking**, **Running Tools**, **Background / Subagent**, **Completed**, **Error**, and **Canceled** states without intercepting tool permission flows.
- **Context Gauge + One-Click `/compact` Copy**: Live context token meter with cache hit rate and customizable warning threshold (default `150k`). Click **Compact** to reliably copy `/compact` via dual-channel (native OS + browser) clipboard so you can paste & press Enter in chat to trigger Antigravity's native slash-command compaction.
- **On-Demand Red/Green Git Diff**: Inspect both staged and unstaged changes (`git diff HEAD`) with syntax highlighting and one-click copy.
- **Universal Anti-Freeze Watchdog (Proxy Optional)**:
  - **Works without any proxy**: The `Stop` hook automatically resumes sessions interrupted by unexpected network `EOF` / stream timeouts (up to 2 retries per turn; never overrides user cancellation or quota errors).
  - **Optional Mihomo / Clash Meta recovery**: Automatically detects local Clash Party, Clash Verge Rev, Clash Nyanpasu, FlClash, or `~/.config/mihomo` — or use a custom controller URL in Settings. When a turn truly stalls in `thinking` with `0B` downlink and no safety monitor running, it resets only the zombie Google API TCP stream to trigger Antigravity's native ~4s retry.
  - **Zero red-error clutter for direct users**: If no Mihomo client is present, the watchdog gracefully stays in compact **Standby** mode.
- **Polished Cross-Platform UI**:
  - **EN / 中文 bilingual** with instant switching and persistent preferences (`~/.gemini/antigravity-monitor/ui_prefs.json`).
  - **Dark & Light Themes** (Obsidian, Warm, Crystal, Alabaster + Cobalt/Iris/Amber/Monochrome accents + optional automatic sync with `obsidian-prism`).
  - **No-flicker polling** via render fingerprinting (select and copy text smoothly during live runs) + one-click copy on commands, outputs, diffs, and replies.
- **100% Local & Privacy-First**: Runs entirely on your machine with zero external telemetry. Built-in regex redaction masks API keys, bearer tokens, private keys, and URL credentials before rendering.

---

## Requirements

- **Google Antigravity** (Desktop or CLI with Plugin / MCP App support)
- **Node.js 18+** (for lifecycle hooks & cross-platform launcher)
- **Python 3.9+** (standard library only — zero `pip install` needed!)
- *(Optional)* Any Mihomo / Clash Meta client if you want zombie TCP stream auto-reset

---

## Quick Install (Zero Build Needed)

Prebuilt `ui/dist/monitor.html` is included in this repository so you do not need to run `npm install` just to use the plugin.

### Windows (PowerShell)

```powershell
git clone https://github.com/wittyfunn/antigravity-monitor.git
cd antigravity-monitor
.\scripts\install.ps1
```

*(Optional)* Also register the background watchdog Sidecar:

```powershell
.\scripts\install.ps1 -InstallSidecar
```

### macOS / Linux

```bash
git clone https://github.com/wittyfunn/antigravity-monitor.git
cd antigravity-monitor
bash scripts/install.sh
```

Then restart Antigravity (or reload plugins) and open **Antigravity Monitor** from the chat side pane (`aux_pane`) or global sidebar (`global`).

---

## Configuration & Settings

Click the **⚙ Settings** button in the top-right corner of the monitor panel to customize:

- **Language & Appearance**: Auto / English / 中文, Dark / Light, Palette, Accent tone, Corner style
- **Context Alert Threshold**: `80k` – `260k` tokens (default `150k`)
- **Anti-Freeze Watchdog**:
  - **Auto-detect** (Clash Party / Clash Verge Rev / Clash Nyanpasu / FlClash / `~/.config/mihomo`)
  - **Custom URL** (controller URL, optional bearer secret, optional proxy group)
  - **Off (EOF resume only)** for direct / VPN / non-Mihomo environments
  - **Stall threshold** (`45s` – `240s`, default `135s`) and desktop recovery notifications

### Environment Variables (Optional)

| Variable | Purpose |
| :--- | :--- |
| `ANTIGRAVITY_MONITOR_PYTHON` | Explicit Python 3.9+ binary path |
| `ANTIGRAVITY_MONITOR_DATA_DIR` | Override runtime state directory (default `~/.gemini/antigravity-monitor`) |
| `ANTIGRAVITY_MONITOR_BRAIN_DIR` | Override Antigravity brain directory (default `~/.gemini/antigravity/brain`) |
| `ANTIGRAVITY_LS_LOG` | Override `language_server.log` path |
| `MIHOMO_CTRL_URL` / `MIHOMO_SECRET` | Override Mihomo controller endpoint and secret |

---

## Development

```bash
# 1. Build single-file UI bundle (ui/dist/monitor.html) and interactive demo (docs/index.html)
cd ui
npm install
npm run build

# 2. Run unit tests
cd ..
python -m unittest discover -s tests -p "test_*.py" -v

# 3. Run health check
node launcher.cjs --doctor
```

---

## Security & Privacy

- All session transcripts, live hook files, and preferences remain strictly local (`~/.gemini/antigravity-monitor/`).
- Built-in single-file HTML bundle enforces a strict `Content-Security-Policy` (`default-src 'none'; script-src 'sha256-...'`).
- Mihomo controller secrets are kept in memory / local config only and are **never** sent to the frontend UI or logs.

## License

[MIT](LICENSE)
