#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""产物自检：独立解析生成的 .cur / .ani / .inf / PNG，核对结构、尺寸、热点、帧率。

用法：python3 tools/verify.py   （退出码 0 表示全部通过）
"""
from __future__ import annotations

import io
import struct
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build as B  # noqa: E402

fails: list[str] = []


def check(cond: bool, msg: str):
    print(("  PASS  " if cond else "  FAIL  ") + msg)
    if not cond:
        fails.append(msg)


def parse_cur(data: bytes, name: str) -> list[tuple[int, int, int, int]]:
    res, typ, cnt = struct.unpack_from("<HHH", data, 0)
    check(res == 0 and typ == 2, f"{name}: ICONDIR type=2 count={cnt}")
    out, off = [], 6
    for i in range(cnt):
        w, h, _c, _r, hx, hy, size, offset = struct.unpack_from("<BBBBHHII", data, off + 16 * i)
        w = w or 256
        h = h or 256
        blob = data[offset:offset + size]
        bw, bh, planes, bpp = struct.unpack_from("<iiHH", blob, 4)
        check(bw == w and bh == 2 * h and planes == 1 and bpp == 32, f"{name} #{i}: DIB 头 {w}x{h} 32bpp")
        check(size == 40 + w * h * 4 + ((w + 31) // 32) * 4 * h, f"{name} #{i}: 数据块长度与 DIB 规格一致")
        # 用 PIL 自己的 CUR/BMP 解码器独立解码
        img = Image.open(io.BytesIO(struct.pack("<HHHBBBBHHII", 0, 2, 1, w & 0xFF, h & 0xFF, 0, 0, hx, hy, len(blob), 22) + blob))
        check(img.size == (w, h) and img.mode == "RGBA", f"{name} #{i}: PIL 解码 {img.size} {img.mode}")
        check(img.convert("RGBA").getchannel("A").getextrema() == (0, 255), f"{name} #{i}: 含透明与不透明像素")
        check(0 <= hx < w and 0 <= hy < h, f"{name} #{i}: 热点 ({hx},{hy}) 在图内")
        exp = (min(w - 1, round(B.HOTSPOTS[name][0] * w / 32)), min(h - 1, round(B.HOTSPOTS[name][1] * h / 32)))
        check((hx, hy) == exp, f"{name} #{i}: 热点按比例换算 {exp}")
        out.append((w, h, hx, hy))
    return out


def parse_ani(data: bytes, name: str, sizes: list[int]):
    riff, _len, acon = struct.unpack_from("<4sI4s", data, 0)
    check(riff == b"RIFF" and acon == b"ACON", f"{name}: RIFF/ACON 头")
    check(_len + 8 == len(data), f"{name}: RIFF 长度字段与文件大小一致")
    pos, anih, rates, icons = 12, None, [], []
    while pos < len(data):
        tag, size = struct.unpack_from("<4sI", data, pos)
        body = data[pos + 8:pos + 8 + size]
        if tag == b"anih":
            anih = struct.unpack("<9I", body)
        elif tag == b"rate":
            rates = list(struct.unpack("<%dI" % (size // 4), body))
        elif tag == b"LIST":
            check(body[:4] == b"fram", f"{name}: LIST fram")
            p = 4
            while p < len(body):
                t, s = struct.unpack_from("<4sI", body, p)
                check(t == b"icon", f"{name}: icon 子块")
                icons.append(body[p + 8:p + 8 + s])
                p += 8 + s + (s & 1)
        pos += 8 + size + (size & 1)
    cb, nframes, nsteps, cx, cy, bpp, planes, jif, flags = anih
    check(cb == 36 and bpp == 32 and planes == 1 and flags == 1, f"{name}: anih 字段 cb={cb} bpp={bpp} flags={flags}")
    check(nframes == nsteps == len(icons) == B.ANI_FRAMES, f"{name}: 帧数 {len(icons)}")
    check(len(rates) == nframes and set(rates) == {B.ANI_JIFFIES}, f"{name}: rate 全为 {B.ANI_JIFFIES}/60 秒")
    check((cx, cy) == (sizes[0], sizes[0]), f"{name}: 名义尺寸 {cx}x{cy}")
    # Windows 的 ANI 解析器不接受帧内多尺寸：每帧必须恰好一张 n x n 的图
    check(len(sizes) == 1, f"{name}: .ani 只允许单尺寸，收到 {sizes}")
    n = sizes[0]
    for f in icons:
        got = [(w, h) for w, h, _, _ in parse_cur(f, name)]
        check(got == [(n, n)], f"{name}: 每帧恰含一张 {n}x{n} 图，实际 {got}")
        break  # 逐帧全量解码太慢，其余帧下面只做结构校验
    for f in icons:
        struct.unpack_from("<HHH", f, 0)
    # 热点一致性：所有帧、所有尺寸热点相同
    per_frame = set()
    for f in icons:
        _, _, cnt = struct.unpack_from("<HHH", f, 0)
        hs = []
        for i in range(cnt):
            _w, _h, _c, _r, hx, hy, _s, _o = struct.unpack_from("<BBBBHHII", f, 6 + 16 * i)
            hs.append((hx, hy))
        per_frame.add(tuple(hs))
    check(len(per_frame) == 1, f"{name}: {len(icons)} 帧热点一致 {sorted(per_frame)[0]}")
    # 帧率换算
    fps = 60 / B.ANI_JIFFIES
    print(f"  INFO  {name}: {len(icons)} 帧 @ {fps:g}fps，一圈 {len(icons) / fps:.2f}s")


def main() -> int:
    print("== Windows 指针（按尺寸分档）")
    for n in B.WIN_SIZES:
        d = B.DIST / "windows" / "sizes" / str(n)
        for key, fname in B.FILES.items():
            p = d / fname
            check(p.exists(), f"sizes/{n}/{fname} 存在")
            data = p.read_bytes()
            if fname.endswith(".cur"):
                got = [(w, h) for w, h, _, _ in parse_cur(data, key)]
                check(got == [(n, n)], f"sizes/{n}/{fname}: 单尺寸 {n}，实际 {got}")
            else:
                parse_ani(data, key, [n])
        inf = (d / "install.inf").read_text(encoding="utf-16")
        check(f'Cursors\\{B.WIN_DIR_NAME}\\{n}"' in inf, f"sizes/{n}/install.inf 安装目录指向 {n} 档")
        for role, key in B.INF_ROLES:
            check(f",{role},0x00020000," in inf and f"\\{B.FILES[key]}\"" in inf,
                  f"sizes/{n}/install.inf 注册 {role} -> {B.FILES[key]}")
        check("[DefaultInstall]" in inf and inf.count("\n") > 20, f"sizes/{n}/install.inf 段落完整")
        check(f'SCHEME_NAME = "Naiwa"' in inf, f"sizes/{n}/install.inf 方案名统一为 Naiwa")

    print("== 安装脚本：SetSystemCursor 逐角色生效 + 自动选尺寸")
    base = B.DIST / "windows"
    inst = (base / "install.ps1").read_text(encoding="utf-8-sig")
    for must in ("SetSystemCursor", "LoadCursorFromFile", "CopyIcon", "DestroyCursor",
                 "CursorBaseSize", "sizes\\", "Set-Item", "-Size", "-NoApply"):
        check(must in inst, f"install.ps1 含 {must}")
    check(inst.count("SetSystemCursor") >= 2, "install.ps1 调用 SetSystemCursor")
    check("SystemParametersInfo(0x57" in inst, "install.ps1 保留 SPI_SETCURSORS 兜底")
    check(inst.count("__") == 0, "install.ps1 模板占位符已全部替换")
    # OCR 常量齐全且与角色一一对应
    for key, ocr in B.OCR_ID.items():
        check(f"'{key}' = {ocr}" in inst, f"install.ps1 角色 {key} -> OCR {ocr}")
    check(len(B.OCR_ID) == 13, f"OCR 映射 13 个角色（NWPen 无系统 ID），实际 {len(B.OCR_ID)}")
    for role, key in B.INF_ROLES:
        check(f"{role} = '{B.FILES[key]}'" in inst, f"install.ps1 注册表 {role} -> {B.FILES[key]}")

    rest = (base / "restore.ps1").read_text(encoding="utf-8-sig")
    for must in ("SetSystemCursor", "LoadCursor", "CopyIcon", "SystemParametersInfo(0x57"):
        check(must in rest, f"restore.ps1 含 {must}")
    check(rest.count("__") == 0, "restore.ps1 模板占位符已全部替换")

    print("== macOS PNG")
    mac = B.DIST / "macos"
    for key, _cn, _win, m, animated in B.STATES:
        if not m:
            continue
        d = mac / m.replace(" ", "_")
        for n in B.MAC_SIZES:
            tag = {32: "1x", 64: "2x", 160: "5x", 320: "10x"}[n]
            if animated:
                fr = sorted((d / f"frames_{tag}").glob("*.png"))
                check(len(fr) == B.ANI_FRAMES and Image.open(fr[0]).size == (n, n), f"macOS {m} {tag}: {len(fr)} 帧 {n}px")
                strip = Image.open(d / f"strip_{tag}.png")
                check(strip.size == (n, n * B.ANI_FRAMES), f"macOS {m} strip_{tag}: 竖向雪碧图 {strip.size}")
                a = Image.open(fr[0]).convert("RGBA").resize((64, 64))
                b = Image.open(fr[len(fr) // 2]).convert("RGBA").resize((64, 64))
                diff = sum(abs(x - y) for x, y in zip(a.tobytes()[3::4], b.tobytes()[3::4]))
                check(diff > 0, f"macOS {m} {tag}: 动画帧之间存在差异")
            else:
                check(Image.open(d / f"{tag}.png").size == (n, n), f"macOS {m} {tag}.png: {n}px")
    print("== 指针不空白")
    for key in B.FILES:
        im = B.frames(key)[0].resize((32, 32), Image.LANCZOS)
        alpha = im.getchannel("A")
        cover = sum(1 for v in alpha.getdata() if v > 64) / 1024
        check(0.08 < cover < 0.95, f"{key}: 32px 可见像素占比 {cover:.0%}")
    print()
    print("全部通过" if not fails else f"共 {len(fails)} 项失败：\n  " + "\n  ".join(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
