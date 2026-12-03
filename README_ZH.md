# Antigravity Monitor（反重力监控）

[English](README.md) · [在线交互预览 Demo](https://wittyfunn.github.io/antigravity-monitor/)

专为 **Google Antigravity**（桌面端 & CLI）打造的原生本地**实时工作监控面板 + 防卡死自愈守护**插件。

在对话右侧辅助栏或全局侧栏中，实时透视 Agent 的思考阶段、在途工具、任务步骤清单、关联子代理、上下文 Token 与缓存命中率、红绿 Git Diff、一键 `/compact` 压缩，以及全平台网络断流自愈。

---

## 核心特性

- **实时混合遥测（零阻塞）**：极轻量生命周期钩子（`SessionStart` / `PreInvocation` / `PostInvocation` / `Stop`）结合带 `(mtime, size)` 内存缓存的 `transcript.jsonl` 解析，精准区分「思考中 / 执行工具 / 后台子代理 / 已完成 / 执行异常 / 已中止」，不拦截权限审批流。
- **上下文水位仪 + 一键复制 `/compact`**：实时展示 Context Token 与 Prompt Cache 命中率，支持在设置中自定义预警阈值（默认 `150k`）；点击顶部 **压缩** 通过前后端双通道剪贴板可靠复制 `/compact`（兼容沙箱 iframe），在聊天输入框粘贴并回车即可触发宿主原生压缩。
- **按需红绿 Git Diff**：一键查看工作区全部未提交改动（含已暂存与未暂存 `git diff HEAD`），带语法高亮与一键复制。
- **全平台防卡死守护（代理可选）**：
  - **免代理全平台通用**：`Stop` 钩子检测到 `unexpected EOF` / 连接重置 / 流超时等网络异常时自动续跑（单轮最多 2 次，绝不干扰用户手动中止或配额报错）。
  - **可选 Mihomo / Clash Meta 僵尸流破僵**：自动探测 Windows / macOS / Linux 上的 Clash Party、Clash Verge Rev、Clash Nyanpasu、FlClash 及 `~/.config/mihomo`，也支持在设置面板手动填写控制口与密钥；自动从活跃连接链路识别当前出口节点，无需手动配策略组名。
  - **直连用户零红字干扰**：未检测到 Mihomo 代理时优雅保持「免代理待机」薄条状态，绝不报红报错。
- **清爽高质感前端**：
  - **中 / 英双语**自动识别与一键切换，偏好持久化到 `~/.gemini/antigravity-monitor/ui_prefs.json`。
  - **深浅双主题与多套色板**（Obsidian / Warm / Crystal / Alabaster + Cobalt / Iris / Amber / Mono 强调色，并自动兼容同步 `obsidian-prism` 主题插件）。
  - **防闪烁指纹比对**：内容无变更时不重写 DOM，实时运行中也可顺畅划词复制；所有命令、输出、Diff、回复均提供一键复制按钮。
- **100% 本地运行与隐私脱敏**：不上传任何数据，内置正则自动脱敏 API Key、Bearer Token、私钥与 URL 凭据；单文件构建带 SHA-256 CSP 保护。

---

## 环境要求

- **Google Antigravity**（支持原生 Plugin / MCP App）
- **Node.js 18+**（用于生命周期钩子与跨平台自动启动器）
- **Python 3.9+**（纯标准库，**无需安装任何 pip 依赖**）
- *（可选）* 如需 TCP 僵尸流破僵，可搭配任意 Mihomo / Clash Meta 客户端

---

## 一键安装（零前端编译）

仓库已预构建 `ui/dist/monitor.html`，下载后直接运行脚本即可，无需手动 `npm install`。

### Windows（PowerShell）

```powershell
git clone https://github.com/wittyfunn/antigravity-monitor.git
cd antigravity-monitor
.\scripts\install.ps1
```

*（可选）* 同时注册后台守护 Sidecar：

```powershell
.\scripts\install.ps1 -InstallSidecar
```

### macOS / Linux

```bash
git clone https://github.com/wittyfunn/antigravity-monitor.git
cd antigravity-monitor
bash scripts/install.sh
```

安装完成后重启 Antigravity（或重载插件），即可在右侧辅助栏或全局侧栏打开 **Antigravity Monitor**。

---

## 本地开发与测试

```bash
# 构建单文件前端包（ui/dist/monitor.html）与 GitHub Pages 在线 Demo（docs/index.html）
cd ui
npm install
npm run build

# 运行全套单元测试
cd ..
python -m unittest discover -s tests -p "test_*.py" -v

# 执行健康自检
node launcher.cjs --doctor
```

## 开源协议

[MIT](LICENSE)
