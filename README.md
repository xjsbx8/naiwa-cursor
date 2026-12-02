# 奶蛙鼠标指针 / Naiwa Cursor

一套 15 种状态的鼠标指针主题，Windows / macOS 双端通用。角色是那只圆滚滚的黄色奶蛙：绿眼睛、奶油色肚皮、橄榄色小手。

A 15-state cursor theme for Windows and macOS, featuring a round yellow frog-like creature with green eyes and a cream belly.

![preview](preview.png)

## 特点 / Features

- **15 种状态**，覆盖 Windows 指针方案的全部常用角色，对应 macOS 的 Mousecape 类型
- **五档尺寸**：32 / 48 / 64 / 96 / 128 px 各出一套完整文件，安装脚本读取系统「指针大小」自动选档，不会放大发虚（`.ani` 受 Windows 解析器限制必须单尺寸，详见下面的说明）
- **原生清晰**：箭头、圆环、I 形梁、十字、手形等几何部分用代码在 16 倍画布上绘制后缩放，每一档都是原生分辨率；热点按比例精确换算
- **两个动画状态**：「后台运行」「忙碌等待」的圆环会旋转（16 帧，15 fps），`.ani` 文件
- **零依赖安装**：Windows 附带 PowerShell 脚本，写入当前用户设置，不需要管理员权限，随时可还原

## 状态表 / States

| 状态 | Windows 角色 | macOS（Mousecape 类型） | 动画 |
|---|---|---|---|
| 正常选择 | Arrow | Arrow | |
| 帮助选择 | Help | Help | |
| 后台运行 | AppStarting | Wait | 16 帧 |
| 忙碌等待 | Wait | Busy | 16 帧 |
| 精确选择 | Crosshair | Crosshair | |
| 文本选择 | IBeam | IBeam | |
| 手写输入 | NWPen | — | |
| 不可用 | No | Forbidden | |
| 垂直调整 | SizeNS | Resize N-S | |
| 水平调整 | SizeWE | Resize W-E | |
| 对角调整 ↘ | SizeNWSE | Window NW-SE | |
| 对角调整 ↙ | SizeNESW | Window NE-SW | |
| 移动 | SizeAll | Move | |
| 链接选择 | Hand | Pointing | |
| 复制备用 | — | Copy | |

## 安装 / Install

### Windows

1. 解压后进入 `dist/windows/`，右键 `install.ps1` →「使用 PowerShell 运行」。被策略拦截的话，在该目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

2. 脚本会做四件事：
   - 读 `HKCU\Control Panel\Cursors` 的 `CursorBaseSize`（系统设置的「指针大小」，默认 32），从 `sizes/` 里挑最接近的一档，把文件复制到 `%LOCALAPPDATA%\NaiwaCursor`
   - 写入 14 个角色值和 `Naiwa` 方案，注销重登后依然生效
   - 用 `SetSystemCursor` 逐个角色立即生效（13 个角色，手写笔 NWPen 没有系统光标 ID，只写注册表）
   - 最后调一次 `SystemParametersInfo(SPI_SETCURSORS)` 兜底

想要指定尺寸或只写注册表：

```powershell
.\install.ps1 -Size 48      # 强制用 48px 那一档
.\install.ps1 -NoApply      # 只写注册表，不改当前会话
```

还原：运行 `dist/windows/restore.ps1`，它同样用 `SetSystemCursor` 逐个装回系统内置光标，不依赖 `SPI_SETCURSORS`。

方式二（传统，需要管理员）：右键 `dist/windows/sizes/<尺寸>/install.inf` →「安装」，然后在「控制面板 → 鼠标 → 指针」里选 `Naiwa`。

方式三（系统设置里直接选）：把某一档的 `.cur` / `.ani` 逐个指到鼠标属性 → 指针 → 浏览，手动替换。

### macOS

需要 [Mousecape](https://mousecape.com/)（`brew install --cask mousecape`），首次打开执行菜单 Mousecape → Install Helper Tool。

1. File → New Cape，填 Name / Identifier，勾选 Retina
2. 点左下角「+」新建指针，Type 按状态表选择
3. 把 `dist/macos/<类型>/` 下的 `1x.png`、`2x.png`、`5x.png`、`10x.png` 拖进对应槽位
4. Hot Spot 填 `dist/macos/hotspots.csv` 里对应类型、对应尺寸的值
5. 动画类型（Wait、Busy）：拖入 `strip_1x.png` 等竖向雪碧图，Frames 填 16，Frame Duration 填 0.067；也可以把 `frames_1x/` 里的 16 张逐帧拖入
6. 关闭编辑窗口时保存，双击该 Cape 应用

> 没有提供 `.cape` 文件。`.cape` 是 SQLite 数据库，在拿到真实样本核对表结构之前不生成，避免产生打不开的文件。

## 自己构建 / Build

```bash
pip install pillow numpy scipy
python3 tools/build.py     # 生成 dist/
python3 tools/verify.py    # 自检，退出码 0 为通过
```

`tools/verify.py` 会独立解析生成的 `.cur` / `.ani` / `.inf` 和两个 PowerShell 脚本，校验 DIB 头、数据长度、热点换算、帧数、rate 块、每帧是否单尺寸、OCR 常量映射、占位符是否替换干净、macOS 各尺寸与动画帧差异，共 1100 余项断言。

要改构图：`tools/build.py` 顶部的 `STATES` / `HOTSPOTS` / `WIN_SIZES` / `MAC_SIZES` 控制状态表、热点与输出尺寸；每个状态的构图在对应的 `st_*` 函数里，坐标全部按 32 网格的逻辑单位书写。

要换角色：把抠好的透明底 PNG 按 `assets/sprites/<两位序号>_<姿态名>.png` 放好（`01_趴卧`、`02_仰望`、`03_合十`、`04_背包`、`06_抱笔`、`07_摊手`、`08_举臂`、`09_张臂`、`10_斜趴`、`11_伸手`、`12_抱娃`），再跑 `tools/build.py`。`tools/prep_sprites.py` 可以把白底原图批量抠成透明底（放 `assets/raw/`）。

## 实现参考 / Credits

文件格式部分没有从零发明，参考了两个开源项目：

- [ful1e5/clickgen](https://github.com/ful1e5/clickgen) —— `.cur` / `.ani` 的结构（ICONDIR + 条目 + 位图；RIFF ACON + anih + rate + LIST fram）和 `install.inf` 的注册表写法。本仓库改为 32 位 DIB 未压缩编码（与 Windows 自带指针一致，兼容性最好）。
- [alexzielenski/Mousecape](https://github.com/alexzielenski/Mousecape) —— macOS 端「类型 × 尺寸」槽位模型与竖向雪碧图动画方式。

## 两个踩过的坑 / Two real-world gotchas

这两条是在 Windows 真机安装时踩出来的，已经修掉，记在这里免得后来者重复踩：

1. **`.ani` 的每一帧只能放一张图。** 一开始想让动画指针也「自适应」，把 32/48/64/96/128 五档塞进同一个帧的 `.cur` 里，`LoadCursorFromFile` 直接返回 `err=6`（句柄无效）——Windows 的 ANI 解析器把每个 `icon` 块当成一张位图，不接受帧内多尺寸。现在每档尺寸各出一份单尺寸 `.ani`，由安装脚本挑一档。
2. **`SystemParametersInfo(SPI_SETCURSORS)` 不可靠。** 在部分机器（远程会话、某些显卡驱动环境）上它返回 `False`：注册表写进去了，指针却纹丝不动。现在改成对 13 个角色逐个 `LoadCursorFromFile` + `CopyIcon` + `SetSystemCursor`，SPI 只做最后的兜底。

## 已知限制 / Known limitations

- 已在 Windows（32px 指针、100% 缩放）真机验证过安装、切档与还原；其他缩放比例、macOS 端仍需你在自己的机器上确认一次。
- 32px 下角色只能看出轮廓，48px 及以上才看得出表情。
- 手写笔（NWPen）没有对应的系统光标 ID，`SetSystemCursor` 设不了它，只写注册表，重启后由方案生效。
- 「不可用」在圆环上加了一道斜杠（原始设计只有圆环），为了让「禁止」含义一眼可辨；不想要的话删掉 `tools/build.py` 里 `st_unavailable` 的 `slash` 部分重新构建。
- 「复制备用」在 Windows 上没有对应的系统指针角色，`copy.cur` 作为备用文件提供。

## 许可 / License

代码（`tools/`）采用 MIT 许可，见 [LICENSE](LICENSE)。

角色形象与生成的图片素材（`assets/`、`dist/`）版权归原角色权利人所有，本仓库仅作个人使用与格式参考，请勿直接商用。如果你要发布衍生作品，请先自行确认角色授权。
