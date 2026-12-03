'use strict';

/**
 * Cross-platform launcher for Antigravity Monitor MCP server.
 * Probes Python >= 3.9 across Windows (python / py -3 / python3) and
 * macOS / Linux (python3 / python) so mcp_config.json works out of the box.
 */

const { spawn, spawnSync } = require('node:child_process');
const path = require('node:path');

const SERVER_PATH = path.resolve(__dirname, 'server.py');

function isValidPython(cmd, prefixArgs) {
  try {
    const res = spawnSync(
      cmd,
      [...prefixArgs, '-c', 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")'],
      { encoding: 'utf8', timeout: 4000, windowsHide: true }
    );
    if (res.status !== 0 || !res.stdout) return false;
    const match = res.stdout.trim().match(/^(\d+)\.(\d+)/);
    if (!match) return false;
    const major = Number(match[1]);
    const minor = Number(match[2]);
    return major > 3 || (major === 3 && minor >= 9);
  } catch {
    return false;
  }
}

function findPython() {
  const candidates = [];
  const envPy = process.env.ANTIGRAVITY_MONITOR_PYTHON;
  if (envPy && envPy.trim()) {
    candidates.push({ cmd: envPy.trim(), prefix: [] });
  }
  if (process.platform === 'win32') {
    candidates.push(
      { cmd: 'python', prefix: [] },
      { cmd: 'py', prefix: ['-3'] },
      { cmd: 'python3', prefix: [] }
    );
  } else {
    candidates.push(
      { cmd: 'python3', prefix: [] },
      { cmd: 'python', prefix: [] }
    );
  }
  for (const cand of candidates) {
    if (isValidPython(cand.cmd, cand.prefix)) return cand;
  }
  return null;
}

const py = findPython();
if (!py) {
  process.stderr.write(
    '[antigravity-monitor] Python 3.9+ not found. Please install Python 3.9+ or set ANTIGRAVITY_MONITOR_PYTHON.\n'
  );
  process.exit(1);
}

const child = spawn(py.cmd, [...py.prefix, SERVER_PATH, ...process.argv.slice(2)], {
  stdio: 'inherit',
  env: {
    ...process.env,
    PYTHONUTF8: '1',
    PYTHONUNBUFFERED: '1',
  },
  windowsHide: true,
});

for (const sig of ['SIGINT', 'SIGTERM']) {
  process.on(sig, () => {
    try {
      child.kill(sig);
    } catch {
      // Ignore already exited child
    }
  });
}

child.on('error', (err) => {
  process.stderr.write(`[antigravity-monitor] Failed to launch server.py: ${err.message}\n`);
  process.exit(1);
});

child.on('exit', (code, signal) => {
  if (signal) process.exit(1);
  process.exit(typeof code === 'number' ? code : 0);
});
