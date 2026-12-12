'use strict';

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

function cleanUserInput(raw) {
  if (typeof raw !== 'string') return '';
  let text = raw.trim();
  const match = text.match(/<USER_REQUEST>\s*([\s\S]*?)\s*<\/USER_REQUEST>/i);
  if (match) text = match[1].trim();
  return text.slice(0, 2000);
}

function validId(id) {
  return typeof id === 'string' && id.length > 0 && id.length <= 128 && /^[A-Za-z0-9_.-]+$/.test(id) && id !== '.' && !id.includes('..');
}

function liveDir() {
  if (process.env.ANTIGRAVITY_MONITOR_LIVE_DIR) {
    return path.resolve(process.env.ANTIGRAVITY_MONITOR_LIVE_DIR);
  }
  if (process.env.ANTIGRAVITY_MONITOR_DATA_DIR) {
    return path.join(path.resolve(process.env.ANTIGRAVITY_MONITOR_DATA_DIR), 'live');
  }
  return path.join(os.homedir(), '.gemini', 'antigravity-monitor', 'live');
}

function dataDir() {
  if (process.env.ANTIGRAVITY_MONITOR_DATA_DIR) {
    return path.resolve(process.env.ANTIGRAVITY_MONITOR_DATA_DIR);
  }
  return path.dirname(liveDir());
}

const NET_ERROR_RE = /(unexpected\s+eof|\beof\b|use of closed network connection|connection reset|stream idle timeout|context deadline exceeded|i\/o timeout|wsarecv|wsasend|proxyconnect)/i;

function sanitizeGatewayProxyHint(raw) {
  if (typeof raw !== 'string') return '';
  const cleaned = raw.replace(/[\x00-\x1f\x7f]/g, '').trim();
  if (!cleaned) return '';
  try {
    const candidate = cleaned.includes('://') ? cleaned : `http://${cleaned}`;
    const u = new URL(candidate);
    const scheme = u.protocol.replace(':', '').toLowerCase();
    if (!['http', 'https', 'socks5', 'socks4', 'socks'].includes(scheme) || !u.hostname) return '';
    const host = u.hostname.includes(':') && !u.hostname.startsWith('[') ? `[${u.hostname}]` : u.hostname;
    return `${scheme}://${host}${u.port ? `:${u.port}` : ''}`.slice(0, 120);
  } catch {
    return '';
  }
}

function readExternalGatewayClue() {
  const proxyHint = sanitizeGatewayProxyHint(process.env.AGY_LLM_GATEWAY_PROXY_URL || '');
  const hasCustomCa = Boolean(
    (process.env.AGY_LLM_GATEWAY_CA_CERT || '').trim() || (process.env.AGY_CA_CERT || '').trim()
  );
  return { proxyHint, hasCustomCa };
}

function computePhaseElapsedSec(prev, nowMs) {
  if (!prev || prev.phase !== 'thinking' || typeof prev.phase_started_at !== 'string') return null;
  const startedMs = Date.parse(prev.phase_started_at);
  if (!Number.isFinite(startedMs)) return null;
  const diff = (nowMs - startedMs) / 1000;
  if (diff < 0 || diff > 3600) return null;
  return Math.round(diff * 10) / 10;
}

function readExisting(filePath) {
  try {
    const parsed = JSON.parse(fs.readFileSync(filePath, 'utf8'));
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

function readWatchdogConfig() {
  const defaults = { enabled: true, auto_continue_on_error: true, max_stop_retries: 2 };
  const cfgPath = path.join(dataDir(), 'watchdog_config.json');
  const raw = readExisting(cfgPath);
  const maxRetries = typeof raw.max_stop_retries === 'number' && Number.isFinite(raw.max_stop_retries)
    ? Math.max(0, Math.min(3, Math.floor(raw.max_stop_retries)))
    : defaults.max_stop_retries;
  return {
    enabled: typeof raw.enabled === 'boolean' ? raw.enabled : defaults.enabled,
    auto_continue_on_error: typeof raw.auto_continue_on_error === 'boolean' ? raw.auto_continue_on_error : defaults.auto_continue_on_error,
    max_stop_retries: maxRetries,
  };
}

function appendWatchdogEvent(ev) {
  try {
    const dir = dataDir();
    fs.mkdirSync(dir, { recursive: true });
    fs.appendFileSync(
      path.join(dir, 'watchdog_events.jsonl'),
      JSON.stringify({ ts: new Date().toISOString(), ...ev }) + '\n',
      'utf8'
    );
  } catch {
    // Ignore logging failures
  }
}

function atomicWrite(filePath, data) {
  const dir = path.dirname(filePath);
  fs.mkdirSync(dir, { recursive: true });
  const tmp = path.join(dir, `.${path.basename(filePath)}.${process.pid}.${Date.now()}.tmp`);
  try {
    fs.writeFileSync(tmp, JSON.stringify(data), 'utf8');
    fs.renameSync(tmp, filePath);
  } finally {
    try {
      if (fs.existsSync(tmp)) fs.unlinkSync(tmp);
    } catch {
      // Ignore cleanup failures
    }
  }
}

function main() {
  let raw = '';
  try {
    raw = fs.readFileSync(0, 'utf8');
  } catch {
    return {};
  }
  if (!raw || !raw.trim()) return {};

  let payload;
  try {
    payload = JSON.parse(raw);
  } catch {
    return {};
  }
  if (!payload || typeof payload !== 'object') return {};

  const cid = payload.conversationId;
  if (!validId(cid)) return {};

  const event = typeof payload.hookEventName === 'string' ? payload.hookEventName : '';
  const nowDate = new Date();
  const now = nowDate.toISOString();
  const nowMs = nowDate.getTime();
  const target = path.join(liveDir(), `${cid}.json`);
  const prev = readExisting(target);
  const gwClue = readExternalGatewayClue();

  const workspaces = Array.isArray(payload.workspacePaths)
    ? payload.workspacePaths.filter((v) => typeof v === 'string' && v.trim()).slice(0, 8)
    : (Array.isArray(prev.workspace_paths) ? prev.workspace_paths : []);

  const userInput = cleanUserInput(payload.lastUserInput);
  const next = {
    ...prev,
    conversation_id: cid,
    event,
    updated_at: now,
    started_at: prev.started_at || now,
    workspace_paths: workspaces,
    cwd: (typeof payload.cwd === 'string' && payload.cwd) || prev.cwd || workspaces[0] || '',
    transcript_path: (typeof payload.transcriptPath === 'string' && payload.transcriptPath) || prev.transcript_path || '',
    artifact_dir: (typeof payload.artifactDirectoryPath === 'string' && payload.artifactDirectoryPath) || prev.artifact_dir || '',
    model_name: (typeof payload.modelName === 'string' && payload.modelName) || prev.model_name || '',
    last_user_input: userInput || prev.last_user_input || '',
    first_user_input: prev.first_user_input || userInput || '',
    external_gateway_proxy: gwClue.proxyHint,
    external_gateway_has_ca: gwClue.hasCustomCa,
  };

  if (typeof payload.invocationNum === 'number') {
    next.invocation_num = payload.invocationNum;
  }
  if (typeof payload.initialNumSteps === 'number') {
    next.initial_num_steps = payload.initialNumSteps;
  }

  let hookOutput = {};
  let pendingContinueEvent = null;
  if (event === 'SessionStart') {
    next.state = 'running';
    next.phase = 'starting';
    next.phase_started_at = now;
    next.auto_continue_count = 0;
    delete next.termination_reason;
    delete next.error;
    delete next.stopped_at;
  } else if (event === 'PreInvocation') {
    next.state = 'running';
    next.phase = 'thinking';
    next.phase_started_at = now;
    if (!next.turn_started_at || prev.state !== 'running') {
      next.turn_started_at = now;
      next.auto_continue_count = 0;
    }
    delete next.termination_reason;
    delete next.error;
    delete next.stopped_at;
  } else if (event === 'PostInvocation') {
    next.state = 'running';
    next.phase = 'post_tools';
    next.phase_started_at = now;
  } else if (event === 'Stop') {
    const reason = typeof payload.terminationReason === 'string' ? payload.terminationReason : 'NO_TOOL_CALL';
    const errText = typeof payload.error === 'string' ? payload.error.slice(0, 1000) : '';
    const fullyIdle = payload.fullyIdle !== false;
    next.termination_reason = reason;
    next.fully_idle = fullyIdle;
    next.stopped_at = now;
    if (errText) next.error = errText;

    const wdCfg = readWatchdogConfig();
    const usedRetries = typeof prev.auto_continue_count === 'number' ? prev.auto_continue_count : 0;
    const isNetErr = reason === 'ERROR' && NET_ERROR_RE.test(errText);
    const phaseElapsedSec = isNetErr ? computePhaseElapsedSec(prev, nowMs) : null;
    if (
      isNetErr &&
      wdCfg.enabled &&
      wdCfg.auto_continue_on_error &&
      wdCfg.max_stop_retries > 0 &&
      usedRetries < wdCfg.max_stop_retries
    ) {
      const attempt = usedRetries + 1;
      next.auto_continue_count = attempt;
      next.state = 'running';
      next.phase = 'thinking';
      next.phase_started_at = now;
      const msg = `Network stream interrupted (${errText.slice(0, 80)}). Auto-resuming (${attempt}/${wdCfg.max_stop_retries}) from where you left off.`;
      hookOutput = { decision: 'continue', reason: msg };
      pendingContinueEvent = {
        kind: 'stop_continue',
        conversation_id: cid,
        attempt,
        max_attempts: wdCfg.max_stop_retries,
        phase_elapsed_sec: phaseElapsedSec,
        message: msg,
      };
    } else if (reason === 'USER_CANCELED') {
      next.state = 'canceled';
      next.phase = 'canceled';
    } else if (reason === 'ERROR' || errText) {
      next.state = 'failed';
      next.phase = 'error';
      if (isNetErr) {
        pendingContinueEvent = {
          kind: 'net_eof',
          conversation_id: cid,
          phase_elapsed_sec: phaseElapsedSec,
          message: `Network stream interrupted (${errText.slice(0, 80)}).`,
        };
      }
    } else if (!fullyIdle) {
      next.state = 'running';
      next.phase = 'background';
    } else {
      next.state = 'completed';
      next.phase = 'idle';
    }
  }

  try {
    atomicWrite(target, next);
  } catch {
    // Only return continue after retry count is durably persisted to prevent infinite retry loops
    return {};
  }
  if (pendingContinueEvent) {
    appendWatchdogEvent(pendingContinueEvent);
  }
  return hookOutput;
}

let out = {};
try {
  out = main() || {};
} catch {
  out = {};
} finally {
  process.stdout.write(JSON.stringify(out));
}
