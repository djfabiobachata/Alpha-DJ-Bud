# Alpha DJ Bud installer for Windows 10 / 11.
# Started by "Install Alpha DJ Bud (Windows).bat". Run it again to update.
# Installs into %LOCALAPPDATA%\Alpha DJ Bud and adds Start menu + Desktop shortcuts.
param([switch]$NoLaunch, [switch]$NoShortcuts)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$Src  = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)   # the downloaded folder
$Dest = Join-Path $env:LOCALAPPDATA "Alpha DJ Bud"
Write-Host "== Alpha DJ Bud installer ==" -ForegroundColor Green

function Find-Python {
    foreach ($cmd in @("py -3", "python", "python3")) {
        $parts = $cmd.Split(" ")
        $exe = $parts[0]
        $rest = @($parts | Select-Object -Skip 1)
        if (Get-Command $exe -ErrorAction SilentlyContinue) {
            try {
                $out = & $exe @rest -c "import sys; print(sys.executable if sys.version_info >= (3, 9) else '')" 2>$null
                if ($LASTEXITCODE -eq 0 -and "$out".Trim()) { return "$out".Trim() }
            } catch {}
        }
    }
    foreach ($p in (Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue)) {
        return $p.FullName
    }
    return $null
}

Write-Host "1/5 Looking for Python 3..."
$Py = Find-Python
if (-not $Py) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "    Python not found: installing Python 3.12 for this user (winget)..."
        winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements | Out-Host
        $Py = Find-Python
    }
}
if (-not $Py) {
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show("Python 3 is needed. Install it from python.org (tick 'Add python.exe to PATH'), then run this installer again.", "Alpha DJ Bud") | Out-Null
    Start-Process "https://www.python.org/downloads/windows/"
    exit 1
}
Write-Host "    $Py"

Write-Host "2/5 Copying the app..."
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
$App = Join-Path $Dest "app"
if (Test-Path $App) { Remove-Item -Recurse -Force $App }
New-Item -ItemType Directory -Force -Path $App | Out-Null
foreach ($item in @("alpha_dj_bud", "assets", "requirements.txt")) {
    Copy-Item -Recurse -Force (Join-Path $Src $item) (Join-Path $App $item)
}
Get-ChildItem -Recurse $App | Unblock-File -ErrorAction SilentlyContinue

Write-Host "3/5 Preparing Python (first time can take a few minutes, internet needed)..."
$Venv = Join-Path $Dest "venv"
$VPy = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $VPy)) { & $Py -m venv $Venv }
& $VPy -m pip install --quiet --upgrade pip 2>&1 | Out-Null
& $VPy -m pip install --quiet -r (Join-Path $App "requirements.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "    (some components could not be installed: the app will open in the browser)" -ForegroundColor Yellow }

Write-Host "4/5 Creating the shortcuts..."
$Launcher = Join-Path $Dest "Alpha DJ Bud.pyw"
Copy-Item -Force (Join-Path $App "alpha_dj_bud\launch_windows.pyw") $Launcher
$PyW = Join-Path $Venv "Scripts\pythonw.exe"
$Icon = Join-Path $App "assets\AppIcon.ico"
if (-not $NoShortcuts) {
    $Shell = New-Object -ComObject WScript.Shell
    $Places = @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))
    foreach ($dir in $Places) {
        $lnk = $Shell.CreateShortcut((Join-Path $dir "Alpha DJ Bud.lnk"))
        $lnk.TargetPath = $PyW
        $lnk.Arguments = '"' + $Launcher + '"'
        $lnk.WorkingDirectory = $Dest
        $lnk.IconLocation = "$Icon,0"
        $lnk.Description = "Alpha DJ Bud - next track assistant"
        $lnk.Save()
    }
}

$wv = "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
$wvu = "HKCU:\Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
if (-not ((Test-Path $wv) -or (Test-Path $wvu))) {
    Write-Host "    Note: Microsoft Edge WebView2 not found: Alpha DJ Bud will open in a browser window." -ForegroundColor Yellow
    Write-Host "    For its own window install WebView2: https://go.microsoft.com/fwlink/p/?LinkId=2124703" -ForegroundColor Yellow
}

Write-Host "5/5 Done! Alpha DJ Bud is in the Start menu and on the Desktop." -ForegroundColor Green
if (-not $NoLaunch) { Start-Process -FilePath $PyW -ArgumentList ('"' + $Launcher + '"') -WorkingDirectory $Dest }
