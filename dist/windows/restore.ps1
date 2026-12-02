# Naiwa Cursor - 还原为 Windows 默认指针
$ErrorActionPreference = 'Stop'
$reg = 'HKCU:\Control Panel\Cursors'
$roleNames = 'Arrow,Help,AppStarting,Wait,Crosshair,IBeam,NWPen,No,SizeNS,SizeWE,SizeNWSE,SizeNESW,SizeAll,Hand' -split ','
foreach ($k in $roleNames) { Set-ItemProperty -Path $reg -Name $k -Value '' }
Set-ItemProperty -Path $reg -Name 'Scheme Source' -Value 0
Set-Item -Path $reg -Value ''

Add-Type -Namespace Win32 -Name Cur -MemberDefinition @'
[DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
public static extern IntPtr LoadCursorFromFile(string lpFileName);
[DllImport("user32.dll", SetLastError = true)]
public static extern IntPtr LoadCursor(IntPtr hInstance, IntPtr lpCursorName);
[DllImport("user32.dll", SetLastError = true)]
public static extern IntPtr CopyIcon(IntPtr hIcon);
[DllImport("user32.dll", SetLastError = true)]
public static extern bool DestroyCursor(IntPtr hCursor);
[DllImport("user32.dll", SetLastError = true)]
public static extern bool SetSystemCursor(IntPtr hcur, uint id);
[DllImport("user32.dll", SetLastError = true)]
public static extern bool SystemParametersInfo(uint uiAction, uint uiParam, IntPtr pvParam, uint fWinIni);
'@

# 用系统内置光标逐个还原（SPI_SETCURSORS 在部分机器上无效，不能只靠它）
$defaults = [ordered]@{
    32512 = 'Arrow'; 32513 = 'IBeam'; 32514 = 'Wait'; 32515 = 'Crosshair'
    32650 = 'AppStarting'; 32651 = 'Help'; 32648 = 'No'; 32649 = 'Hand'
    32645 = 'SizeNS'; 32644 = 'SizeWE'; 32642 = 'SizeNWSE'; 32643 = 'SizeNESW'; 32646 = 'SizeAll'
}
$ok = 0
foreach ($id in $defaults.Keys) {
    $h = [Win32.Cur]::LoadCursor([IntPtr]::Zero, [IntPtr][int]$id)
    if ($h -eq [IntPtr]::Zero) { continue }
    $copy = [Win32.Cur]::CopyIcon($h)
    if ($copy -ne [IntPtr]::Zero -and [Win32.Cur]::SetSystemCursor($copy, [uint32]$id)) { $ok++ }
}
[void][Win32.Cur]::SystemParametersInfo(0x57, 0, [IntPtr]::Zero, 3)
Write-Host ("  已还原 {0} 个系统指针。方案列表里仍保留 Naiwa，可随时切回。" -f $ok) -ForegroundColor Yellow
