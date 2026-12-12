<div align="center">

<img src="assets/logo.svg" alt="Antigravity Monitor Logo" width="84" height="84" />

# Antigravity Monitor（反重力监控）

**专为 Google Antigravity 打造的原生本地实时工作透视面板与防卡死自愈守护插件。**

[![CI](https://github.com/wittyfunn/antigravity-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/wittyfunn/antigravity-monitor/actions/workflows/ci.yml)
[![在线预览](https://img.shields.io/badge/demo-在线交互预览-4f8cff?style=flat-square&logo=githubpages&logoColor=white)](https://wittyfunn.github.io/antigravity-monitor/)
[![跨平台](https://img.shields.io/badge/平台-Windows%20%7C%20macOS%20%7C%20Linux-2b3137?style=flat-square)](#30-秒一键安装)
[![Python](https://img.shields.io/badge/python-3.9%2B%20(零%20pip%20依赖)-3776ab?style=flat-square&logo=python&logoColor=white)](#环境要求)
[![License: MIT](https://img.shields.io/badge/license-MIT-3ad29f?style=flat-square)](LICENSE)

**简体中文** &nbsp;|&nbsp; [**English**](README_EN.md)

<br />

[**在线交互 Demo**](https://wittyfunn.github.io/antigravity-monitor/) &nbsp;·&nbsp;
[**界面预览**](#界面预览) &nbsp;·&nbsp;
[**痛点对比**](#为什么用-antigravity-monitor) &nbsp;·&nbsp;
[**30 秒安装**](#30-秒一键安装) &nbsp;·&nbsp;
[**架构总览**](#架构总览)

<br />

<a href="https://wittyfunn.github.io/antigravity-monitor/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/preview-zh-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/preview-light.png" />
    <img alt="Antigravity Monitor 实时预览" src="docs/screenshots/preview-zh-dark.png" width="100%" />
  </picture>
</a>

<sub>随 GitHub 深浅主题自动切换预览图（Obsidian 黑曜 / Crystal 晶透）— <a href="https://wittyfunn.github.io/antigravity-monitor/">点此在浏览器中直接体验在线交互 Demo</a>。</sub>

</div>

---

## 为什么用 Antigravity Monitor？

复杂任务动辄持续数分钟，原界面常常像个黑盒：看不清 Agent 是在深度思考、等子代理、快触达上下文上限，还是已经静默断流卡死。**Antigravity Monitor** 直接嵌在 Antigravity 原生右侧辅助栏（`aux_pane`）和全局侧栏（`global`）里，零额外 Token 消耗实现全链路透视。

| 没有监控面板时 | 装上 Antigravity Monitor 后 |
| :--- | :--- |
| 长任务卡在思考界面，不知道在跑什么工具、跑了多久 | 精准展示 **思考中 / 执行工具 / 后台子代理 / 已完成 / 执行异常 / 已中止**，带实时秒表与在途工具进度 |
| 上下文悄悄飙升，突然触发自动压缩或缓存命中率暴跌 | 实时 **Context Token 水位仪 + Prompt Cache 命中率**，支持自定义预警阈值（`80k`–`260k`）与 **一键复制 `/compact`** |
| 看代码改动要切去终端手动 `git diff` | 面板内一键展开 **红绿语法高亮 Git Diff**（覆盖已暂存与未暂存 `git diff HEAD`），支持一键复制 |
| 网络闪断报 `EOF` 或代理 TCP 半开僵死，只能干等或手动重发 | **双层防卡死守护**：免代理全平台 `Stop` 钩子自动续跑 + 可选 Mihomo 僵尸连接精准破僵 |
| 依赖重、配置复杂、担心隐私外泄 | **100% 本地运行、零 `pip` 依赖、零前端编译安装**，带 SHA-256 CSP 与敏感凭据自动脱敏 |

---

## 界面预览

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/preview-zh-dark.png" alt="Obsidian 黑曜暗色全局视图" width="100%" />
      <br />
      <sub><b>Obsidian 黑曜暗色 · 全局视图</b> — 实时思考状态、任务清单、子代理关联与可折叠守护条</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/preview-light.png" alt="Crystal 晶透露白亮色主题与红绿 Git Diff" width="100%" />
      <br />
      <sub><b>Crystal 晶透亮色 · 红绿 Git Diff</b> — 一键展开带语法高亮的统一补丁预览</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="35%" align="center" valign="top">
      <img src="docs/screenshots/preview-sidepane.png" alt="窄侧栏 aux_pane 模式" width="100%" />
      <br />
      <sub><b>右侧辅助栏（<code>aux_pane</code>）</b> — 棱镜四星 Logo + 蓝灯 <code>LIVE</code>，紧凑会话切换不挤占空间</sub>
    </td>
    <td width="65%" align="center" valign="top">
      <img src="docs/screenshots/preview-settings.png" alt="设置与防卡死守护抽屉" width="100%" />
      <br />
      <sub><b>设置与防卡死守护抽屉</b> — 中/英秒切、四套色板与强调色、<code>/compact</code> 阈值滑块及 Mihomo 守护配置</sub>
    </td>
  </tr>
</table>

---

## 30 秒一键安装

仓库已预构建单文件前端 `ui/dist/monitor.html`，后端仅依赖 **Python 标准库**，**无需 `npm install`，也无需 `pip install`**。

### 环境要求
- **Google Antigravity**（桌面端或 CLI，支持原生 Plugin / MCP App）
- **Node.js 18+**（用于生命周期钩子与跨平台自动启动器）
- **Python 3.9+**（纯标准库，零第三方依赖）
- *（可选）* 如需 TCP 僵尸流自动破僵，可搭配任意 Mihomo / Clash Meta 客户端

### Windows（PowerShell）

```powershell
git clone https://github.com/wittyfunn/antigravity-monitor.git
cd antigravity-monitor
.\scripts\install.ps1
```

*（可选）* 同时注册后台常驻守护 Sidecar：

```powershell
.\scripts\install.ps1 -InstallSidecar
```

### macOS / Linux

```bash
git clone https://github.com/wittyfunn/antigravity-monitor.git
cd antigravity-monitor
bash scripts/install.sh
```

> **如何打开面板**：安装完成后重启 Antigravity（或重载插件），在对话右侧辅助栏 **`+`** 菜单（`aux_pane`）或左侧全局栏（`global`）点击 **Antigravity Monitor** 即可。

---

## 核心特性

- **实时混合遥测（零阻塞）**：极轻量生命周期钩子（`SessionStart` / `PreInvocation` / `PostInvocation` / `Stop`）结合带 `(mtime_ns, size)` 内存缓存的 `transcript.jsonl` 解析，绝不拦截工具权限审批流。
- **上下文水位仪 + 双通道 `/compact` 复制**：实时显示 Context Token 与 Prompt Cache 命中率；点击顶部 **压缩** 通过「原生系统剪贴板（Win32 Unicode / `pbcopy` / `wl-copy` / `xclip` / `xsel`）+ 浏览器剪贴板」双通道 100% 可靠复制 `/compact`，回到输入框 `Ctrl+V` / `⌘V` 回车即触发宿主原生压缩，彻底避免误发普通文本白耗一轮上下文。
- **全平台双层防卡死守护（代理可选）**：
  - **第一层 · 免代理断流续跑（全平台通用）**：`Stop` 钩子识别到 `unexpected EOF` / 连接重置 / 流超时等瞬时网络中断时自动续跑（单轮最多 2 次，绝不干预用户手动中止或额度报错）。
  - **第二层 · 可选 Mihomo 僵尸连接破僵**：自动探测 Clash Party / Clash Verge Rev / Clash Nyanpasu / FlClash 及 `~/.config/mihomo`（也支持设置页自定义回环地址）；仅在思考超时且下行严格 `0B` 静默、且非安全审核态时才断开僵死连接，**绝不误杀正常长输出**；未装代理的直连用户优雅保持「免代理待机」薄条，零红字打扰。
- **高质感双语前端**：
  - **中 / 英双语**一键切换，偏好自动落盘至 `~/.gemini/antigravity-monitor/ui_prefs.json`。
  - **深浅四套色板**（Obsidian 黑曜 / Warm 暖炭 / Crystal 晶透 / Alabaster 宣纸）+ 四套强调色，并自动兼容同步 `obsidian-prism` 主题插件。
  - **渲染指纹防闪烁**：轮询无变化时不重绘 DOM，运行中划词复制丝滑不断；命令、输出、Diff 与回复均带一键复制。

---

## 架构总览

```mermaid
flowchart LR
    AG["Google Antigravity<br/>(桌面端 / CLI)"] -->|生命周期钩子| HT["hook_telemetry.cjs<br/>(零阻塞遥测 + 断流续跑)"]
    HT --> LIVE["~/.gemini/antigravity-monitor/<br/>live/*.json"]
    AG -->|对话落盘日志| TR["~/.gemini/antigravity/brain/<br/>transcript.jsonl"]

    LIVE --> SR["session_reader.py<br/>(LRU 缓存 + 隐私脱敏 + Git Diff)"]
    TR --> SR
    SR --> MCP["server.py<br/>(Stdio MCP App + 原生剪贴板)"]
    MCP -->|ui://monitor.html| UI["沙箱 MCP App 面板<br/>(右侧辅助栏 / 全局侧栏)"]

    WD["watchdog.py<br/>(可选僵尸流守护)"] -.->|读取活跃态| LIVE
    WD -.->|回环控制 API| MI["Mihomo / Clash Meta<br/>(可选)"]
    WD --> MCP
```

---

## 配置说明与常见问题

点击面板右上角 **⚙ 设置** 即可可视化调整语言、主题色板、`/compact` 提醒阈值（`80k`–`260k`）以及防卡死守护模式（自动探测 / 自定义地址 / 关闭代理仅保留断流续跑）。

<details>
<summary><b>可选环境变量一览</b></summary>

| 环境变量 | 说明 |
| :--- | :--- |
| `ANTIGRAVITY_MONITOR_PYTHON` | 手动指定 Python 3.9+ 可执行文件路径 |
| `ANTIGRAVITY_MONITOR_DATA_DIR` | 自定义运行态目录（默认 `~/.gemini/antigravity-monitor`） |
| `ANTIGRAVITY_MONITOR_BRAIN_DIR` | 自定义 Antigravity `brain` 目录（默认 `~/.gemini/antigravity/brain`） |
| `ANTIGRAVITY_LS_LOG` | 自定义 `language_server.log` 路径 |
| `MIHOMO_CTRL_URL` / `MIHOMO_SECRET` | 手动覆盖 Mihomo 控制口地址与密钥 |

</details>

<details>
<summary><b>为什么点击「压缩」是复制 <code>/compact</code> 而不是直接发送？</b></summary>

经实测与官方文档核对，Antigravity MCP App 的 `app.sendMessage()` 只会以普通用户文本注入对话，绕过输入框的 `/` 斜杠命令解析器，反而会白白唤醒一次模型浪费上下文。通过本机原生剪贴板工具可靠复制 `/compact`，切到输入框按 `Ctrl+V` / `⌘V` 回车即可 100% 触发宿主真正的原生压缩。

</details>

<details>
<summary><b>长思考 30–60 秒频繁报 EOF / Model Unavailable 怎么办？为什么不内置本地 MITM 保活代理？</b></summary>

- **成因区分**：Watchdog 的 Mihomo 破僵针对的是「彻底卡死不报错」的半开僵尸连接（默认 120s+ 0B 下行），而 `Stop` 钩子是在断流后自动续跑。如果模型深度思考仅 20–75 秒就频繁被中转节点因空闲超时踢断（EOF），Monitor 会在守护抽屉给出「疑似短空闲断流」诊断提示，建议优先调大自建节点 `connIdle`（≥300s）或切换稳定节点。
- **不内置 MITM 代理**：为守住本插件「100% 本地只读透视、零流量解密、不注入自签 CA」的安全边界，我们不内置本地 TLS MITM 保活代理。
- **外置保活代理兼容互斥**：如果你通过外部 HTTP/2 保活启动器（配置了 `AGY_LLM_GATEWAY_PROXY_URL`）运行 Antigravity，Monitor 会自动识别该配置线索并默认暂停 Mihomo 自动破僵（仅保留 `Stop` 断流续跑），避免误杀共享 HTTP/2 连接池里的并发会话。

</details>

<details>
<summary><b>安全与隐私承诺</b></summary>

- **100% 本地闭环**：零遥测上报，所有会话、状态和偏好仅存放在本机 `~/.gemini/antigravity-monitor/`。
- **自动脱敏**：内置正则在渲染前自动掩码 API Key、Bearer Token、PEM 私钥与 URL 凭据。
- **严格 CSP**：单文件 HTML 强制 `default-src 'none'; script-src 'sha256-...'`。
- **防 SSRF 与密钥隔离**：自定义代理控制口仅允许本机回环 HTTP（禁用环境代理与重定向），Secret 永不返回前端或写入错误日志（POSIX 下配置文件权限 `0600`）。

</details>

---

## 本地开发与测试

```bash
# 1. 构建单文件前端包（ui/dist/monitor.html）与在线 Demo（docs/index.html）
cd ui && npm install && npm run build

# 2. 运行全套单元测试（18 项）
cd .. && python -m unittest discover -s tests -p "test_*.py" -v

# 3. 执行健康自检
node launcher.cjs --doctor
```

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。如果这个插件帮你在 Antigravity 中提升了开发效率，欢迎点一颗 ⭐ Star！
