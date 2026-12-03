<#
.SYNOPSIS
  Install Antigravity Monitor plugin into ~/.gemini/config/plugins/antigravity-monitor on Windows.
.PARAMETER InstallSidecar
  Also register the optional background watchdog sidecar under ~/.gemini/config/sidecars/.
#>
param(
  [switch]$InstallSidecar
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PluginDir = Join-Path $HOME '.gemini\config\plugins\antigravity-monitor'

Write-Host "==> Installing Antigravity Monitor to $PluginDir" -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path $PluginDir | Out-Null

$Files = @(
  'plugin.json',
  'mcp_config.json',
  'hooks.json',
  'launcher.cjs',
  'hook_telemetry.cjs',
  'server.py',
  'session_reader.py',
  'watchdog.py',
  'assets\logo.svg',
  'ui\dist\monitor.html'
)

foreach ($rel in $Files) {
  $src = Join-Path $RepoRoot $rel
  $dst = Join-Path $PluginDir $rel
  if (-not (Test-Path -Path $src -PathType Leaf)) {
    throw "Missing required file: $src. Run 'npm run build' in ui/ first if ui\dist\monitor.html is absent."
  }
  $parent = Split-Path -Parent $dst
  if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
  Copy-Item -Path $src -Destination $dst -Force
}

if ($InstallSidecar) {
  $pyExe = & node -e "const {spawnSync}=require('node:child_process');const c=[];if(process.env.ANTIGRAVITY_MONITOR_PYTHON)c.push([process.env.ANTIGRAVITY_MONITOR_PYTHON]);c.push(['python'],['py','-3'],['python3']);for(const a of c){try{const r=spawnSync(a[0],[...a.slice(1),'-c','import sys;print(sys.executable if sys.version_info>=(3,9) else \"\")'],{encoding:'utf8',timeout:4000,windowsHide:true});if(r.status===0&&r.stdout.trim()){process.stdout.write(r.stdout.trim());process.exit(0)}}catch{}}process.exit(1)"
  if ($LASTEXITCODE -ne 0 -or -not $pyExe) { throw "Python 3.9+ not found for Sidecar registration." }
  $SidecarDir = Join-Path $HOME '.gemini\config\sidecars\antigravity-watchdog'
  New-Item -ItemType Directory -Force -Path $SidecarDir | Out-Null
  $sidecarObj = [ordered]@{
    command = $pyExe.Trim().Replace('\', '/')
    args = @(
      (Join-Path $PluginDir 'watchdog.py').Replace('\', '/'),
      '--daemon',
      '--role',
      'sidecar'
    )
    restart_policy = 'always'
    display_name = 'Antigravity Anti-Freeze Watchdog'
    description = 'Background anti-freeze watchdog for Google Antigravity.'
    env = [ordered]@{
      PYTHONUTF8 = '1'
      PYTHONUNBUFFERED = '1'
    }
  }
  $sidecarJson = $sidecarObj | ConvertTo-Json -Depth 4
  [System.IO.File]::WriteAllText((Join-Path $SidecarDir 'sidecar.json'), $sidecarJson, [System.Text.UTF8Encoding]::new($false))
  Write-Host "==> Registered background sidecar in $SidecarDir" -ForegroundColor Green
}

Write-Host "==> Verifying installation with launcher.cjs --doctor" -ForegroundColor Cyan
& node (Join-Path $PluginDir 'launcher.cjs') --doctor
if ($LASTEXITCODE -ne 0) {
  throw "Doctor check failed with exit code $LASTEXITCODE"
}
Write-Host "`nDone! Restart Antigravity (or reload plugins) and open 'Antigravity Monitor'." -ForegroundColor Green
