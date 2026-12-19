<#
.SYNOPSIS
  One command to set up and open VI Vehicle Mods on Windows.

.DESCRIPTION
  Finds Python 3.10+, makes a private Python environment in .venv with numpy and scipy, checks Blender,
  Docker and openrage-cli (tools/doctor.py), says exactly what is missing, then opens the web
  interface at http://127.0.0.1:8765. Nothing is installed outside this folder.

  .\start.ps1               check, then open the web interface
  .\start.ps1 -Check        only check
  .\start.ps1 -Port 8800    another port
  .\start.ps1 -NoBrowser    do not open a browser tab
  Or double-click start.cmd.
#>
param(
  [switch]$Check,
  [int]$Port = 8765,
  [switch]$NoBrowser
)
$ErrorActionPreference = 'Continue'  # PowerShell 5.1 would turn a program's stderr into an error
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Say($text, $color) { if ($color) { Write-Host $text -ForegroundColor $color } else { Write-Host $text } }
function Stop-With($text) {
  Say ''
  Say $text Red
  Say ''
  exit 1
}

Say ''
Say 'VI Vehicle Mods' Cyan
Say '---------------'

# ---- 1. Python ---------------------------------------------------------------------------------
# "python" may be the Microsoft Store stub, which prints nothing useful: ask each candidate for its version.
$py = $null
$candidates = @(@('py', '-3'), @('python'), @('python3'))
foreach ($c in $candidates) {
  $exe = $c[0]
  if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
  $args0 = @()
  if ($c.Count -gt 1) { $args0 = $c[1..($c.Count - 1)] }
  try {
    $v = & $exe @args0 -c "import sys; print('%d.%d' % sys.version_info[:2]); print(sys.executable)" 2>$null
  } catch { continue }
  if ($LASTEXITCODE -ne 0 -or -not $v) { continue }
  $ver = [version]($v[0])
  if ($ver -ge [version]'3.10') { $py = $v[1]; Say ("  ok   Python {0}  ({1})" -f $v[0], $py) Green; break }
  Say ("  --   Python {0} at {1} is too old" -f $v[0], $v[1]) Yellow
}
if (-not $py) {
  Stop-With @'
  MISSING  Python 3.10 or newer.
    Install Python 3.12 from https://www.python.org/downloads/windows/
    and tick "Add python.exe to PATH" in the installer. Then run this again.
'@
}

# ---- 2. A private environment with numpy and scipy -------------------------------------------------------
$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
  Say '  ..   making .venv (a private Python environment for this folder)'
  & $py -m venv .venv
  if ($LASTEXITCODE -ne 0) { Stop-With '  Could not make .venv. Is the folder writable? Try: python -m venv .venv' }
}
& $venvPy -c "import numpy, scipy" 2>$null
if ($LASTEXITCODE -ne 0) {
  Say '  ..   installing numpy and scipy into .venv (needs the internet once)'
  & $venvPy -m pip install --disable-pip-version-check -q -r requirements.txt
  if ($LASTEXITCODE -ne 0) { Stop-With '  pip could not install the requirements. Check the internet connection, then run this again.' }
}
Say '  ok   .venv with numpy and scipy' Green

# ---- 3. Blender, Docker, openrage-cli, console settings -----------------------------------------
if (-not (Test-Path (Join-Path $Root 'vimod.env')) -and (Test-Path (Join-Path $Root 'vimod.env.example'))) {
  Copy-Item (Join-Path $Root 'vimod.env.example') (Join-Path $Root 'vimod.env')
  Say '  ok   made vimod.env from vimod.env.example (set the console address in the web interface)' Green
}
Say ''
& $venvPy tools/doctor.py
$ready = ($LASTEXITCODE -eq 0)
Say ''
if ($Check) {
  if ($ready) { exit 0 } else { exit 1 }
}
if (-not $ready) {
  Say 'Some things needed to build cars are missing (see MISS above). The web interface opens anyway:' Yellow
  Say 'its Setup page lists the same fixes and checks again when you press "Check again".' Yellow
  Say ''
}

# ---- 4. The web interface ----------------------------------------------------------------------
$uiArgs = @('tools/import/ui.py', '--port', $Port)
if ($NoBrowser) { $uiArgs += '--no-browser' }
Say ("Opening http://127.0.0.1:{0}/  (close this window or press Ctrl+C to stop)" -f $Port) Cyan
& $venvPy @uiArgs
