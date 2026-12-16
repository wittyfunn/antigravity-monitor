import { App } from '@modelcontextprotocol/ext-apps';
import { diffRows, escapeHtml, highlightShell, renderToolOutput } from './highlighting';
import { createTranslator, detectLang, type Lang } from './i18n';

type Usage = {
  input_tokens: number;
  cache_read_tokens: number;
  output_tokens: number;
  context_tokens: number;
  cache_hit_rate: number;
  compact_warning: boolean;
  compact_threshold?: number;
};

type StepItem = { title: string; status: string };
type ToolItem = {
  name: string;
  summary: string;
  command?: string | null;
  file_path?: string | null;
  is_shell?: boolean;
  role?: string | null;
  status: string;
  duration_sec?: number | null;
  output?: string | null;
};

type SessionSummary = {
  session_id: string;
  display_title: string;
  state: string;
  stale?: boolean;
  phase: string;
  phase_label: string;
  turn_number?: number;
  current_focus?: string;
  steps?: StepItem[];
  steps_done?: number;
  steps_total?: number;
  active_tools?: { name: string; summary: string; command?: string | null }[];
  model?: string;
  cwd?: string;
  project_name?: string;
  started_at?: string | null;
  updated_at?: string | null;
  phase_started_at?: string | null;
  elapsed_sec?: number;
  turns_count?: number;
  tools_count?: number;
  usage?: Usage | null;
  last_event_summary?: string;
  error?: string | null;
  subagent_count?: number;
  role?: string;
};

type TimelineItem =
  | { kind: 'user'; step_index?: number; ts?: string | null; text: string }
  | {
      kind: 'turn';
      turn_index: number;
      step_index?: number;
      ts?: string | null;
      model?: string;
      thinking?: string;
      content?: string;
      usage?: Usage | null;
      tools: ToolItem[];
    };

type GitAudit = {
  repo_root: string;
  changed_files: { status: string; path: string }[];
  diff_stat: string;
  patch_preview: string;
};

type SessionDetail = {
  session: SessionSummary;
  timeline: TimelineItem[];
  subagents: SessionSummary[];
  git_audit?: GitAudit | null;
};

type PrismTheme = {
  palette?: string;
  light_preset?: string;
  accent_tone?: string;
  corner_style?: string;
  ambient_intensity?: string;
  motion_level?: string;
  code_font?: string;
  code_font_custom?: string;
  code_ligatures?: boolean;
};

type UiPrefs = {
  lang: 'auto' | 'zh' | 'zh-TW' | 'en';
  theme: 'auto' | 'dark' | 'light';
  palette: 'auto' | 'obsidian' | 'warm' | 'host';
  light_preset: 'auto' | 'crystal' | 'alabaster';
  accent_tone: 'auto' | 'follow' | 'cobalt' | 'iris' | 'amber' | 'mono';
  corner_style: 'auto' | 'balanced' | 'sharp' | 'soft';
  compact_threshold: number;
  watchdog_view: 'auto' | 'expanded' | 'collapsed';
};

type WatchdogConfig = {
  enabled: boolean;
  auto_break_zombie: boolean;
  auto_continue_on_error: boolean;
  stall_threshold_sec: number;
  downlink_idle_sec: number;
  max_breaks_per_turn: number;
  max_stop_retries: number;
  notify_desktop?: boolean;
  respect_external_gateway?: boolean;
  proxy_mode?: 'auto' | 'custom' | 'disabled';
  controller_url?: string;
  has_secret?: boolean;
  proxy_group?: string;
};

type ExternalGatewayClue = {
  detected: boolean;
  proxy_hint?: string;
  has_custom_ca?: boolean;
  source?: string;
  auto_break_muted?: boolean;
};

type EofDiagnosis = {
  suspected_short_idle: boolean;
  short_idle_eof_count_30m: number;
  recent_eof_count_30m: number;
  affected_sessions: number;
  last_phase_sec?: number | null;
};

type WatchdogState = {
  daemon_alive: boolean;
  status_level: 'ok' | 'warn' | 'danger' | 'paused' | 'offline' | 'standby';
  proxy_ok: boolean;
  proxy_source?: string;
  proxy_error?: string;
  proxy_group?: string;
  proxy_type?: string;
  current_node?: string;
  google_conns_count: number;
  downlink_idle_sec: number;
  recent_log_errors_15m?: number;
  stalled_count?: number;
  thinking_sessions?: { conversation_id: string; thinking_sec: number; stalled: boolean }[];
  external_gateway?: ExternalGatewayClue;
  eof_diagnosis?: EofDiagnosis;
  stats?: { auto_breaks?: number; manual_breaks?: number; stop_continues?: number; last_break_at?: string | null };
  recent_events?: { ts: string; kind: string; message: string }[];
  config?: WatchdogConfig;
};

declare global {
  interface Window {
    __AG_MONITOR_MOCK__?: {
      sessions: SessionSummary[];
      details: Record<string, SessionDetail>;
      prism?: PrismTheme;
      prefs?: Partial<UiPrefs>;
      watchdog?: WatchdogState;
      theme?: 'dark' | 'light';
    };
  }
}

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const brandSubEl = $<HTMLSpanElement>('brand-sub');
const sideListEl = $<HTMLDivElement>('side-list');
const sideSearchEl = $<HTMLInputElement>('side-search');
const pickerEl = $<HTMLDetailsElement>('session-picker');
const pickerTriggerEl = $<HTMLElement>('session-trigger');
const pickerSearchEl = $<HTMLInputElement>('picker-search');
const pickerOptionsEl = $<HTMLDivElement>('picker-options');
const filterAllBtn = $<HTMLButtonElement>('filter-all');
const filterRunBtn = $<HTMLButtonElement>('filter-running');
const filterAllLabelEl = $<HTMLSpanElement>('filter-all-label');
const filterRunLabelEl = $<HTMLSpanElement>('filter-running-label');
const countAllEl = $<HTMLSpanElement>('count-all');
const countRunEl = $<HTMLSpanElement>('count-running');
const threadMetaEl = $<HTMLDivElement>('thread-meta');
const ctxChipEl = $<HTMLButtonElement>('ctx-chip');
const compactBtnEl = $<HTMLButtonElement>('compact-btn');
const compactLabelEl = $<HTMLSpanElement>('compact-label');
const gitBtnEl = $<HTMLButtonElement>('git-btn');
const gitLabelEl = $<HTMLSpanElement>('git-label');
const followBtnEl = $<HTMLButtonElement>('follow-btn');
const followLongEl = $<HTMLSpanElement>('follow-long');
const followLabelEl = $<HTMLSpanElement>('follow-label');
const langBtnEl = $<HTMLButtonElement>('lang-btn');
const themeBtnEl = $<HTMLButtonElement>('theme-btn');
const settingsBtnEl = $<HTMLButtonElement>('settings-btn');
const refreshBtnEl = $<HTMLButtonElement>('refresh-btn');
const noticeEl = $<HTMLParagraphElement>('notice');
const wdBarEl = $<HTMLDivElement>('watchdog-bar');
const wdExpandBtn = $<HTMLButtonElement>('wd-expand-btn');
const wdTitleEl = $<HTMLSpanElement>('wd-title');
const wdNodeEl = $<HTMLSpanElement>('wd-node');
const wdSummaryEl = $<HTMLSpanElement>('wd-summary');
const wdDrawerEl = $<HTMLDivElement>('wd-drawer');
const wdAutoBreakBtn = $<HTMLButtonElement>('wd-auto-break');
const wdAutoBreakLabelEl = $<HTMLSpanElement>('wd-auto-break-label');
const wdAutoContBtn = $<HTMLButtonElement>('wd-auto-cont');
const wdAutoContLabelEl = $<HTMLSpanElement>('wd-auto-cont-label');
const wdOpenSettingsBtn = $<HTMLButtonElement>('wd-open-settings');
const wdBreakBtn = $<HTMLButtonElement>('wd-break-btn');
const wdBreakLabelEl = $<HTMLSpanElement>('wd-break-label');
const wdHintsEl = $<HTMLDivElement>('wd-hints');
const wdEventsEl = $<HTMLDivElement>('wd-events');
const feedScrollEl = $<HTMLDivElement>('feed-scroll');
const feedBodyEl = $<HTMLDivElement>('feed-body');

// Settings drawer controls
const settingsBackdropEl = $<HTMLDivElement>('settings-backdrop');
const settingsDrawerEl = $<HTMLElement>('settings-drawer');
const settingsCloseBtn = $<HTMLButtonElement>('settings-close');
const prefLangEl = $<HTMLSelectElement>('pref-lang');
const prefThemeEl = $<HTMLSelectElement>('pref-theme');
const prefPaletteEl = $<HTMLSelectElement>('pref-palette');
const prefLightPresetEl = $<HTMLSelectElement>('pref-light-preset');
const prefAccentEl = $<HTMLSelectElement>('pref-accent');
const prefCornerEl = $<HTMLSelectElement>('pref-corner');
const prefCompactThrEl = $<HTMLInputElement>('pref-compact-thr');
const prefCompactThrValEl = $<HTMLSpanElement>('pref-compact-thr-val');
const wdProxyModeEl = $<HTMLSelectElement>('wd-proxy-mode');
const wdCustomFieldsEl = $<HTMLDivElement>('wd-custom-fields');
const wdCtrlUrlEl = $<HTMLInputElement>('wd-ctrl-url');
const wdCtrlSecretEl = $<HTMLInputElement>('wd-ctrl-secret');
const wdProxyGroupEl = $<HTMLInputElement>('wd-proxy-group');
const wdStallThrEl = $<HTMLInputElement>('wd-stall-thr');
const wdStallThrValEl = $<HTMLSpanElement>('wd-stall-thr-val');
const wdNotifyEl = $<HTMLInputElement>('wd-notify');
const wdRespectGwEl = $<HTMLInputElement>('wd-respect-gw');
const wdSaveBtn = $<HTMLButtonElement>('wd-save-btn');

const DEFAULT_PREFS: UiPrefs = {
  lang: 'auto',
  theme: 'auto',
  palette: 'auto',
  light_preset: 'auto',
  accent_tone: 'auto',
  corner_style: 'auto',
  compact_threshold: 150000,
  watchdog_view: 'auto',
};

let prefs: UiPrefs = { ...DEFAULT_PREFS };
let prismTheme: PrismTheme = {};
let hostTheme: 'dark' | 'light' = 'dark';
let lang: Lang = detectLang('auto');
let t = createTranslator(lang);

let sessions: SessionSummary[] = [];
let selectedId = '';
let detail: SessionDetail | null = null;
let filterMode: 'all' | 'running' = 'all';
let searchText = '';
let autoFollow = true;
let showGit = false;
let pollTimer: number | null = null;
let compactBusy = false;
let compactFeedbackTimer: number | null = null;
let noticeTimer: number | null = null;
let inFlightPoll = false;
let watchdogState: WatchdogState | null = null;
let watchdogBusy = false;
let watchdogExpanded: boolean | null = null;
let wdFormDirty = false;
let detailReqSeq = 0;
let pollTickCount = 0;
let lastSidebarSig = '';
let lastFeedSig = '';
const openDetails = new Set<string>();
const copyStore = new Map<string, string>();

function quickHash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

const app = new App({ name: 'antigravity-monitor', version: '1.2.0' });

function fmtTokens(n: number): string {
  if (!n) return '0';
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(2) + 'M';
  if (n >= 1000) return (n / 1000).toFixed(1) + 'k';
  return String(n);
}

function fmtStopwatch(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  const h = Math.floor(m / 60);
  if (h > 0) return `${h}:${String(m % 60).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

function fmtRelative(iso?: string | null): string {
  if (!iso) return '';
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return '';
  const diff = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diff < 10) return t('timeJustNow');
  if (diff < 60) return t('timeSecAgo', { n: diff });
  if (diff < 3600) return t('timeMinAgo', { n: Math.floor(diff / 60) });
  if (diff < 86400) return t('timeHourAgo', { n: Math.floor(diff / 3600) });
  return t('timeDayAgo', { n: Math.floor(diff / 86400) });
}

function fmtClock(iso?: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const locale = lang === 'zh-TW' ? 'zh-TW' : lang === 'zh' ? 'zh-CN' : 'en-US';
  return d.toLocaleTimeString(locale, {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function dotClass(s: SessionSummary): string {
  if (s.state === 'running') {
    if (s.phase === 'running_tools') return 'running_tools';
    if (s.phase === 'background') return 'background';
    return 'thinking';
  }
  if (s.state === 'failed') return 'failed';
  if (s.state === 'canceled') return 'canceled';
  return s.state === 'completed' ? 'completed' : 'idle';
}

function localizedPhaseLabel(s: SessionSummary): string {
  if (s.state === 'running') {
    if (s.phase === 'background') return t('phaseBackground');
    if (s.phase === 'running_tools') {
      const names = (s.active_tools || []).slice(0, 2).map((x) => x.summary).filter(Boolean).join(' · ');
      return names ? t('phaseRunningPrefix') + names : t('statusRunningTools');
    }
    return t('phaseThinkingTurn', { n: s.turn_number || (s.turns_count || 0) + 1 });
  }
  if (s.state === 'failed') return t('statusFailed');
  if (s.state === 'canceled') return t('statusCanceled');
  return t('statusCompleted');
}

function applyEffectiveThemeAndTokens() {
  const effectiveTheme = prefs.theme === 'auto' ? hostTheme : prefs.theme;
  const root = document.documentElement;
  root.dataset.theme = effectiveTheme;
  root.lang = lang === 'zh-TW' ? 'zh-TW' : lang === 'zh' ? 'zh-CN' : 'en';

  const palette = prefs.palette !== 'auto' ? prefs.palette : prismTheme.palette || 'obsidian';
  const lightPreset = prefs.light_preset !== 'auto' ? prefs.light_preset : prismTheme.light_preset || 'crystal';
  const accent = prefs.accent_tone !== 'auto' ? prefs.accent_tone : prismTheme.accent_tone || 'cobalt';
  const corner = prefs.corner_style !== 'auto' ? prefs.corner_style : prismTheme.corner_style || 'balanced';

  root.dataset.agCsPalette = palette;
  root.dataset.agCsLightPreset = lightPreset;
  root.dataset.agCsAccentTone = accent;
  root.dataset.agCsCornerStyle = corner;
  if (prismTheme.ambient_intensity) root.dataset.agCsAmbient = prismTheme.ambient_intensity;
  if (prismTheme.motion_level) root.dataset.agCsMotion = prismTheme.motion_level;
  root.dataset.agCsLigatures = prismTheme.code_ligatures ? 'true' : 'false';

  const fonts: Record<string, string> = {
    jetbrains: "'JetBrains Mono', ui-monospace, monospace",
    cascadia: "'Cascadia Code', Consolas, ui-monospace, monospace",
    sfmono: "'SF Mono', ui-monospace, monospace",
  };
  if (prismTheme.code_font === 'custom' && prismTheme.code_font_custom) {
    root.style.setProperty('--prism-mono-custom', prismTheme.code_font_custom);
  } else if (prismTheme.code_font && fonts[prismTheme.code_font]) {
    root.style.setProperty('--prism-mono-custom', fonts[prismTheme.code_font]);
  }
}

function applyStaticLabels() {
  brandSubEl.textContent = t('brandSub');
  sideSearchEl.placeholder = t('searchPlaceholder');
  pickerSearchEl.placeholder = t('searchCompactPlaceholder');
  filterAllLabelEl.textContent = t('filterAll');
  filterRunLabelEl.textContent = t('filterRunning');
  if (!compactBusy && compactBtnEl.dataset.copied !== 'true') {
    compactLabelEl.textContent = t('compactBtn');
  }
  compactBtnEl.title = t('compactTitleCopy');
  gitLabelEl.textContent = t('diffBtn');
  gitBtnEl.title = t('diffTitle');
  followLongEl.textContent = t('followLong');
  followLabelEl.textContent = t('followLabel');
  followBtnEl.title = t('followTitle');
  langBtnEl.textContent = lang === 'zh' ? '繁' : lang === 'zh-TW' ? 'EN' : '简';
  themeBtnEl.title = t('themeTitle');
  settingsBtnEl.title = t('settingsTitle');
  refreshBtnEl.title = t('refreshTitle');

  wdTitleEl.textContent = t('wdTitle');
  wdExpandBtn.title = t('wdExpandTitle');
  wdAutoBreakLabelEl.textContent = t('wdAutoBreak');
  wdAutoBreakBtn.title = t('wdAutoBreakTitle');
  wdAutoContLabelEl.textContent = t('wdAutoCont');
  wdAutoContBtn.title = t('wdAutoContTitle');
  if (!watchdogBusy) wdBreakLabelEl.textContent = t('wdBreakBtn');
  wdBreakBtn.title = t('wdBreakTitle');

  // Settings labels
  $('settings-title').textContent = t('settingsHeader');
  settingsCloseBtn.title = t('settingsClose');
  $('sec-appearance').textContent = t('secAppearance');
  $('lbl-lang').textContent = t('lblLang');
  $('lbl-theme').textContent = t('lblTheme');
  $('lbl-palette').textContent = t('lblPalette');
  $('lbl-light-preset').textContent = t('lblLightPreset');
  $('lbl-accent').textContent = t('lblAccent');
  $('lbl-corner').textContent = t('lblCorner');
  $('sec-context').textContent = t('secContext');
  $('lbl-compact-thr').textContent = t('lblCompactThr');
  $('sec-watchdog').textContent = t('secWatchdog');
  $('lbl-proxy-mode').textContent = t('lblProxyMode');
  $('lbl-ctrl-url').textContent = t('lblCtrlUrl');
  wdCtrlUrlEl.placeholder = t('phCtrlUrl');
  $('lbl-ctrl-secret').textContent = t('lblCtrlSecret');
  wdCtrlSecretEl.placeholder = watchdogState?.config?.has_secret ? t('phCtrlSecretKeep') : t('phCtrlSecretNew');
  $('lbl-proxy-group').textContent = t('lblProxyGroup');
  wdProxyGroupEl.placeholder = t('phProxyGroup');
  $('lbl-stall-thr').textContent = t('lblStallThr');
  $('lbl-notify').textContent = t('lblNotify');
  $('lbl-respect-gw').textContent = t('lblRespectExtGw');
  wdSaveBtn.textContent = t('btnSaveWd');

  settingsDrawerEl.querySelectorAll<HTMLElement>('[data-i18n]').forEach((el) => {
    const key = el.dataset.i18n;
    if (key) el.textContent = t(key);
  });
}

function syncAppearanceForm() {
  prefLangEl.value = prefs.lang;
  prefThemeEl.value = prefs.theme;
  prefPaletteEl.value = prefs.palette;
  prefLightPresetEl.value = prefs.light_preset;
  prefAccentEl.value = prefs.accent_tone;
  prefCornerEl.value = prefs.corner_style;
  prefCompactThrEl.value = String(prefs.compact_threshold);
  prefCompactThrValEl.textContent = fmtTokens(prefs.compact_threshold);
}

function syncWatchdogForm(force = false) {
  if (wdFormDirty && !force) return;
  const cfg = watchdogState?.config;
  if (cfg) {
    wdProxyModeEl.value = cfg.proxy_mode || 'auto';
    wdCtrlUrlEl.value = cfg.controller_url || '';
    wdCtrlSecretEl.value = '';
    wdCtrlSecretEl.placeholder = cfg.has_secret ? t('phCtrlSecretKeep') : t('phCtrlSecretNew');
    wdProxyGroupEl.value = cfg.proxy_group || '';
    const thr = cfg.stall_threshold_sec || 135;
    wdStallThrEl.value = String(thr);
    wdStallThrValEl.textContent = `${thr}s`;
    wdNotifyEl.checked = cfg.notify_desktop !== false;
    wdRespectGwEl.checked = cfg.respect_external_gateway !== false;
    wdCustomFieldsEl.hidden = (cfg.proxy_mode || 'auto') === 'disabled';
  }
}

function syncSettingsForm(forceWatchdog = false) {
  syncAppearanceForm();
  syncWatchdogForm(forceWatchdog);
}

async function persistPrefs(patch: Partial<UiPrefs>, notify = false) {
  prefs = { ...prefs, ...patch };
  lang = detectLang(prefs.lang);
  t = createTranslator(lang);
  applyEffectiveThemeAndTokens();
  applyStaticLabels();
  syncAppearanceForm();
  lastSidebarSig = '';
  lastFeedSig = '';
  renderWatchdog(watchdogState);
  renderAll(false);

  if (window.__AG_MONITOR_MOCK__) {
    if (notify) setNotice(t('noticePrefsSaved'), 'ok', 2200);
    return;
  }
  try {
    const res = await app.callServerTool({ name: 'app_save_preferences', arguments: patch });
    const sc = (res as { structuredContent?: { prefs?: UiPrefs; prism?: PrismTheme } }).structuredContent;
    if (sc?.prefs) prefs = { ...DEFAULT_PREFS, ...sc.prefs };
    if (sc?.prism) prismTheme = sc.prism;
    if (notify) setNotice(t('noticePrefsSaved'), 'ok', 2200);
  } catch {
    // Non-fatal
  }
}

function setNotice(text: string, tone: 'warn' | 'ok' = 'warn', autoHideMs = 0) {
  if (noticeTimer !== null) {
    window.clearTimeout(noticeTimer);
    noticeTimer = null;
  }
  if (!text) {
    noticeEl.hidden = true;
    noticeEl.textContent = '';
    delete noticeEl.dataset.tone;
  } else {
    noticeEl.hidden = false;
    noticeEl.dataset.tone = tone;
    noticeEl.textContent = text;
    if (autoHideMs > 0) {
      noticeTimer = window.setTimeout(() => setNotice(''), autoHideMs);
    }
  }
}

function pasteShortcutLabel(): string {
  const plat = (typeof navigator !== 'undefined' && (navigator.platform || navigator.userAgent || '')) || '';
  return /mac|iphone|ipad/i.test(plat) ? '⌘V' : 'Ctrl+V';
}

async function copyText(text: string): Promise<boolean> {
  // Prefer native local OS clipboard via MCP server inside sandboxed iframes
  if (!window.__AG_MONITOR_MOCK__) {
    try {
      const res = await app.callServerTool({
        name: 'app_copy_clipboard',
        arguments: { text },
      });
      const sc = (res as { structuredContent?: { ok?: boolean } }).structuredContent;
      if (sc?.ok === true) return true;
    } catch {
      // Fall through to browser clipboard APIs
    }
  }
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fallback below
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

function clearCompactFeedback() {
  if (compactFeedbackTimer !== null) {
    window.clearTimeout(compactFeedbackTimer);
    compactFeedbackTimer = null;
  }
  delete compactBtnEl.dataset.copied;
  if (!compactBusy) compactLabelEl.textContent = t('compactBtn');
}

async function triggerCompact() {
  if (compactBusy) return;
  compactBusy = true;
  compactBtnEl.disabled = true;
  compactBtnEl.dataset.busy = 'true';

  try {
    const copied = await copyText('/compact');
    if (copied) {
      if (compactFeedbackTimer !== null) window.clearTimeout(compactFeedbackTimer);
      compactBtnEl.dataset.copied = 'true';
      compactLabelEl.textContent = t('compactCopiedBtn');
      compactFeedbackTimer = window.setTimeout(clearCompactFeedback, 2200);
      setNotice(t('noticeCompactCopied', { shortcut: pasteShortcutLabel() }), 'ok', 5500);
    } else {
      setNotice(t('noticeCompactUnavailable'), 'warn', 6000);
    }
  } finally {
    compactBusy = false;
    compactBtnEl.disabled = false;
    delete compactBtnEl.dataset.busy;
    if (compactBtnEl.dataset.copied !== 'true') {
      compactLabelEl.textContent = t('compactBtn');
    }
  }
}

function setWatchdogExpanded(open: boolean) {
  watchdogExpanded = open;
  wdBarEl.classList.toggle('is-collapsed', !open);
  wdDrawerEl.hidden = !open;
  wdExpandBtn.setAttribute('aria-expanded', String(open));
}

function renderWatchdog(w: WatchdogState | null) {
  if (!w) {
    wdBarEl.dataset.level = 'standby';
    wdNodeEl.textContent = t('wdStandbyPill');
    wdSummaryEl.textContent = t('wdDetecting');
    wdBreakBtn.hidden = true;
    return;
  }

  const level = w.status_level || (w.proxy_ok ? 'ok' : 'standby');
  wdBarEl.dataset.level = level;

  const extGw = w.external_gateway;
  const eofDiag = w.eof_diagnosis;
  const hasShortIdleAlert = Boolean(eofDiag?.suspected_short_idle);

  // Auto-expand on warn/danger/short-idle diagnostic; stay sleek 1-line strip otherwise unless user toggled
  const shouldOpen = watchdogExpanded !== null
    ? watchdogExpanded
    : (level === 'warn' || level === 'danger' || hasShortIdleAlert || prefs.watchdog_view === 'expanded');
  wdBarEl.classList.toggle('is-collapsed', !shouldOpen);
  wdDrawerEl.hidden = !shouldOpen;
  wdExpandBtn.setAttribute('aria-expanded', String(shouldOpen));

  const nodeLabel = w.proxy_ok
    ? (w.current_node?.trim() || t('wdNodeConnected'))
    : (level === 'offline' ? t('wdNodeUnknown') : t('wdStandbyPill'));
  wdNodeEl.textContent = nodeLabel;
  wdNodeEl.title = w.proxy_group
    ? `${w.proxy_group} (${w.proxy_type || 'Auto'}) → ${nodeLabel}`
    : (w.proxy_source ? `${w.proxy_source}: ${nodeLabel}` : nodeLabel);

  // Only show manual Reset button when a proxy controller is actually connected
  wdBreakBtn.hidden = !w.proxy_ok;
  wdBreakBtn.title = extGw?.detected ? t('wdBreakSharedTitle') : t('wdBreakTitle');

  const cfg = w.config;
  const autoBreakOn = cfg ? Boolean(cfg.enabled && cfg.auto_break_zombie && !extGw?.auto_break_muted) : true;
  const autoContOn = cfg ? Boolean(cfg.enabled && cfg.auto_continue_on_error) : true;
  wdAutoBreakBtn.classList.toggle('is-on', autoBreakOn);
  wdAutoBreakBtn.setAttribute('aria-pressed', String(autoBreakOn));
  wdAutoBreakBtn.hidden = !w.proxy_ok && cfg?.proxy_mode === 'disabled';
  wdAutoContBtn.classList.toggle('is-on', autoContOn);
  wdAutoContBtn.setAttribute('aria-pressed', String(autoContOn));

  const parts: string[] = [];
  if (level === 'paused') {
    parts.push(t('wdPaused'));
  } else if (level === 'standby') {
    parts.push(t('wdStandby'));
    const stopConts = w.stats?.stop_continues || 0;
    if (stopConts > 0) parts.push(`${t('wdRecovered')} ${stopConts}`);
  } else if (!w.proxy_ok) {
    parts.push(t('wdOffline'));
  } else {
    parts.push(w.daemon_alive ? t('wdDaemonAlive') : t('wdOnDemand'));
    parts.push(`${t('wdConns')} ${w.google_conns_count}`);
    const maxThink = (w.thinking_sessions || []).reduce((m, s) => Math.max(m, s.thinking_sec || 0), 0);
    const thr = cfg?.stall_threshold_sec || 135;
    if (w.stalled_count && w.stalled_count > 0 && !extGw?.auto_break_muted) {
      parts.push(`${t('wdStalled')} ${Math.round(maxThink)}s/${thr}s · ${t('wdDownlinkIdle')} ${Math.round(w.downlink_idle_sec)}s`);
    } else if (maxThink >= 20) {
      parts.push(`${t('wdThinking')} ${Math.round(maxThink)}s · ${t('wdDownlinkIdle')} ${Math.round(w.downlink_idle_sec)}s`);
    } else {
      parts.push(`${t('wdErrors15m')} ${w.recent_log_errors_15m || 0}`);
    }
    const autoBreaks = w.stats?.auto_breaks || 0;
    const stopConts = w.stats?.stop_continues || 0;
    if (autoBreaks > 0 || stopConts > 0) {
      parts.push(`${t('wdRecovered')} ${autoBreaks}/${stopConts}`);
    }
  }
  if (extGw?.detected) {
    parts.push(extGw.auto_break_muted ? t('wdExtGwShort') : t('wdExtGwClue'));
  }
  if (hasShortIdleAlert) {
    parts.push(t('wdShortIdleTag'));
  }
  wdSummaryEl.textContent = parts.join(' · ');

  const hints: { tone: 'info' | 'warn'; text: string }[] = [];
  if (extGw?.detected) {
    const hintStr = extGw.proxy_hint || 'AGY_LLM_GATEWAY_PROXY_URL';
    hints.push({
      tone: 'info',
      text: extGw.auto_break_muted
        ? t('wdExtGwMutedHint', { hint: hintStr })
        : t('wdExtGwActiveHint', { hint: hintStr }),
    });
  }
  if (hasShortIdleAlert && eofDiag) {
    const secStr = typeof eofDiag.last_phase_sec === 'number' ? `${Math.round(eofDiag.last_phase_sec)}` : '?';
    hints.push({
      tone: 'warn',
      text: t('wdShortIdleHint', { n: eofDiag.short_idle_eof_count_30m, sec: secStr }),
    });
  }
  wdHintsEl.hidden = hints.length === 0;
  wdHintsEl.innerHTML = hints
    .map((h) => `<div class="wd-hint" data-tone="${h.tone}">${escapeHtml(h.text)}</div>`)
    .join('');

  const events = (w.recent_events || []).slice(-6).reverse();
  wdEventsEl.innerHTML = events.length
    ? events.map((ev) => `<div class="wd-event-row"><span class="wd-event-ts">${escapeHtml(fmtClock(ev.ts))}</span><span class="wd-event-msg">${escapeHtml(ev.message)}</span></div>`).join('')
    : `<div class="wd-event-row"><span class="wd-event-msg">${escapeHtml(t('wdNoEvents'))}</span></div>`;
}

async function fetchWatchdog() {
  if (window.__AG_MONITOR_MOCK__) {
    if (window.__AG_MONITOR_MOCK__.watchdog) {
      watchdogState = window.__AG_MONITOR_MOCK__.watchdog;
      renderWatchdog(watchdogState);
    }
    return;
  }
  try {
    const res = await app.callServerTool({ name: 'app_get_watchdog', arguments: {} });
    const sc = (res as { structuredContent?: { watchdog?: WatchdogState } }).structuredContent;
    if (sc?.watchdog) {
      watchdogState = sc.watchdog;
      renderWatchdog(watchdogState);
    }
  } catch {
    // Keep last known state
  }
}

async function runWatchdogAction(
  action: 'toggle_auto_break' | 'toggle_auto_continue' | 'manual_break' | 'save_config',
  extraArgs: Record<string, unknown> = {},
) {
  if (watchdogBusy) return;
  watchdogBusy = true;
  wdAutoBreakBtn.disabled = true;
  wdAutoContBtn.disabled = true;
  wdBreakBtn.disabled = true;
  wdSaveBtn.disabled = true;
  if (action === 'manual_break') wdBreakLabelEl.textContent = t('wdBreakBusy');

  try {
    if (window.__AG_MONITOR_MOCK__) {
      if (watchdogState?.config) {
        if (action === 'toggle_auto_break') watchdogState.config.auto_break_zombie = !watchdogState.config.auto_break_zombie;
        if (action === 'toggle_auto_continue') watchdogState.config.auto_continue_on_error = !watchdogState.config.auto_continue_on_error;
        if (action === 'save_config') {
          Object.assign(watchdogState.config, extraArgs);
          if (extraArgs.proxy_mode === 'disabled') {
            watchdogState.proxy_ok = false;
            watchdogState.status_level = 'standby';
          } else {
            watchdogState.proxy_ok = true;
            watchdogState.status_level = 'ok';
          }
        }
      }
      renderWatchdog(watchdogState);
      syncSettingsForm();
      setNotice(t('noticeWdSaved'), 'ok', 3000);
      return;
    }
    const res = await app.callServerTool({ name: 'app_watchdog_action', arguments: { action, ...extraArgs } });
    const sc = (res as { structuredContent?: { watchdog?: WatchdogState; result?: { ok?: boolean; message?: string } } }).structuredContent;
    if (sc?.watchdog) {
      watchdogState = sc.watchdog;
      renderWatchdog(watchdogState);
      if (action === 'save_config' && sc.result?.ok !== false) {
        wdFormDirty = false;
        syncWatchdogForm(true);
      }
    }
    const isErr = Boolean((res as { isError?: boolean })?.isError) || sc?.result?.ok === false;
    const msg = sc?.result?.message || (isErr ? t('noticeWdFailed', { msg: 'rejected' }) : t('noticeWdSaved'));
    setNotice(msg, isErr ? 'warn' : 'ok', 4500);
  } catch (err) {
    setNotice(t('noticeWdFailed', { msg: err instanceof Error ? err.message : String(err) }), 'warn', 5000);
  } finally {
    watchdogBusy = false;
    wdAutoBreakBtn.disabled = false;
    wdAutoContBtn.disabled = false;
    wdBreakBtn.disabled = false;
    wdSaveBtn.disabled = false;
    wdBreakLabelEl.textContent = t('wdBreakBtn');
  }
}

function filteredSessions(): SessionSummary[] {
  const q = searchText.trim().toLowerCase();
  return sessions.filter((s) => {
    if (filterMode === 'running' && s.state !== 'running') return false;
    if (!q) return true;
    return [s.display_title, s.current_focus, s.project_name, s.cwd, s.model, s.session_id]
      .filter(Boolean)
      .some((v) => String(v).toLowerCase().includes(q));
  });
}

function renderSessionItem(s: SessionSummary): string {
  const active = s.session_id === selectedId ? ' is-selected' : '';
  const thr = s.usage?.compact_threshold || prefs.compact_threshold || 150000;
  const isWarn = Boolean(s.usage && s.usage.context_tokens >= thr);
  const warn = isWarn ? `<span class="mini-tag warn">${escapeHtml(t('compactHintTag'))}</span>` : '';
  const focus = s.current_focus || s.last_event_summary || localizedPhaseLabel(s);
  return `<button class="session-item${active}" type="button" data-sid="${escapeHtml(s.session_id)}">
    <div class="session-item-top">
      <span class="state-dot ${dotClass(s)}"></span>
      <span class="session-title">${escapeHtml(s.display_title)}</span>
      <span class="session-time">${escapeHtml(fmtRelative(s.updated_at))}</span>
    </div>
    <div class="session-focus">${escapeHtml(focus)}</div>
    <div class="session-sub">
      <span class="mini-tag proj-tag">${escapeHtml(s.project_name || t('defaultProject'))}</span>
      ${s.steps_total ? `<span class="mini-tag">${s.steps_done || 0}/${s.steps_total} ${escapeHtml(t('stepsUnit'))}</span>` : ''}
      ${warn}
    </div>
  </button>`;
}

function renderSidebar(force = false) {
  const runningCount = sessions.filter((s) => s.state === 'running').length;
  countAllEl.textContent = String(sessions.length);
  countRunEl.textContent = String(runningCount);
  document.body.classList.toggle('is-live-any', runningCount > 0);

  const list = filteredSessions();
  const sig = JSON.stringify([
    lang,
    selectedId,
    filterMode,
    searchText,
    prefs.compact_threshold,
    list.map((s) => [s.session_id, s.state, s.phase, s.updated_at, s.current_focus, s.steps_done, s.steps_total, s.usage?.context_tokens]),
  ]);
  if (!force && sig === lastSidebarSig) return;
  lastSidebarSig = sig;

  sideListEl.innerHTML = list.length
    ? list.map(renderSessionItem).join('')
    : `<div class="empty-desc" style="padding:16px;text-align:center;">${escapeHtml(t('noMatchingSessions'))}</div>`;

  pickerOptionsEl.innerHTML = sideListEl.innerHTML;
  const cur = sessions.find((s) => s.session_id === selectedId);
  pickerTriggerEl.innerHTML = cur
    ? `<span style="display:flex;align-items:center;gap:7px;min-width:0;flex:1;overflow:hidden;"><span class="state-dot ${dotClass(cur)}"></span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(cur.display_title)}</span></span><span style="font-size:11px;color:var(--ink-3);flex:0 0 auto;max-width:108px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(localizedPhaseLabel(cur))} ▾</span>`
    : `<span>${escapeHtml(t('pickSession'))} ▾</span>`;
}

function renderHeader(s: SessionSummary | null) {
  if (!s) {
    threadMetaEl.innerHTML = `<div class="thread-title">${escapeHtml(t('headerIdleTitle'))}</div><div class="thread-sub">${escapeHtml(t('headerIdleSub'))}</div>`;
    ctxChipEl.dataset.level = 'muted';
    (ctxChipEl.querySelector('.ctx-fill') as HTMLElement).style.width = '0%';
    (ctxChipEl.querySelector('.ctx-val') as HTMLElement).textContent = '—';
    compactBtnEl.dataset.urgent = 'false';
    return;
  }

  threadMetaEl.innerHTML = `<div class="thread-title">${escapeHtml(s.display_title)}</div>
    <div class="thread-sub">
      <span class="meta-pill">${escapeHtml(s.model || 'Antigravity')}</span>
      <span>${escapeHtml(s.cwd || s.project_name || '')}</span>
    </div>`;

  const u = s.usage;
  const thr = prefs.compact_threshold || u?.compact_threshold || 150000;
  const ctxVal = ctxChipEl.querySelector('.ctx-val') as HTMLElement;
  const ctxFill = ctxChipEl.querySelector('.ctx-fill') as HTMLElement;
  if (u && u.context_tokens > 0) {
    const pct = Math.min(100, Math.round((u.context_tokens / thr) * 100));
    const isWarn = u.context_tokens >= thr;
    ctxFill.style.width = pct + '%';
    ctxVal.textContent = fmtTokens(u.context_tokens);
    ctxChipEl.dataset.level = isWarn ? 'warn' : u.context_tokens >= thr * 0.75 ? 'mid' : 'ok';
    ctxChipEl.title = t('ctxTooltip', {
      ctx: u.context_tokens.toLocaleString(),
      hit: u.cache_hit_rate,
      out: fmtTokens(u.output_tokens),
    }) + (isWarn ? t('ctxTooltipWarn') : '');
    compactBtnEl.dataset.urgent = isWarn ? 'true' : 'false';
  } else {
    ctxFill.style.width = '0%';
    ctxVal.textContent = '—';
    ctxChipEl.dataset.level = 'muted';
    compactBtnEl.dataset.urgent = 'false';
  }
  compactBtnEl.title = t('compactTitleCopy');
}

function registerCopy(id: string, text: string): string {
  copyStore.set(id, text);
  return `<button class="copy-btn" type="button" data-copy-id="${escapeHtml(id)}">${escapeHtml(t('copyBtn'))}</button>`;
}

function renderHero(s: SessionSummary): string {
  const active = s.state === 'running';
  const badgeCls = dotClass(s);
  const startIso = active ? (s.phase_started_at || s.started_at || '') : '';
  const initialSec = active && startIso ? Math.max(0, (Date.now() - Date.parse(startIso)) / 1000) : (s.elapsed_sec || 0);
  const u = s.usage;
  const thr = prefs.compact_threshold || u?.compact_threshold || 150000;
  const isCompactWarn = Boolean(u && u.context_tokens >= thr);

  const inflightHtml = (s.active_tools || []).length
    ? `<div class="inflight-list">${(s.active_tools || []).map((tool) =>
        `<span class="inflight-chip"><span class="spinner"></span><strong>${escapeHtml(tool.name)}</strong><span class="inflight-arg">${escapeHtml(tool.summary)}</span></span>`
      ).join('')}</div>`
    : '';

  const metrics: string[] = [
    `${t('metricTurns')} ${s.turns_count || 0}`,
    `${t('metricTools')} ${s.tools_count || 0}`,
  ];
  if (u && u.context_tokens > 0) {
    metrics.push(`${t('metricCtx')} ${fmtTokens(u.context_tokens)} · ${t('metricCache')} ${u.cache_hit_rate}%`);
  }

  return `<section class="hero-stage${active ? ' is-active' : ''}">
    <div class="hero-top">
      <div class="hero-phase">
        <span class="phase-badge ${badgeCls}">${escapeHtml(localizedPhaseLabel(s))}</span>
        ${s.stale ? `<span class="mini-tag warn">${escapeHtml(t('heroStale'))}</span>` : ''}
      </div>
      <span class="stopwatch" id="hero-stopwatch" data-running="${active ? '1' : '0'}" data-start="${escapeHtml(startIso)}">${fmtStopwatch(initialSec)}</span>
    </div>
    <div class="hero-focus">${escapeHtml(s.current_focus || s.last_event_summary || t('heroPreparing'))}</div>
    ${s.error ? `<div class="hero-error">${escapeHtml(s.error)}</div>` : ''}
    ${inflightHtml}
    <div class="hero-metrics">
      ${metrics.map((m) => `<span class="metric-chip">${escapeHtml(m)}</span>`).join('')}
      ${isCompactWarn ? `<button class="metric-chip warn-btn" type="button" data-action="compact">${escapeHtml(t('heroCompactWarn', { thr: fmtTokens(thr) }))}</button>` : ''}
    </div>
  </section>`;
}

function renderSteps(steps: StepItem[]): string {
  if (!steps.length) return '';
  const done = steps.filter((s) => s.status === 'done').length;
  const pct = Math.round((done / steps.length) * 100);
  const icons: Record<string, string> = { done: '✓', in_progress: '◉', failed: '✕', skipped: '–', pending: '○' };
  return `<section class="steps-card">
    <div class="card-head">
      <span class="card-title">${escapeHtml(t('stepsCardTitle'))}</span>
      <span class="card-stat">${done} / ${steps.length} (${pct}%)</span>
    </div>
    <div class="progress-rail"><div class="progress-fill" style="width:${pct}%"></div></div>
    <ul class="steps-list">
      ${steps.map((st) => `<li class="step-row ${escapeHtml(st.status)}"><span class="step-icon">${icons[st.status] || '○'}</span><span>${escapeHtml(st.title)}</span></li>`).join('')}
    </ul>
  </section>`;
}

function renderSubagents(subs: SessionSummary[]): string {
  if (!subs.length) return '';
  return `<section class="subagents-card">
    <div class="card-head"><span class="card-title">${escapeHtml(t('subagentsCardTitle'))}</span><span class="card-stat">${escapeHtml(t('subagentsCount', { n: subs.length }))}</span></div>
    <div class="subagent-chips">
      ${subs.map((sub) => `<button class="subagent-btn" type="button" data-jump-sid="${escapeHtml(sub.session_id)}">
        <span class="state-dot ${dotClass(sub)}"></span>
        <span>${escapeHtml(sub.role || sub.display_title)}</span>
        <span class="subagent-type">${escapeHtml(localizedPhaseLabel(sub))}</span>
      </button>`).join('')}
    </div>
  </section>`;
}

function renderGit(git?: GitAudit | null): string {
  if (!showGit) return '';
  if (!git) {
    return `<section class="git-card"><div class="card-head"><span class="card-title">${escapeHtml(t('gitCardTitle'))}</span><span class="card-stat">${escapeHtml(t('gitNoRepo'))}</span></div></section>`;
  }
  const files = git.changed_files || [];
  const key = `git-patch:${selectedId}`;
  const repoName = git.repo_root.split(/[\\/]/).pop() || git.repo_root;
  return `<section class="git-card">
    <div class="card-head">
      <span class="card-title">${escapeHtml(t('gitCardTitle'))}</span>
      <span class="card-stat" title="${escapeHtml(git.repo_root)}">${escapeHtml(t('gitFilesCount', { n: files.length }))} · ${escapeHtml(repoName)}</span>
    </div>
    ${files.length ? `<div class="git-files">${files.slice(0, 24).map((f) => {
      const codeCls = f.status.includes('?') ? 'Q' : f.status[0] || 'M';
      return `<span class="git-file-chip"><span class="git-code ${codeCls}">${escapeHtml(f.status)}</span>${escapeHtml(f.path)}</span>`;
    }).join('')}</div>` : `<div class="empty-desc">${escapeHtml(t('gitClean'))}</div>`}
    ${git.patch_preview ? `<details class="tool-item" data-key="${escapeHtml(key)}"${openDetails.has(key) ? ' open' : ''}>
      <summary><span class="tool-name">git diff</span><span class="tool-summary">${escapeHtml(t('gitPatchHint'))}</span></summary>
      <div class="tool-detail">
        <div class="tool-detail-head"><span class="tool-detail-label">Unified Diff</span>${registerCopy('git:' + selectedId, git.patch_preview)}</div>
        <pre class="tool-out diff-view"><code>${diffRows(git.patch_preview)}</code></pre>
      </div>
    </details>` : ''}
  </section>`;
}

function renderTimeline(items: TimelineItem[]): string {
  if (!items.length) {
    return `<div class="empty-state"><div class="empty-title">${escapeHtml(t('timelineEmptyTitle'))}</div><div class="empty-desc">${escapeHtml(t('timelineEmptyDesc'))}</div></div>`;
  }
  const blocks: string[] = [];
  let pendingUser: { text: string; ts?: string | null } | null = null;

  for (const item of items) {
    if (item.kind === 'user') {
      pendingUser = { text: item.text, ts: item.ts };
      continue;
    }
    const turnKey = `turn:${selectedId}:${item.turn_index}`;
    const userHtml = pendingUser
      ? `<div class="turn-user"><span class="turn-badge">${escapeHtml(t('turnBadge', { n: item.turn_index }))}</span><div class="turn-user-text">${escapeHtml(pendingUser.text)}</div><span class="turn-time">${escapeHtml(fmtClock(pendingUser.ts))}</span></div>`
      : `<div class="turn-user"><span class="turn-badge">${escapeHtml(t('turnBadge', { n: item.turn_index }))}</span><div class="turn-user-text" style="color:var(--ink-3);">${escapeHtml(t('turnContinuous'))}</div><span class="turn-time">${escapeHtml(fmtClock(item.ts))}</span></div>`;
    pendingUser = null;

    const thoughtKey = `${turnKey}:thought`;
    const thoughtHtml = item.thinking
      ? `<details class="thought-box" data-key="${escapeHtml(thoughtKey)}"${openDetails.has(thoughtKey) ? ' open' : ''}>
          <summary><span>${escapeHtml(t('thoughtTitle'))}</span><span class="tool-dur">${escapeHtml(t('charsUnit', { n: item.thinking.length }))}</span></summary>
          <div class="thought-content">${escapeHtml(item.thinking)}</div>
        </details>`
      : '';

    const toolsHtml = item.tools.length
      ? `<div class="tool-list">${item.tools.map((tool, idx) => {
          const tKey = `${turnKey}:tool:${idx}`;
          const stLabel = tool.status === 'running' ? t('toolRunning') : tool.status === 'error' ? t('toolError') : t('toolDone');
          const dur = typeof tool.duration_sec === 'number' ? `${tool.duration_sec}s` : '';
          const cmdHtml = tool.command
            ? `<div class="tool-detail-head"><span class="tool-detail-label">${escapeHtml(t('labelCommand'))}</span>${registerCopy(tKey + ':cmd', tool.command)}</div><pre class="tool-out"><code>${highlightShell(tool.command)}</code></pre>`
            : '';
          const outHtml = tool.output
            ? `<div class="tool-detail-head"><span class="tool-detail-label">${escapeHtml(t('labelOutput'))}</span>${registerCopy(tKey + ':out', tool.output)}</div>${renderToolOutput(tool.name, tool.output, tool.file_path || '')}`
            : '';
          const hasBody = Boolean(cmdHtml || outHtml);
          if (!hasBody) {
            return `<div class="tool-item ${escapeHtml(tool.status)}"><summary style="cursor:default;"><span class="tool-name">${escapeHtml(tool.name)}</span><span class="tool-summary">${escapeHtml(tool.summary)}</span>${dur ? `<span class="tool-dur">${dur}</span>` : ''}<span class="tool-status ${escapeHtml(tool.status)}">${escapeHtml(stLabel)}</span></summary></div>`;
          }
          return `<details class="tool-item ${escapeHtml(tool.status)}" data-key="${escapeHtml(tKey)}"${openDetails.has(tKey) ? ' open' : ''}>
            <summary><span class="tool-name">${escapeHtml(tool.name)}</span><span class="tool-summary">${escapeHtml(tool.summary)}</span>${dur ? `<span class="tool-dur">${dur}</span>` : ''}<span class="tool-status ${escapeHtml(tool.status)}">${escapeHtml(stLabel)}</span></summary>
            <div class="tool-detail">${cmdHtml}${outHtml}</div>
          </details>`;
        }).join('')}</div>`
      : '';

    const replyHtml = item.content
      ? `<div class="reply-wrap"><div class="reply-box">${escapeHtml(item.content)}</div>${registerCopy(turnKey + ':reply', item.content)}</div>`
      : '';

    blocks.push(`<article class="turn-card">${userHtml}<div class="turn-body">${thoughtHtml}${toolsHtml}${replyHtml}</div></article>`);
  }
  return `<section class="timeline">${blocks.join('')}</section>`;
}

function computeFeedSignature(s: SessionSummary | null): string {
  if (!s) return `empty:${lang}`;
  return JSON.stringify([
    lang,
    showGit,
    prefs.compact_threshold,
    s.session_id,
    s.state,
    s.phase,
    s.phase_started_at,
    s.updated_at,
    s.current_focus,
    s.error,
    s.turns_count,
    s.tools_count,
    s.steps,
    s.active_tools,
    s.usage?.context_tokens,
    detail?.timeline?.length || 0,
    detail?.timeline?.at(-1),
    detail?.subagents?.map((x) => [x.session_id, x.state, x.phase]),
    detail?.git_audit ? [
      detail.git_audit.changed_files.map((f) => `${f.status}:${f.path}`).join('|'),
      quickHash(detail.git_audit.patch_preview || ''),
    ] : null,
  ]);
}

function renderAll(scrollBottom = false, force = false) {
  renderSidebar(force);
  const s = detail?.session || sessions.find((x) => x.session_id === selectedId) || null;
  renderHeader(s);

  const feedSig = computeFeedSignature(s);
  if (!force && feedSig === lastFeedSig) return;
  lastFeedSig = feedSig;
  copyStore.clear();

  if (!s) {
    feedBodyEl.innerHTML = `<div class="empty-state"><div class="empty-title">${escapeHtml(t('readyEmptyTitle'))}</div><div class="empty-desc">${escapeHtml(t('readyEmptyDesc'))}</div></div>`;
    return;
  }

  const prevScrollTop = feedScrollEl.scrollTop;
  feedBodyEl.innerHTML = [
    renderHero(s),
    renderSteps(s.steps || []),
    renderSubagents(detail?.subagents || []),
    renderGit(detail?.git_audit),
    renderTimeline(detail?.timeline || []),
  ].join('');

  if (scrollBottom && autoFollow) {
    requestAnimationFrame(() => {
      feedScrollEl.scrollTop = feedScrollEl.scrollHeight;
    });
  } else {
    feedScrollEl.scrollTop = prevScrollTop;
  }
}

async function fetchDetail(sid: string, scrollBottom = false) {
  if (!sid) return;
  const reqSeq = ++detailReqSeq;
  const reqGit = showGit;
  if (window.__AG_MONITOR_MOCK__) {
    detail = window.__AG_MONITOR_MOCK__.details[sid] || null;
    renderAll(scrollBottom);
    return;
  }
  try {
    const res = await app.callServerTool({
      name: 'app_get_session_detail',
      arguments: { session_id: sid, include_git: reqGit },
    });
    if (reqSeq !== detailReqSeq || sid !== selectedId || reqGit !== showGit) return;
    const typedRes = res as { isError?: boolean; structuredContent?: SessionDetail };
    if (typedRes.isError) {
      detail = null;
      selectedId = sessions.find((s) => s.session_id !== sid)?.session_id || '';
      renderAll(false, true);
      return;
    }
    const sc = typedRes.structuredContent;
    if (sc && sc.session) {
      detail = sc;
      renderAll(scrollBottom);
    }
  } catch (err) {
    if (reqSeq !== detailReqSeq || sid !== selectedId) return;
    setNotice(t('noticeDetailFailed', { msg: err instanceof Error ? err.message : String(err) }));
  }
}

async function poll(forceScroll = false) {
  if (inFlightPoll) return;
  inFlightPoll = true;
  try {
    if (window.__AG_MONITOR_MOCK__) {
      sessions = window.__AG_MONITOR_MOCK__.sessions;
      if (!selectedId && sessions.length) selectedId = sessions[0].session_id;
      await fetchDetail(selectedId, forceScroll);
      return;
    }
    const res = await app.callServerTool({ name: 'app_get_sessions', arguments: { limit: 30 } });
    const sc = (res as { structuredContent?: { sessions?: SessionSummary[] } }).structuredContent;
    if (sc && Array.isArray(sc.sessions)) {
      const prevRunning = sessions.find((s) => s.state === 'running')?.session_id;
      sessions = sc.sessions;
      const nowRunning = sessions.find((s) => s.state === 'running')?.session_id;
      if (!selectedId && sessions.length) {
        selectedId = nowRunning || sessions[0].session_id;
      } else if (autoFollow && nowRunning && nowRunning !== prevRunning) {
        selectedId = nowRunning;
      }
      if (selectedId) {
        await fetchDetail(selectedId, forceScroll || (autoFollow && Boolean(nowRunning)));
      } else {
        renderAll(false);
      }
      pollTickCount += 1;
      if (forceScroll || pollTickCount % 2 === 1) {
        void fetchWatchdog();
      }
    }
  } catch (err) {
    setNotice(t('noticePollFailed', { msg: err instanceof Error ? err.message : String(err) }));
  } finally {
    inFlightPoll = false;
    scheduleNextPoll();
  }
}

function scheduleNextPoll() {
  if (pollTimer !== null) window.clearTimeout(pollTimer);
  if (window.__AG_MONITOR_MOCK__) return;
  const anyRunning = sessions.some((s) => s.state === 'running');
  pollTimer = window.setTimeout(() => void poll(false), anyRunning ? 1200 : 4000);
}

function openSettings(open: boolean) {
  settingsBackdropEl.hidden = !open;
  settingsDrawerEl.hidden = !open;
  settingsBtnEl.setAttribute('aria-expanded', String(open));
  if (open) {
    wdFormDirty = false;
    syncSettingsForm(true);
  }
}

// Smooth 1s stopwatch tick without re-rendering DOM
window.setInterval(() => {
  const sw = document.getElementById('hero-stopwatch');
  if (!sw || sw.dataset.running !== '1' || !sw.dataset.start) return;
  const base = Date.parse(sw.dataset.start);
  if (!Number.isNaN(base)) {
    sw.textContent = fmtStopwatch((Date.now() - base) / 1000);
  }
}, 1000);

// Event bindings
sideSearchEl.addEventListener('input', () => { searchText = sideSearchEl.value; pickerSearchEl.value = searchText; renderSidebar(true); });
pickerSearchEl.addEventListener('input', () => { searchText = pickerSearchEl.value; sideSearchEl.value = searchText; renderSidebar(true); });

filterAllBtn.addEventListener('click', () => {
  filterMode = 'all';
  filterAllBtn.classList.add('is-active');
  filterAllBtn.setAttribute('aria-selected', 'true');
  filterRunBtn.classList.remove('is-active');
  filterRunBtn.setAttribute('aria-selected', 'false');
  renderSidebar(true);
});
filterRunBtn.addEventListener('click', () => {
  filterMode = 'running';
  filterRunBtn.classList.add('is-active');
  filterRunBtn.setAttribute('aria-selected', 'true');
  filterAllBtn.classList.remove('is-active');
  filterAllBtn.setAttribute('aria-selected', 'false');
  renderSidebar(true);
});

function handlePickSession(target: EventTarget | null) {
  const btn = (target as HTMLElement | null)?.closest<HTMLButtonElement>('[data-sid], [data-jump-sid]');
  if (!btn) return;
  const sid = btn.dataset.sid || btn.dataset.jumpSid;
  if (!sid) return;
  selectedId = sid;
  pickerEl.open = false;
  lastFeedSig = '';
  renderSidebar(true);
  void fetchDetail(sid, true);
}
sideListEl.addEventListener('click', (e) => handlePickSession(e.target));
pickerOptionsEl.addEventListener('click', (e) => handlePickSession(e.target));

feedBodyEl.addEventListener('click', (e) => {
  const el = e.target as HTMLElement | null;
  const copyBtn = el?.closest<HTMLButtonElement>('[data-copy-id]');
  if (copyBtn) {
    const raw = copyStore.get(copyBtn.dataset.copyId || '');
    if (raw !== undefined) {
      void copyText(raw).then((ok) => {
        if (!ok) return;
        copyBtn.classList.add('is-copied');
        copyBtn.textContent = t('copiedBtn');
        window.setTimeout(() => {
          copyBtn.classList.remove('is-copied');
          copyBtn.textContent = t('copyBtn');
        }, 1600);
      });
    }
    return;
  }
  const act = el?.closest<HTMLElement>('[data-action="compact"]');
  if (act) {
    void triggerCompact();
    return;
  }
  handlePickSession(e.target);
});

compactBtnEl.addEventListener('click', () => void triggerCompact());
wdExpandBtn.addEventListener('click', () => setWatchdogExpanded(wdDrawerEl.hidden));
wdAutoBreakBtn.addEventListener('click', () => void runWatchdogAction('toggle_auto_break'));
wdAutoContBtn.addEventListener('click', () => void runWatchdogAction('toggle_auto_continue'));
wdBreakBtn.addEventListener('click', () => void runWatchdogAction('manual_break'));
wdOpenSettingsBtn.addEventListener('click', () => openSettings(true));

feedBodyEl.addEventListener('toggle', (e) => {
  const el = e.target as HTMLDetailsElement;
  const key = el?.dataset?.key;
  if (!key) return;
  if (el.open) openDetails.add(key);
  else openDetails.delete(key);
}, true);

followBtnEl.addEventListener('click', () => {
  autoFollow = !autoFollow;
  followBtnEl.classList.toggle('is-on', autoFollow);
  followBtnEl.setAttribute('aria-pressed', String(autoFollow));
});

gitBtnEl.addEventListener('click', () => {
  showGit = !showGit;
  gitBtnEl.setAttribute('aria-pressed', String(showGit));
  lastFeedSig = '';
  void fetchDetail(selectedId, false);
});

langBtnEl.addEventListener('click', () => {
  const next: Lang = lang === 'zh' ? 'zh-TW' : lang === 'zh-TW' ? 'en' : 'zh';
  void persistPrefs({ lang: next });
});

themeBtnEl.addEventListener('click', () => {
  const cur = document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
  void persistPrefs({ theme: cur === 'dark' ? 'light' : 'dark' });
});

settingsBtnEl.addEventListener('click', () => openSettings(settingsDrawerEl.hidden));
settingsCloseBtn.addEventListener('click', () => openSettings(false));
settingsBackdropEl.addEventListener('click', () => openSettings(false));
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !settingsDrawerEl.hidden) openSettings(false);
});

prefLangEl.addEventListener('change', () => void persistPrefs({ lang: prefLangEl.value as UiPrefs['lang'] }, true));
prefThemeEl.addEventListener('change', () => void persistPrefs({ theme: prefThemeEl.value as UiPrefs['theme'] }, true));
prefPaletteEl.addEventListener('change', () => void persistPrefs({ palette: prefPaletteEl.value as UiPrefs['palette'] }, true));
prefLightPresetEl.addEventListener('change', () => void persistPrefs({ light_preset: prefLightPresetEl.value as UiPrefs['light_preset'] }, true));
prefAccentEl.addEventListener('change', () => void persistPrefs({ accent_tone: prefAccentEl.value as UiPrefs['accent_tone'] }, true));
prefCornerEl.addEventListener('change', () => void persistPrefs({ corner_style: prefCornerEl.value as UiPrefs['corner_style'] }, true));
prefCompactThrEl.addEventListener('input', () => {
  prefCompactThrValEl.textContent = fmtTokens(Number(prefCompactThrEl.value));
});
prefCompactThrEl.addEventListener('change', () => {
  void persistPrefs({ compact_threshold: Number(prefCompactThrEl.value) }, true);
});

wdProxyModeEl.addEventListener('change', () => {
  wdFormDirty = true;
  wdCustomFieldsEl.hidden = wdProxyModeEl.value === 'disabled';
});
wdCtrlUrlEl.addEventListener('input', () => { wdFormDirty = true; });
wdCtrlSecretEl.addEventListener('input', () => { wdFormDirty = true; });
wdProxyGroupEl.addEventListener('input', () => { wdFormDirty = true; });
wdNotifyEl.addEventListener('change', () => { wdFormDirty = true; });
wdRespectGwEl.addEventListener('change', () => { wdFormDirty = true; });
wdStallThrEl.addEventListener('input', () => {
  wdFormDirty = true;
  wdStallThrValEl.textContent = `${wdStallThrEl.value}s`;
});
wdSaveBtn.addEventListener('click', () => {
  const payload: Record<string, unknown> = {
    proxy_mode: wdProxyModeEl.value,
    controller_url: wdCtrlUrlEl.value.trim(),
    proxy_group: wdProxyGroupEl.value.trim(),
    threshold_sec: Number(wdStallThrEl.value),
    notify_desktop: wdNotifyEl.checked,
    respect_external_gateway: wdRespectGwEl.checked,
  };
  const sec = wdCtrlSecretEl.value.trim();
  if (sec) payload.controller_secret = sec;
  void runWatchdogAction('save_config', payload);
});

refreshBtnEl.addEventListener('click', () => {
  lastSidebarSig = '';
  lastFeedSig = '';
  void poll(true);
});

// Register MCP App handlers BEFORE connect()
app.onhostcontextchanged = (ctx) => {
  if (ctx?.theme) {
    hostTheme = ctx.theme === 'light' ? 'light' : 'dark';
    applyEffectiveThemeAndTokens();
  }
};

app.ontoolresult = (result) => {
  const sc = (result as {
    structuredContent?: { sessions?: SessionSummary[]; prism?: PrismTheme; prefs?: Partial<UiPrefs>; watchdog?: WatchdogState };
  }).structuredContent;
  if (sc?.prism) prismTheme = sc.prism;
  if (sc?.prefs) {
    prefs = { ...DEFAULT_PREFS, ...sc.prefs };
    lang = detectLang(prefs.lang);
    t = createTranslator(lang);
  }
  applyEffectiveThemeAndTokens();
  applyStaticLabels();
  if (sc?.watchdog) {
    watchdogState = sc.watchdog;
    renderWatchdog(watchdogState);
  }
  if (sc?.sessions && Array.isArray(sc.sessions)) {
    sessions = sc.sessions;
    if (!selectedId && sessions.length) {
      selectedId = sessions.find((s) => s.state === 'running')?.session_id || sessions[0].session_id;
    }
    if (selectedId) void fetchDetail(selectedId, true);
    else renderAll(false, true);
  }
};

async function boot() {
  hostTheme = window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
  applyEffectiveThemeAndTokens();
  applyStaticLabels();

  if (window.__AG_MONITOR_MOCK__) {
    if (window.__AG_MONITOR_MOCK__.theme) hostTheme = window.__AG_MONITOR_MOCK__.theme;
    if (window.__AG_MONITOR_MOCK__.prism) prismTheme = window.__AG_MONITOR_MOCK__.prism;
    if (window.__AG_MONITOR_MOCK__.prefs) {
      prefs = { ...DEFAULT_PREFS, ...window.__AG_MONITOR_MOCK__.prefs };
      lang = detectLang(prefs.lang);
      t = createTranslator(lang);
    }
    applyEffectiveThemeAndTokens();
    applyStaticLabels();
    if (window.__AG_MONITOR_MOCK__.watchdog) {
      watchdogState = window.__AG_MONITOR_MOCK__.watchdog;
      renderWatchdog(watchdogState);
    }
    await poll(false);
    return;
  }

  try {
    await app.connect();
    const hostCtx = app.getHostContext();
    if (hostCtx?.theme) {
      hostTheme = hostCtx.theme === 'light' ? 'light' : 'dark';
    }
    try {
      const prefRes = await app.callServerTool({ name: 'app_get_preferences', arguments: {} });
      const sc = (prefRes as { structuredContent?: { prism?: PrismTheme; prefs?: Partial<UiPrefs> } }).structuredContent;
      if (sc?.prism) prismTheme = sc.prism;
      if (sc?.prefs) {
        prefs = { ...DEFAULT_PREFS, ...sc.prefs };
        lang = detectLang(prefs.lang);
        t = createTranslator(lang);
      }
    } catch {
      // Optional preferences
    }
    applyEffectiveThemeAndTokens();
    applyStaticLabels();
    await poll(true);
    void fetchWatchdog();
  } catch (err) {
    setNotice(t('noticeWaitingHost', { msg: err instanceof Error ? err.message : String(err) }));
    renderAll(false, true);
  }
}

void boot();
