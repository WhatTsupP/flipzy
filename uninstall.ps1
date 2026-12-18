# Flipzy - uninstaller
param([switch]$Quiet)
$Name = 'Flipzy'
$Dest = Join-Path $env:LOCALAPPDATA "Programs\$Name"
Add-Type -AssemblyName System.Windows.Forms
if (-not $Quiet) {
$ok = [System.Windows.Forms.MessageBox]::Show("ถอนการติดตั้ง $Name ใช่ไหม?`n(ไฟล์ที่แปลงไว้แล้วจะไม่ถูกลบ)", $Name, 'YesNo', 'Question')
if ($ok -ne 'Yes') { exit }
}
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'Flipzy\.pyw' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 500
foreach ($dir in [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Startup')) {
    Remove-Item -LiteralPath (Join-Path $dir "$Name.lnk") -Force -ErrorAction SilentlyContinue
}
Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath('Programs')) "ถอนการติดตั้ง $Name.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Flipzy' -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path $env:APPDATA 'Flipzy') -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $Dest -Recurse -Force -ErrorAction SilentlyContinue
[System.Windows.Forms.MessageBox]::Show("ถอนการติดตั้ง $Name เรียบร้อยแล้ว", $Name) | Out-Null
