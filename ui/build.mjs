import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const { outputFiles } = await build({
  entryPoints: [fileURLToPath(new URL("./src/main.ts", import.meta.url))],
  bundle: true,
  format: "iife",
  target: "es2022",
  minify: true,
  legalComments: "inline",
  write: false,
});

const script = outputFiles[0].text.replace(/<\/script/gi, "<\\/script");
const hash = createHash("sha256").update(script).digest("base64");
const css = await readFile(new URL("./src/styles.css", import.meta.url), "utf8");
const shell = await readFile(new URL("./src/shell.html", import.meta.url), "utf8");
let license = "";
try {
  license = await readFile(new URL("./node_modules/highlight.js/LICENSE", import.meta.url), "utf8");
} catch {
  license = "highlight.js BSD-3-Clause";
}

function wrapHtml({ title, bodyPrefix = "", cspExtra = "" }) {
  const csp =
    "default-src 'none'; script-src 'sha256-" + hash + "'" + cspExtra + "; style-src 'unsafe-inline'";
  return [
    "<!doctype html>",
    '<html lang="en"><head><meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    '<meta http-equiv="Content-Security-Policy" content="' + csp + '">',
    "<!-- highlight.js\n" + license + "\n-->",
    "<title>" + title + "</title><style>" + css + "</style></head>",
    "<body>" + bodyPrefix + shell + "<script>" + script + "</script></body></html>",
  ].join("\n");
}

const html = wrapHtml({ title: "Antigravity Monitor" });
const dist = new URL("./dist/", import.meta.url);
await mkdir(dist, { recursive: true });
await writeFile(new URL("monitor.html", dist), html, "utf8");
console.log("Built ui/dist/monitor.html (" + Buffer.byteLength(html, "utf8") + " bytes)");

// Also generate an interactive static demo for GitHub Pages (docs/index.html)
const nowIso = new Date().toISOString();
const twoMinAgo = new Date(Date.now() - 125_000).toISOString();
const tenMinAgo = new Date(Date.now() - 620_000).toISOString();
const demoMock = {
  theme: "dark",
  prefs: {
    lang: "auto",
    theme: "auto",
    palette: "obsidian",
    light_preset: "crystal",
    accent_tone: "cobalt",
    corner_style: "balanced",
    compact_threshold: 150000,
    watchdog_view: "auto",
  },
  watchdog: {
    daemon_alive: true,
    status_level: "ok",
    proxy_ok: true,
    proxy_source: "Clash Verge Rev",
    proxy_group: "Proxy",
    proxy_type: "Selector",
    current_node: "SG-IEPL-01",
    google_conns_count: 2,
    downlink_idle_sec: 4.2,
    recent_log_errors_15m: 0,
    stalled_count: 0,
    thinking_sessions: [{ conversation_id: "demo-live-01", thinking_sec: 18, stalled: false }],
    stats: { auto_breaks: 1, manual_breaks: 0, stop_continues: 1, last_break_at: tenMinAgo },
    recent_events: [
      {
        ts: tenMinAgo,
        kind: "auto_break",
        message: "Thinking stalled 142s with 0B downlink for 124s; closed 1 zombie connection on SG-IEPL-01 to trigger auto-retry.",
      },
      {
        ts: twoMinAgo,
        kind: "stop_continue",
        message: "Network stream interrupted (unexpected EOF). Auto-resuming (1/2) from where you left off.",
      },
    ],
    config: {
      enabled: true,
      auto_break_zombie: true,
      auto_continue_on_error: true,
      stall_threshold_sec: 135,
      downlink_idle_sec: 120,
      max_breaks_per_turn: 2,
      max_stop_retries: 2,
      notify_desktop: true,
      proxy_mode: "auto",
      controller_url: "",
      has_secret: false,
      proxy_group: "",
    },
  },
  sessions: [
    {
      session_id: "demo-live-01",
      display_title: "Refactor checkout service & add integration tests",
      state: "running",
      phase: "running_tools",
      phase_label: "Running · pytest tests/checkout/",
      turn_number: 4,
      current_focus: "Running checkout integration tests after idempotency fix",
      steps: [
        { title: "Audit payment retry edge cases", status: "done" },
        { title: "Add idempotency key guard in OrderService", status: "done" },
        { title: "Run checkout integration test suite", status: "in_progress" },
        { title: "Review Git diff and summarize changes", status: "pending" },
      ],
      steps_done: 2,
      steps_total: 4,
      active_tools: [
        { name: "run_command", summary: "pytest tests/checkout/ -q", command: "pytest tests/checkout/ -q" },
      ],
      model: "gemini-3-pro",
      cwd: "/workspace/acme-commerce",
      project_name: "acme-commerce",
      started_at: twoMinAgo,
      updated_at: nowIso,
      phase_started_at: new Date(Date.now() - 24_000).toISOString(),
      elapsed_sec: 125,
      turns_count: 4,
      tools_count: 11,
      usage: {
        input_tokens: 41200,
        cache_read_tokens: 118400,
        output_tokens: 3420,
        context_tokens: 159600,
        cache_hit_rate: 74.2,
        compact_warning: true,
        compact_threshold: 150000,
      },
      last_event_summary: "pytest tests/checkout/ -q",
      subagent_count: 1,
    },
    {
      session_id: "demo-sub-02",
      display_title: "Security audit on webhook signature verification",
      state: "completed",
      phase: "idle",
      phase_label: "Completed",
      turn_number: 2,
      current_focus: "Verified constant-time HMAC comparison",
      steps: [],
      steps_done: 0,
      steps_total: 0,
      active_tools: [],
      model: "gemini-3-flash",
      cwd: "/workspace/acme-commerce",
      project_name: "acme-commerce",
      started_at: tenMinAgo,
      updated_at: twoMinAgo,
      elapsed_sec: 42,
      turns_count: 2,
      tools_count: 4,
      usage: {
        input_tokens: 12400,
        cache_read_tokens: 28100,
        output_tokens: 980,
        context_tokens: 40500,
        cache_hit_rate: 69.4,
        compact_warning: false,
        compact_threshold: 150000,
      },
      last_event_summary: "No signature bypass vectors found.",
      subagent_count: 0,
      role: "Security Reviewer",
    },
  ],
  details: {
    "demo-live-01": {
      session: null,
      subagents: [],
      git_audit: {
        repo_root: "/workspace/acme-commerce",
        changed_files: [
          { status: "M", path: "src/checkout/order_service.py" },
          { status: "A", path: "tests/checkout/test_idempotency.py" },
        ],
        diff_stat: " src/checkout/order_service.py | 14 ++++++++++++--\n 1 file changed, 12 insertions(+), 2 deletions(-)",
        patch_preview: [
          "diff --git a/src/checkout/order_service.py b/src/checkout/order_service.py",
          "index 4a21c01..9e84b12 100644",
          "--- a/src/checkout/order_service.py",
          "+++ b/src/checkout/order_service.py",
          "@@ -42,8 +42,18 @@ class OrderService:",
          "     def submit_payment(self, order_id: str, idempotency_key: str) -> Receipt:",
          "-        charge = self.gateway.charge(order_id)",
          "-        return self.repo.save_receipt(order_id, charge)",
          "+        existing = self.repo.find_by_idempotency_key(idempotency_key)",
          "+        if existing is not None:",
          "+            return existing",
          "+        charge = self.gateway.charge(order_id, key=idempotency_key)",
          "+        return self.repo.save_receipt(order_id, charge, key=idempotency_key)",
        ].join("\n"),
      },
      timeline: [
        {
          kind: "user",
          step_index: 0,
          ts: twoMinAgo,
          text: "Refactor checkout payment retries to be idempotent and add integration tests.",
        },
        {
          kind: "turn",
          turn_index: 1,
          step_index: 1,
          ts: twoMinAgo,
          model: "gemini-3-pro",
          thinking: "Need to inspect OrderService.submit_payment and verify whether the repository enforces a unique constraint on idempotency_key before adding tests.",
          content: "I have added an idempotency lookup before calling the payment gateway and dispatched a security reviewer subagent to double-check webhook verification.",
          tools: [
            {
              name: "edit_file",
              summary: "src/checkout/order_service.py",
              file_path: "src/checkout/order_service.py",
              status: "done",
              duration_sec: 0.42,
              output: "Updated src/checkout/order_service.py (+12 -2)",
            },
            {
              name: "run_command",
              summary: "pytest tests/checkout/ -q",
              command: "pytest tests/checkout/ -q",
              is_shell: true,
              status: "running",
              duration_sec: null,
              output: null,
            },
          ],
        },
      ],
    },
    "demo-sub-02": {
      session: null,
      subagents: [],
      git_audit: null,
      timeline: [
        {
          kind: "user",
          step_index: 0,
          ts: tenMinAgo,
          text: "Audit webhook HMAC signature verification for timing leaks.",
        },
        {
          kind: "turn",
          turn_index: 1,
          step_index: 1,
          ts: twoMinAgo,
          model: "gemini-3-flash",
          thinking: "Checking hmac.compare_digest usage across webhook handlers.",
          content: "Verified: all webhook handlers use hmac.compare_digest with UTF-8 encoded digests.",
          tools: [
            {
              name: "read_file",
              summary: "src/checkout/webhook.py",
              file_path: "src/checkout/webhook.py",
              status: "done",
              duration_sec: 0.12,
              output: "1: import hmac\n2: import hashlib\n3: def verify(secret: bytes, body: bytes, sig: str) -> bool:\n4:     expected = hmac.new(secret, body, hashlib.sha256).hexdigest()\n5:     return hmac.compare_digest(expected, sig)",
            },
          ],
        },
      ],
    },
  },
};
demoMock.details["demo-live-01"].session = demoMock.sessions[0];
demoMock.details["demo-live-01"].subagents = [demoMock.sessions[1]];
demoMock.details["demo-sub-02"].session = demoMock.sessions[1];

const mockScript =
  "window.__AG_MONITOR_MOCK__=" +
  JSON.stringify(demoMock).replace(/<\/script/gi, "<\\/script") +
  ";(()=>{const m=window.__AG_MONITOR_MOCK__,n=Date.now();if(m&&m.sessions&&m.sessions[0]){m.sessions[0].phase_started_at=new Date(n-18e3).toISOString();m.sessions[0].updated_at=new Date(n).toISOString();}})();";
const mockHash = createHash("sha256").update(mockScript).digest("base64");
const demoHtml = wrapHtml({
  title: "Antigravity Monitor · Interactive Demo",
  bodyPrefix: "<script>" + mockScript + "</script>",
  cspExtra: " 'sha256-" + mockHash + "'",
});
const docsDir = new URL("../docs/", import.meta.url);
await mkdir(docsDir, { recursive: true });
await writeFile(new URL("index.html", docsDir), demoHtml, "utf8");
console.log("Built docs/index.html (" + Buffer.byteLength(demoHtml, "utf8") + " bytes)");
