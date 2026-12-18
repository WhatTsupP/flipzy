$Name = 'Flipzy'
$Dest = Join-Path $env:LOCALAPPDATA "Programs\$Name"
"program files : " + ((Get-ChildItem -LiteralPath $Dest -Name) -join ', ')
foreach ($d in 'Programs','Desktop','Startup') {
    $p = Join-Path ([Environment]::GetFolderPath($d)) "$Name.lnk"
    "$d shortcut : " + (Test-Path -LiteralPath $p)
}
$k = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Flipzy'
"installed-apps entry : " + (Test-Path $k)
"running : " + [bool](Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like "*$Dest*" })
$Old = 'Convert all types of files'
"old version left : " + ((Test-Path (Join-Path $env:LOCALAPPDATA "Programs\$Old")) -or (Test-Path (Join-Path ([Environment]::GetFolderPath('Startup')) "$Old.lnk")) -or (Test-Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ConvertAllTypesOfFiles'))
