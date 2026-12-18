# Flipzy - installer (current user only, no admin needed)
$ErrorActionPreference = 'Stop'
$Name = 'Flipzy'
$Src  = $PSScriptRoot
$Dest = Join-Path $env:LOCALAPPDATA "Programs\$Name"
Write-Host ""
Write-Host "  กำลังติดตั้ง $Name ..." -ForegroundColor DarkYellow

# 1) Python
$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py -or $py -like '*WindowsApps*') {
    Write-Host "  ไม่พบ Python - ติดตั้งก่อนด้วยคำสั่ง: winget install Python.Python.3.13" -ForegroundColor Red
    Read-Host "  กด Enter เพื่อปิด"; exit 1
}
$pyw = Join-Path (Split-Path $py) 'pythonw.exe'
if (-not (Test-Path $pyw)) { $pyw = $py }
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host "  คำเตือน: ไม่พบ ffmpeg (ใช้แปลงรูป/เสียง/วิดีโอ) - ติดตั้งด้วย: winget install Gyan.FFmpeg" -ForegroundColor Yellow
}

# 2) libraries
Write-Host "  ตรวจไลบรารีที่ต้องใช้..."
& $py -m pip install --disable-pip-version-check -q -r (Join-Path $Src 'requirements.txt')

# 3) stop a running copy
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -match '(Som|Flipzy)\.pyw' -or $_.CommandLine -match 'som-wheel.+app\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 500

# 3b) remove the earlier version ("Convert all types of files") and keep its settings
$Old = 'Convert all types of files'
foreach ($dir in [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Startup')) {
    Remove-Item -LiteralPath (Join-Path $dir "$Old.lnk") -Force -ErrorAction SilentlyContinue
}
Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath('Programs')) "ถอนการติดตั้ง $Old.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ConvertAllTypesOfFiles' -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path $env:LOCALAPPDATA "Programs\$Old") -Recurse -Force -ErrorAction SilentlyContinue
$oldCfg = Join-Path $env:APPDATA 'Som\settings.json'
$newCfgDir = Join-Path $env:APPDATA 'Flipzy'
if ((Test-Path $oldCfg) -and -not (Test-Path (Join-Path $newCfgDir 'settings.json'))) {
    New-Item -ItemType Directory -Force -Path $newCfgDir | Out-Null
    Copy-Item $oldCfg $newCfgDir
}
Remove-Item -LiteralPath (Join-Path $env:APPDATA 'Som') -Recurse -Force -ErrorAction SilentlyContinue

# 4) copy program files
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
foreach ($f in 'app.py','core.py','wheel.py','ui.py','Flipzy.pyw','icon.ico','flipzy_logo.png','flipzy_icon.png','requirements.txt','uninstall.ps1') {
    Copy-Item -LiteralPath (Join-Path $Src $f) -Destination $Dest -Force
}
Remove-Item -LiteralPath (Join-Path $Dest '__pycache__') -Recurse -Force -ErrorAction SilentlyContinue

# 5) shortcuts
$ws   = New-Object -ComObject WScript.Shell
$icon = Join-Path $Dest 'icon.ico'
$app  = Join-Path $Dest 'Flipzy.pyw'
function New-Link($path, $target, $arguments) {
    $l = $ws.CreateShortcut($path)
    $l.TargetPath = $target; $l.Arguments = $arguments
    $l.WorkingDirectory = $Dest; $l.IconLocation = $icon; $l.Save()
}
$programs = [Environment]::GetFolderPath('Programs')
$desktop  = [Environment]::GetFolderPath('Desktop')
$startup  = [Environment]::GetFolderPath('Startup')
New-Link (Join-Path $programs "$Name.lnk") $pyw "`"$app`""
New-Link (Join-Path $desktop  "$Name.lnk") $pyw "`"$app`""
New-Link (Join-Path $startup  "$Name.lnk") $pyw "`"$app`" --tray"      # run at every sign-in
$ps = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
New-Link (Join-Path $programs "ถอนการติดตั้ง $Name.lnk") $ps "-NoProfile -ExecutionPolicy Bypass -File `"$Dest\uninstall.ps1`""

# 6) Windows "Installed apps" entry
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Flipzy'
New-Item -Path $key -Force | Out-Null
$props = @{
    DisplayName = $Name; DisplayIcon = $icon; DisplayVersion = '1.0'; Publisher = 'Personal'
    InstallLocation = $Dest
    UninstallString = "`"$ps`" -NoProfile -ExecutionPolicy Bypass -File `"$Dest\uninstall.ps1`""
}
foreach ($k in $props.Keys) { Set-ItemProperty -Path $key -Name $k -Value $props[$k] }
Set-ItemProperty -Path $key -Name NoModify -Value 1 -Type DWord
Set-ItemProperty -Path $key -Name NoRepair -Value 1 -Type DWord

# 7) start it now
Start-Process -FilePath $pyw -ArgumentList "`"$app`"" -WorkingDirectory $Dest
Write-Host ""
Write-Host "  ติดตั้งเสร็จแล้ว!" -ForegroundColor Green
Write-Host "  - โปรแกรมอยู่ที่: $Dest"
Write-Host "  - มีทางลัดบน Desktop และใน Start Menu"
Write-Host "  - จะเปิดเองทุกครั้งที่เปิดเครื่อง (ปิดได้ในหน้าตั้งค่าของโปรแกรม)"
Write-Host "  - ถอนการติดตั้ง: Settings > Apps > Installed apps > $Name"
Write-Host ""
