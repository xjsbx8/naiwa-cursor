# Naiwa Cursor - restore Windows default pointers
$ErrorActionPreference = 'Stop'
$reg = 'HKCU:\Control Panel\Cursors'
$roles = 'Arrow,Help,AppStarting,Wait,Crosshair,IBeam,NWPen,No,SizeNS,SizeWE,SizeNWSE,SizeNESW,SizeAll,Hand' -split ','
foreach ($k in $roles) { Set-ItemProperty -Path $reg -Name $k -Value '' }
Set-ItemProperty -Path $reg -Name 'Scheme Source' -Value 0
Set-Item -Path $reg -Value ''
Add-Type -Namespace Win32 -Name Native -MemberDefinition '[DllImport("user32.dll")] public static extern bool SystemParametersInfo(uint uiAction, uint uiParam, IntPtr pvParam, uint fWinIni);'
[Win32.Native]::SystemParametersInfo(0x57, 0, [IntPtr]::Zero, 3) | Out-Null
Write-Host '已还原为系统默认指针（方案列表里仍保留 Naiwa，可随时切回）。' -ForegroundColor Yellow
