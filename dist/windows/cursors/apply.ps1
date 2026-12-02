# Naiwa Cursor - apply without administrator rights
$ErrorActionPreference = 'Stop'
$src = $PSScriptRoot
$dst = Join-Path $env:LOCALAPPDATA 'NaiwaCursor'
New-Item -ItemType Directory -Force -Path $dst | Out-Null
Get-ChildItem -Path $src -File | Where-Object { $_.Extension -in '.cur', '.ani' } | Copy-Item -Destination $dst -Force

$roles = [ordered]@{
    Arrow = 'arrow.cur'
    Help = 'help.cur'
    AppStarting = 'working.ani'
    Wait = 'wait.ani'
    Crosshair = 'precision.cur'
    IBeam = 'text.cur'
    NWPen = 'handwriting.cur'
    No = 'unavailable.cur'
    SizeNS = 'size_ns.cur'
    SizeWE = 'size_we.cur'
    SizeNWSE = 'size_nwse.cur'
    SizeNESW = 'size_nesw.cur'
    SizeAll = 'move.cur'
    Hand = 'link.cur'
}
$reg = 'HKCU:\Control Panel\Cursors'
foreach ($k in $roles.Keys) { Set-ItemProperty -Path $reg -Name $k -Value (Join-Path $dst $roles[$k]) }
$scheme = ($roles.Values | ForEach-Object { Join-Path $dst $_ }) -join ','
Set-ItemProperty -Path $reg -Name 'Naiwa' -Value $scheme
Set-ItemProperty -Path $reg -Name 'Scheme Source' -Value 1
Set-Item -Path $reg -Value 'Naiwa'

Add-Type -Namespace Win32 -Name Native -MemberDefinition '[DllImport("user32.dll")] public static extern bool SystemParametersInfo(uint uiAction, uint uiParam, IntPtr pvParam, uint fWinIni);'
[Win32.Native]::SystemParametersInfo(0x57, 0, [IntPtr]::Zero, 3) | Out-Null   # SPI_SETCURSORS

Write-Host ''
Write-Host '  奶蛙指针已应用！去桌面晃一晃鼠标看看。' -ForegroundColor Yellow
Write-Host '  想换回系统默认：右键 restore.ps1 -> 使用 PowerShell 运行' -ForegroundColor DarkGray
Write-Host ''
