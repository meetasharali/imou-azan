# Azan for IMOU cameras - Windows install (mini PC or any PC that stays on)
# Usage: open PowerShell and run
#   irm https://raw.githubusercontent.com/meetasharali/imou-azan/main/scripts/install-windows.ps1 | iex
$ErrorActionPreference = 'Stop'
$Repo = 'meetasharali/imou-azan'
$AppDir = Join-Path $env:LOCALAPPDATA 'imou-azan-app'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

Write-Host ""
Write-Host "== Azan for IMOU cameras: Windows install ==" -ForegroundColor Green

function Find-Python {
  foreach ($c in @('py', 'python')) {
    $cmd = Get-Command $c -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike '*WindowsApps*') {
      $exe = & $c -c "import sys; print(sys.executable)" 2>$null
      if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
    }
  }
  $p = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
  if ($p) { return $p.FullName }
  return $null
}

# 1. Python
$py = Find-Python
if (-not $py) {
  Write-Host "Installing Python (official installer via winget)..."
  winget install -e --id Python.Python.3.12 --scope user --silent --accept-source-agreements --accept-package-agreements
  $py = Find-Python
}
if (-not $py) { throw "Python could not be installed. Install it from python.org, then run this again." }
$pyw = Join-Path (Split-Path $py) 'pythonw.exe'
Write-Host "Python: $py"

# 2. FFmpeg (optional, lets you upload MP3 azans)
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -and -not (Test-Path "$env:LOCALAPPDATA\Microsoft\WinGet\Links\ffmpeg.exe")) {
  Write-Host "Installing FFmpeg (for MP3 uploads)..."
  try { winget install -e --id Gyan.FFmpeg --silent --accept-source-agreements --accept-package-agreements } catch { Write-Host "FFmpeg skipped - you can still use WAV files." }
}

# 3. Download the app
$zip = Join-Path $env:TEMP 'imou-azan.zip'
Invoke-WebRequest "https://github.com/$Repo/archive/refs/heads/main.zip" -OutFile $zip -UseBasicParsing
$tmp = Join-Path $env:TEMP 'imou-azan-extract'
if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
Expand-Archive $zip $tmp
Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $pyw } | ForEach-Object {
  $cl = (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)").CommandLine
  if ($cl -like '*imou_azan*') { Stop-Process -Id $_.Id -Force }
}
if (Test-Path $AppDir) { Remove-Item $AppDir -Recurse -Force }
Move-Item (Get-ChildItem $tmp | Select-Object -First 1).FullName $AppDir
Write-Host "App installed in $AppDir"

# 4. Start automatically when you sign in (no window)
$startup = [Environment]::GetFolderPath('Startup')
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path $startup 'Azan for IMOU cameras.lnk'))
$lnk.TargetPath = $pyw
$lnk.Arguments = '-m imou_azan'
$lnk.WorkingDirectory = $AppDir
$lnk.Description = 'Azan for IMOU cameras'
$lnk.Save()

# 5. Start now
Start-Process -FilePath $pyw -ArgumentList '-m imou_azan' -WorkingDirectory $AppDir
Start-Sleep -Seconds 3
Start-Process 'http://localhost:8080'
$ip = & $py -c "import sys; sys.path.insert(0, r'$AppDir'); from imou_azan.discovery import local_ip; print(local_ip())"
Write-Host ""
Write-Host "Done! The setup page is opening in your browser." -ForegroundColor Green
Write-Host "From a phone on the same Wi-Fi, open:  http://$($ip):8080"
Write-Host "If Windows asks about the firewall, allow access on PRIVATE networks."
Write-Host "Tip for a mini PC: turn on automatic sign-in so the azan starts after a power cut (see README)."
