# Naiwa Cursor - 安装（无需管理员权限）
# 右键 -> 使用 PowerShell 运行；若被策略拦截，在该目录执行：
#   powershell -ExecutionPolicy Bypass -File .\install.ps1
# 可选参数：
#   -Size 48    指定尺寸（32/48/64/96/128），默认按系统「指针大小」自动选择
#   -NoApply    只写注册表，不改当前会话的指针
param(
    [int]$Size = 0,
    [switch]$NoApply
)
$ErrorActionPreference = 'Stop'
$root  = $PSScriptRoot
$sizes = @(32, 48, 64, 96, 128)
$reg   = 'HKCU:\Control Panel\Cursors'

# 1) 选尺寸：读系统「指针大小」设置（CursorBaseSize，默认 32）
if ($Size -le 0) {
    $cur  = Get-ItemProperty -Path $reg -ErrorAction SilentlyContinue
    $base = 32
    if ($cur -and ($cur.PSObject.Properties.Name -contains 'CursorBaseSize') -and $cur.CursorBaseSize) {
        $base = [int]$cur.CursorBaseSize
    }
    $Size = $base
}
$pick = $sizes | Sort-Object { [math]::Abs($_ - $Size) } | Select-Object -First 1
$src  = Join-Path $root "sizes\$pick"
if (-not (Test-Path $src)) { throw "找不到尺寸目录：$src" }
Write-Host "  系统指针基准 $Size px -> 使用 $pick px 素材" -ForegroundColor DarkGray

# 2) 复制到用户目录
$dst = Join-Path $env:LOCALAPPDATA 'NaiwaCursor'
New-Item -ItemType Directory -Force -Path $dst | Out-Null
Get-ChildItem -Path $src -File |
    Where-Object { $_.Extension -in '.cur', '.ani' } |
    Copy-Item -Destination $dst -Force

# 3) 写注册表（保证注销重登后仍是这套指针）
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
$files = [ordered]@{
    'arrow' = 'arrow.cur'
    'help' = 'help.cur'
    'working' = 'working.ani'
    'wait' = 'wait.ani'
    'precision' = 'precision.cur'
    'text' = 'text.cur'
    'handwriting' = 'handwriting.cur'
    'unavailable' = 'unavailable.cur'
    'size_ns' = 'size_ns.cur'
    'size_we' = 'size_we.cur'
    'size_nwse' = 'size_nwse.cur'
    'size_nesw' = 'size_nesw.cur'
    'move' = 'move.cur'
    'link' = 'link.cur'
    'copy' = 'copy.cur'
}
foreach ($k in $roles.Keys) { Set-ItemProperty -Path $reg -Name $k -Value (Join-Path $dst $roles[$k]) }
$scheme = ($roles.Values | ForEach-Object { Join-Path $dst $_ }) -join ','
Set-ItemProperty -Path $reg -Name 'Naiwa' -Value $scheme
Set-ItemProperty -Path $reg -Name 'Scheme Source' -Value 1
Set-Item -Path $reg -Value 'Naiwa'

if ($NoApply) {
    Write-Host '  已写入注册表，注销重登后生效。' -ForegroundColor Yellow
    return
}

# 4) 逐个角色调用 SetSystemCursor 立即生效
#    SPI_SETCURSORS 在部分机器（远程会话、部分显卡驱动环境）会返回 False：
#    注册表写进去了，但指针不动。所以这里以 SetSystemCursor 为准，SPI 只做兜底。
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

$ocr = [ordered]@{
    'arrow' = 32512
    'text' = 32513
    'wait' = 32514
    'precision' = 32515
    'working' = 32650
    'help' = 32651
    'unavailable' = 32648
    'size_ns' = 32645
    'size_we' = 32644
    'size_nwse' = 32642
    'size_nesw' = 32643
    'move' = 32646
    'link' = 32649
}

$ok = 0
$fail = 0
foreach ($name in $ocr.Keys) {
    $file = Join-Path $dst $files[$name]
    $h = [Win32.Cur]::LoadCursorFromFile($file)
    if ($h -eq [IntPtr]::Zero) {
        $err = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
        Write-Host ("  [失败] {0} 加载失败 err={1}" -f $name, $err) -ForegroundColor Red
        $fail++
        continue
    }
    $copy = [Win32.Cur]::CopyIcon($h)
    [void][Win32.Cur]::DestroyCursor($h)
    # SetSystemCursor 接管句柄所有权并销毁，所以只传 copy，不要自己再 Destroy
    if ($copy -eq [IntPtr]::Zero -or -not [Win32.Cur]::SetSystemCursor($copy, [uint32]$ocr[$name])) {
        $err = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
        Write-Host ("  [失败] {0} 设置失败 err={1}" -f $name, $err) -ForegroundColor Red
        $fail++
    } else {
        $ok++
    }
}

[void][Win32.Cur]::SystemParametersInfo(0x57, 0, [IntPtr]::Zero, 3)   # SPI_SETCURSORS，兜底

Write-Host ''
if ($fail -eq 0) {
    Write-Host ("  奶蛙指针已应用（{0} 个角色，{1}px）。去桌面晃一晃鼠标看看。" -f $ok, $pick) -ForegroundColor Yellow
} else {
    Write-Host ("  已应用 {0} 个，失败 {1} 个，详见上面的报错。" -f $ok, $fail) -ForegroundColor Yellow
}
Write-Host '  手写笔（NWPen）没有系统光标 ID，只写入了注册表，重启后由方案生效。' -ForegroundColor DarkGray
Write-Host '  想换回系统默认：右键 restore.ps1 -> 使用 PowerShell 运行' -ForegroundColor DarkGray
Write-Host ''
