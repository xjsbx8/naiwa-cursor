#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""奶蛙鼠标指针 —— 构建脚本。

实现方式借鉴了三个开源项目：
  * ful1e5/clickgen  —— .cur / .ani 的文件结构（ICONDIR + PNG 帧 + RIFF ACON）
  * ful1e5/Bibata_Cursor —— Windows 的 install.inf 指针方案注册方式
  * alexzielenski/Mousecape —— macOS 端按「类型 × 尺寸」导出 PNG 帧

几何部分（箭头、光环、I 形梁、十字、手形）全部用代码在 16 倍超采样画布上绘制，
再 Lanczos 缩放到目标尺寸，所以每个尺寸都是原生清晰度，热点坐标按比例精确换算。

用法：python3 tools/build.py
"""
from __future__ import annotations

import csv
import io
import math
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
SPRITES = ROOT / "assets" / "sprites"
DIST = ROOT / "dist"

# ---------------------------------------------------------------- 设计常量
L = 32          # 逻辑画布边长（Windows 标准 32×32 网格）
SS = 16         # 每个逻辑单位的超采样像素数
PX = L * SS     # 母版画布 512×512

BROWN = (74, 46, 27, 255)        # 描边 / 光环
CREAM = (255, 244, 222, 255)     # 光环外侧的浅色勾边
WHITE = (255, 253, 248, 255)     # 箭头填充

WIN_SIZES = [32, 48, 64, 96, 128]
MAC_SIZES = [32, 64, 160, 320]   # Mousecape 的 1x / 2x / 5x / 10x
ANI_FRAMES = 16
ANI_JIFFIES = 4                  # 60/4 = 15 帧/秒

WIN_DIR_NAME = "NaiwaCursor"
SCHEME_NAME = "奶蛙"

# key: (文件名, 中文名, Windows 注册表角色, Mousecape 类型, 是否动画)
STATES = [
    ("arrow",        "正常选择",   "Arrow",        "Arrow",          False),
    ("help",         "帮助选择",   "Help",         "Help",           False),
    ("working",      "后台运行",   "AppStarting",  "Wait",           True),
    ("wait",         "忙碌等待",   "Wait",         "Busy",           True),
    ("precision",    "精确选择",   "Crosshair",    "Crosshair",      False),
    ("text",         "文本选择",   "IBeam",        "IBeam",          False),
    ("handwriting",  "手写输入",   "NWPen",        "",               False),
    ("unavailable",  "不可用",     "No",           "Forbidden",      False),
    ("size_ns",      "垂直调整",   "SizeNS",       "Resize N-S",     False),
    ("size_we",      "水平调整",   "SizeWE",       "Resize W-E",     False),
    ("size_nwse",    "对角调整 ↘", "SizeNWSE",     "Window NW-SE",   False),
    ("size_nesw",    "对角调整 ↙", "SizeNESW",     "Window NE-SW",   False),
    ("move",         "移动",       "SizeAll",      "Move",           False),
    ("link",         "链接选择",   "Hand",         "Pointing",       False),
    ("copy",         "复制备用",   "",             "Copy",           False),
]

HOTSPOTS = {  # 逻辑坐标（32 网格）
    "arrow": (0, 0), "help": (0, 0), "working": (0, 0), "wait": (16, 16),
    "precision": (9, 8), "text": (10, 16), "handwriting": (17, 30), "unavailable": (16, 16),
    "size_ns": (16, 16), "size_we": (16, 16), "size_nwse": (16, 16),
    "size_nesw": (16, 16), "move": (13, 12), "link": (6, 1), "copy": (0, 0),
}

# ------------------------------------------------------------------ 小工具
def u(*vals):
    """逻辑坐标 -> 母版像素坐标"""
    out = []
    for v in vals:
        out.append(tuple(round(x * SS) for x in v) if isinstance(v, (tuple, list)) else round(v * SS))
    return out[0] if len(out) == 1 else out


def blank() -> Image.Image:
    return Image.new("RGBA", (PX, PX), (0, 0, 0, 0))


def shape(fn) -> np.ndarray:
    m = Image.new("L", (PX, PX), 0)
    fn(ImageDraw.Draw(m))
    return np.asarray(m) > 127


def stamp(cv: Image.Image, mask: np.ndarray, fill, outline=None, ow: float = 0.0) -> Image.Image:
    """把形状盖到画布上：先向外扩 ow 的描边，再填内部颜色。"""
    a = np.zeros(mask.shape + (4,), np.uint8)
    if outline is not None and ow > 0:
        dist = ndimage.distance_transform_edt(~mask)
        a[dist <= ow * SS] = outline
    a[mask] = fill
    return Image.alpha_composite(cv, Image.fromarray(a, "RGBA"))


def line(d, p0, p1, w):
    (x0, y0), (x1, y1), ww = u(p0, p1, w)
    d.line([(x0, y0), (x1, y1)], fill=255, width=ww)


def poly(d, pts):
    d.polygon([tuple(p) for p in u(*pts)], fill=255)


def ellipse(d, c, r):
    (cx, cy), rr = u(c, r)
    d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=255)


def ring(cv, c, r_out, stroke, phase=0.0, sweep=300.0, edge=0.0):
    """深棕色圆环（带一个缺口），phase 为缺口旋转相位。"""
    x0, y0 = u((c[0] - r_out, c[1] - r_out))
    x1, y1 = u((c[0] + r_out, c[1] + r_out))
    box = (x0, y0, x1, y1)
    start = -90 + phase * 360.0

    def arc(extra):
        return lambda dd: dd.arc(box, start, start + sweep, fill=255, width=round((stroke + extra) * SS))

    if edge > 0:
        cv = stamp(cv, shape(arc(2 * edge)), CREAM)
    return stamp(cv, shape(arc(0)), BROWN)


def sprite(name: str) -> Image.Image:
    matches = sorted(SPRITES.glob(f"*_{name}.png"))
    if not matches:
        raise FileNotFoundError(f"找不到素材：{name}")
    return Image.open(matches[0]).convert("RGBA")


def fit(img: Image.Image, width=None, height=None, flip=None) -> tuple[Image.Image, float]:
    """按宽或高等比缩放素材，返回 (素材, 每母版像素对应的逻辑长度)。"""
    if flip:
        img = img.transpose(flip)
    if width is not None:
        s = width * SS / img.width
    else:
        s = height * SS / img.height
    size = (max(1, round(img.width * s)), max(1, round(img.height * s)))
    return img.resize(size, Image.LANCZOS), s


def put(cv: Image.Image, img: Image.Image, box_lt=None, center=None, anchor=None):
    """把素材贴到画布：box_lt=(左上x, 左上y) 或 center=(cx, cy)；
    anchor=(素材像素x, 素材像素y, 逻辑x, 逻辑y) 指定素材上的点对准的逻辑坐标。"""
    if anchor is not None:
        ax, ay, lx, ly = anchor
        x, y = lx * SS - ax, ly * SS - ay
    else:
        if center is not None:
            x = center[0] * SS - img.width / 2
            y = center[1] * SS - img.height / 2
        else:
            x, y = box_lt[0] * SS, box_lt[1] * SS
    layer = Image.new("RGBA", cv.size, (0, 0, 0, 0))
    layer.paste(img, (round(x), round(y)))
    return Image.alpha_composite(cv, layer)


def dark_part(img: Image.Image) -> tuple[np.ndarray, tuple[float, float, float]]:
    """提取素材里的深棕色道具（柱子 / 铅笔）的连通区域与颜色。"""
    a = np.asarray(img).astype(int)
    m = a[..., 3] > 128
    m &= a[..., :3].max(axis=2) < 115
    lab, n = ndimage.label(m)
    if n == 0:
        raise RuntimeError("未找到深色道具")
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    m = lab == (int(np.argmax(sizes)) + 1)
    color = tuple(int(v) for v in np.median(a[m][:, :3], axis=0)) + (255,)
    return m, color


# --------------------------------------------------------------- 基础形状
ARROW_PTS = [(0, 0), (0, 21.5), (5.2, 17.0), (8.9, 26.4), (12.6, 24.9), (9.0, 15.8), (15.8, 15.8)]


def draw_arrow(cv):
    return stamp(cv, shape(lambda d: poly(d, ARROW_PTS)), WHITE, BROWN, 0.9)


def double_arrow(cv, p0, p1, head_w=9.5, head_l=6.2, shaft=2.4, ow=0.8):
    (x0, y0), (x1, y1) = p0, p1
    dx, dy = x1 - x0, y1 - y0
    ln = math.hypot(dx, dy)
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    hw = head_w / 2

    def build(d):
        line(d, p0, p1, shaft)
        poly(d, [(x0, y0), (x0 + ux * head_l + nx * hw, y0 + uy * head_l + ny * hw),
                 (x0 + ux * head_l - nx * hw, y0 + uy * head_l - ny * hw)])
        poly(d, [(x1, y1), (x1 - ux * head_l + nx * hw, y1 - uy * head_l + ny * hw),
                 (x1 - ux * head_l - nx * hw, y1 - uy * head_l - ny * hw)])

    return stamp(cv, shape(build), WHITE, BROWN, ow)


def hand_mask(tip):
    """白色手套手形指针：食指伸出，其余握拳。tip 为指尖逻辑坐标。"""
    tx, ty = tip

    def build(d):
        # 食指
        (a, b), (c, e), r = u((tx - 1.8, ty), (tx + 1.8, ty + 12.5), 1.8)
        d.rounded_rectangle([a, b, c, e], radius=r, fill=255)
        # 掌心 + 三根握起的指节 + 手腕
        poly(d, u(*[
            (tx + 1.0, ty + 9.6), (tx + 3.6, ty + 9.0), (tx + 6.2, ty + 9.8), (tx + 8.6, ty + 11.6),
            (tx + 10.2, ty + 14.4), (tx + 10.0, ty + 17.6), (tx + 7.2, ty + 20.4), (tx + 8.6, ty + 25.2),
            (tx + 4.6, ty + 25.8), (tx + 3.0, ty + 20.6), (tx - 0.8, ty + 19.4), (tx - 1.8, ty + 16.0),
            (tx - 1.8, ty + 11.0),
        ]))
        for cx, cy in [(tx + 3.7, ty + 10.4), (tx + 6.2, ty + 11.1), (tx + 8.5, ty + 12.7)]:
            ellipse(d, (cx, cy), 1.75)
        # 拇指：从掌心左侧斜向上，与食指根部融合
        line(d, (tx - 0.2, ty + 15.0), (tx - 1.6, ty + 9.8), 3.0)
        ellipse(d, (tx - 1.6, ty + 9.8), 1.5)

    m = shape(build)
    m = ndimage.binary_closing(m, iterations=round(0.35 * SS))
    return m


# ---------------------------------------------------------------- 各状态
def base_arrow_with(cv, char, width, lt):
    cv = draw_arrow(cv)
    img, _ = fit(char, width=width)
    return put(cv, img, box_lt=lt)


def st_arrow(ph=0.0):
    return base_arrow_with(blank(), sprite("趴卧"), 21.0, (9.5, 7.4))


def st_help(ph=0.0):
    cv = draw_arrow(blank())
    font = ImageFont.load_default(size=round(13.5 * SS))

    def q(d):
        d.text(u((25.2, 8.6)), "?", font=font, fill=255, anchor="mm", stroke_width=0)

    cv = stamp(cv, shape(q), WHITE, BROWN, 0.45)
    img, _ = fit(sprite("仰望"), height=14.8)
    return put(cv, img, box_lt=(17.4, 17.0))


def st_working(ph=0.0):
    cv = draw_arrow(blank())
    cv = ring(cv, (25.4, 6.6), 5.6, 1.8, phase=ph, edge=0.35)
    img, _ = fit(sprite("背包"), width=6.2)
    cv = put(cv, img, center=(25.4, 7.0))
    img, _ = fit(sprite("趴卧"), width=14.6)
    return put(cv, img, box_lt=(9.0, 11.2))


def st_wait(ph=0.0):
    cv = ring(blank(), (16, 16), 15.5, 3.1, phase=ph, edge=0.45)
    img, _ = fit(sprite("合十"), height=23.0)
    return put(cv, img, center=(16, 15.6))


def st_precision(ph=0.0):
    cx, cy, half, w = HOTSPOTS["precision"][0], HOTSPOTS["precision"][1], 6.8, 1.5

    def cross(d):
        line(d, (cx - half, cy), (cx + half, cy), w)
        line(d, (cx, cy - half), (cx, cy + half), w)

    cv = stamp(blank(), shape(cross), WHITE, BROWN, 0.7)
    img, _ = fit(sprite("趴卧"), width=14.0)
    return put(cv, img, box_lt=(17.4, 18.0))


def st_text(ph=0.0):
    """I 形梁用代码画（任意尺寸都锐利），角色站在梁旁。"""
    lx = float(HOTSPOTS["text"][0])

    def ibeam(d):
        (x0, y0), (x1, y1), r = u((lx - 0.75, 1.6), (lx + 0.75, 30.4), 0.75)
        d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=255)
        (x0, y0), (x1, y1), r = u((lx - 3.4, 1.4), (lx + 3.4, 2.9), 0.75)
        d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=255)
        (x0, y0), (x1, y1), r = u((lx - 3.4, 29.1), (lx + 3.4, 30.6), 0.75)
        d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=255)

    cv = stamp(blank(), shape(ibeam), BROWN, CREAM, 0.5)
    img, _ = fit(sprite("背包"), height=22.0)
    return put(cv, img, box_lt=(11.0, 9.0))


def st_handwriting(ph=0.0):
    """素材水平镜像后：笔尖在左下、角色在右上。热点即笔尖。"""
    img, _ = fit(sprite("抱笔"), width=25.0, flip=Image.FLIP_LEFT_RIGHT)
    return put(blank(), img, box_lt=(0.4, 15.6))


def st_unavailable(ph=0.0):
    cv = ring(blank(), (16, 16), 15.6, 2.7, phase=0.0, sweep=360.0, edge=0.45)

    def slash(d):
        line(d, (6.2, 6.2), (25.8, 25.8), 2.7)

    cv = stamp(cv, shape(slash), BROWN)
    img, _ = fit(sprite("摊手"), width=22.6)
    return put(cv, img, center=(16, 16.2))


def st_size_ns(ph=0.0):
    cv = double_arrow(blank(), (16, 2.0), (16, 30.0))
    img, _ = fit(sprite("举臂"), height=20.4)
    return put(cv, img, center=(16, 16.0))


def st_size_we(ph=0.0):
    cv = double_arrow(blank(), (2.0, 16), (30.0, 16))
    img, _ = fit(sprite("张臂"), width=19.6)
    return put(cv, img, center=(16, 16.3))


def st_size_nwse(ph=0.0):
    # 与参考图一致：箭头压在角色上方；角色沿箭头方向偏一点，避免箭头穿过脸
    img, _ = fit(sprite("斜趴"), width=23.5)
    cv = put(blank(), img, box_lt=(8.4, 1.2))
    return double_arrow(cv, (2.6, 2.6), (29.4, 29.4), head_w=9.0, head_l=6.0, shaft=2.3)


def st_size_nesw(ph=0.0):
    img, _ = fit(sprite("斜趴"), width=23.5, flip=Image.FLIP_LEFT_RIGHT)
    cv = put(blank(), img, box_lt=(0.1, 1.2))
    return double_arrow(cv, (29.4, 2.6), (2.6, 29.4), head_w=9.0, head_l=6.0, shaft=2.3)


def st_move(ph=0.0):
    """四向箭头合成一个整体形状后一次性描边，避免中心描边相互交叠。"""
    cx, cy = 13.0, 12.0
    hw, hl, shaft, ext = 4.1, 5.2, 2.2, 10.4

    def head(d, tip, ux, uy):
        nx, ny = -uy, ux
        bx, by = tip[0] + ux * hl, tip[1] + uy * hl   # (ux, uy) 指向中心
        poly(d, [tip, (bx + nx * hw, by + ny * hw), (bx - nx * hw, by - ny * hw)])

    def build(d):
        line(d, (cx, cy - ext + hl * 0.7), (cx, cy + ext - hl * 0.7), shaft)
        line(d, (cx - ext + hl * 0.7, cy), (cx + ext - hl * 0.7, cy), shaft)
        head(d, (cx, cy - ext), 0, 1)
        head(d, (cx, cy + ext), 0, -1)
        head(d, (cx - ext, cy), 1, 0)
        head(d, (cx + ext, cy), -1, 0)

    cv = stamp(blank(), shape(build), WHITE, BROWN, 0.75)
    img, _ = fit(sprite("趴卧"), width=13.2)
    return put(cv, img, box_lt=(18.0, 18.4))


def st_link(ph=0.0):
    tx, ty = HOTSPOTS["link"]
    cv = blank()
    img, _ = fit(sprite("伸手"), height=19.8)
    cv = put(cv, img, box_lt=(12.4, 11.2))
    cv = stamp(cv, hand_mask((tx, ty)), WHITE, BROWN, 0.75)
    # 握拳指节的分割线
    d = ImageDraw.Draw(cv)
    for (x0, y0), (x1, y1) in [((tx + 4.9, ty + 9.9), (tx + 4.7, ty + 13.0)),
                               ((tx + 7.3, ty + 10.9), (tx + 7.3, ty + 14.3)),
                               ((tx + 9.4, ty + 13.0), (tx + 9.1, ty + 16.6)),
                               ((tx + 0.4, ty + 10.2), (tx + 0.7, ty + 14.2))]:
        (X0, Y0), (X1, Y1) = u((x0, y0), (x1, y1))
        d.line([(X0, Y0), (X1, Y1)], fill=BROWN, width=round(0.55 * SS))
    return cv


def st_copy(ph=0.0):
    cv = draw_arrow(blank())
    cx, cy, half, w = 24.0, 6.8, 3.9, 1.8

    def plus(d):
        line(d, (cx - half, cy), (cx + half, cy), w)
        line(d, (cx, cy - half), (cx, cy + half), w)

    cv = stamp(cv, shape(plus), WHITE, BROWN, 0.6)
    img, _ = fit(sprite("抱娃"), height=19.2)
    return put(cv, img, box_lt=(12.6, 11.8))


RENDER = {
    "arrow": st_arrow, "help": st_help, "working": st_working, "wait": st_wait,
    "precision": st_precision, "text": st_text, "handwriting": st_handwriting,
    "unavailable": st_unavailable, "size_ns": st_size_ns, "size_we": st_size_we,
    "size_nwse": st_size_nwse, "size_nesw": st_size_nesw, "move": st_move,
    "link": st_link, "copy": st_copy,
}


def frames(key: str) -> list[Image.Image]:
    """返回母版（512px）帧序列。"""
    if STATES[[s[0] for s in STATES].index(key)][4]:
        return [RENDER[key](i / ANI_FRAMES) for i in range(ANI_FRAMES)]
    return [RENDER[key]()]


# ============================================================ Windows 封装
# .cur  = ICONDIR(type=2) + ICONDIRENTRY[]（含热点）+ 每张图的 32bpp DIB 位图
# .ani  = RIFF ACON { anih, rate, LIST fram { icon(.cur) ... } }
# 结构参考 ful1e5/clickgen 的 writer/windows.py；区别在于这里的每个 .cur
# 可以带多个尺寸，Windows 会按当前指针大小自动挑最合适的一张。
ICON_DIR = struct.Struct("<HHH")            # reserved, type, count
ICON_DIR_ENTRY = struct.Struct("<BBBBHHII")  # w, h, colors, reserved, hotX, hotY, size, offset
RIFF_HEADER = struct.Struct("<4sI4s")
CHUNK_HEADER = struct.Struct("<4sI")
ANIH = struct.Struct("<9I")                 # size, frames, steps, cx, cy, bpp, planes, rate, flags


BITMAPINFOHEADER = struct.Struct("<IiiHHIIiiII")


def dib_blob(img: Image.Image) -> bytes:
    """光标图像体：32 位自上而下预乘无关的 BGRA 位图（行序自下而上）+ 1bpp AND 掩码。

    这是 Windows 自带指针（aero_*.cur/.ani）使用的编码方式，兼容性最好；
    PNG 压缩帧虽然体积小，但属于 Vista 之后的可选扩展，部分读取器不支持。
    """
    w, h = img.size
    a = np.asarray(img.convert("RGBA"), dtype=np.uint8)
    bgra = a[..., [2, 1, 0, 3]]
    xor = np.ascontiguousarray(bgra[::-1]).tobytes()
    and_stride = ((w + 31) // 32) * 4
    and_rows = np.zeros((h, and_stride), dtype=np.uint8)
    transparent = a[..., 3] == 0
    for y in range(h):
        row = np.packbits(transparent[y], bitorder="big")
        and_rows[h - 1 - y, :row.size] = row
    header = BITMAPINFOHEADER.pack(40, w, 2 * h, 1, 32, 0, len(xor) + and_stride * h, 0, 0, 0, 0)
    return header + xor + and_rows.tobytes()


def scaled(master: Image.Image, n: int, hot: tuple[int, int]) -> tuple[Image.Image, int, int]:
    img = master if n == PX else master.resize((n, n), Image.LANCZOS)
    return img, min(n - 1, round(hot[0] * n / L)), min(n - 1, round(hot[1] * n / L))


def cur_bytes(items: list[tuple[Image.Image, int, int]]) -> bytes:
    blobs = [dib_blob(im) for im, _, _ in items]
    offset = ICON_DIR.size + ICON_DIR_ENTRY.size * len(items)
    out = [ICON_DIR.pack(0, 2, len(items))]
    for (im, hx, hy), blob in zip(items, blobs):
        w, h = im.size
        out.append(ICON_DIR_ENTRY.pack(0 if w >= 256 else w, 0 if h >= 256 else h, 0, 0, hx, hy, len(blob), offset))
        offset += len(blob)
    for blob in blobs:
        out.append(blob)
    return b"".join(out)


def riff_chunk(tag: bytes, data: bytes) -> bytes:
    return CHUNK_HEADER.pack(tag, len(data)) + data + (b"\0" if len(data) & 1 else b"")


def riff_list(kind: bytes, data: bytes) -> bytes:
    return riff_chunk(b"LIST", kind + data)


def ani_bytes(frames: list[bytes], n: int) -> bytes:
    """单个 .ani 里的每一帧只允许一张图。

    Windows 的 ANI 解析器把每个 icon 块当作一张位图：把多尺寸 .cur 塞进帧里，
    LoadCursorFromFile 会返回 err=6（句柄无效）。所以动画指针必须单尺寸，
    不同尺寸各出一份文件，由安装脚本按系统指针大小挑一份。
    """
    ani_header = ANIH.pack(ANIH.size, len(frames), len(frames), n, n, 32, 1, ANI_JIFFIES, 1)
    rate = struct.pack("<%dI" % len(frames), *([ANI_JIFFIES] * len(frames)))
    icons = b"".join(riff_chunk(b"icon", f) for f in frames)
    body = riff_chunk(b"anih", ani_header) + riff_chunk(b"rate", rate) + riff_list(b"fram", icons)
    return RIFF_HEADER.pack(b"RIFF", len(body) + 4, b"ACON") + body


def build_windows_state(key: str, n: int) -> tuple[str, bytes]:
    """生成单尺寸的一份指针：静态 -> .cur（一张图），动画 -> .ani（每帧一张图）。"""
    hot = HOTSPOTS[key]
    seq = [scaled(m, n, hot) for m in frames(key)]
    if len(seq) == 1:
        return key + ".cur", cur_bytes(seq)
    return key + ".ani", ani_bytes([cur_bytes([fr]) for fr in seq], n)


INF_ROLES = [  # 注册表值名, 文件名 —— 顺序即「指针方案」字符串的顺序
    ("Arrow", "arrow"), ("Help", "help"), ("AppStarting", "working"), ("Wait", "wait"),
    ("Crosshair", "precision"), ("IBeam", "text"), ("NWPen", "handwriting"), ("No", "unavailable"),
    ("SizeNS", "size_ns"), ("SizeWE", "size_we"), ("SizeNWSE", "size_nwse"), ("SizeNESW", "size_nesw"),
    ("SizeAll", "move"), ("Hand", "link"),
]
FILES = {s[0]: s[0] + (".ani" if s[4] else ".cur") for s in STATES}

# 每个文件对应的 SetSystemCursor 系统光标 ID（OCR_*）。NWPen 没有对应 ID，只能写注册表。
OCR_ID = {
    "arrow": 32512, "text": 32513, "wait": 32514, "precision": 32515,
    "working": 32650, "help": 32651, "unavailable": 32648,
    "size_ns": 32645, "size_we": 32644, "size_nwse": 32642, "size_nesw": 32643,
    "move": 32646, "link": 32649,
}


def scheme_name(n: int) -> str:
    # 各尺寸共用同一个方案名，换尺寸重装时覆盖，不会在方案列表里堆一堆条目
    return "Naiwa"


def inf_text(n: int) -> str:
    cur_dir = f"Cursors\\{WIN_DIR_NAME}\\{n}"
    wreg = "\n".join(
        f'HKCU,"Control Panel\\Cursors",{role},0x00020000,"%10%\\%CUR_DIR%\\{FILES[k]}"'
        for role, k in INF_ROLES)
    scheme = ",".join(f"%10%\\%CUR_DIR%\\{FILES[k]}" for _, k in INF_ROLES)
    names = "\n".join(FILES[k] for k in FILES)
    return f"""; Naiwa Cursor {n}px
[Version]
signature="$CHICAGO$"

[DefaultInstall]
CopyFiles = Scheme.Cur
AddReg    = Scheme.Reg,Wreg

[DestinationDirs]
Scheme.Cur = 10,"%CUR_DIR%"

[Scheme.Reg]
HKCU,"Control Panel\\Cursors\\Schemes","%SCHEME_NAME%",,"{scheme}"

[Wreg]
HKCU,"Control Panel\\Cursors",,0x00020000,"%SCHEME_NAME%"
{wreg}

[Scheme.Cur]
{names}

[Strings]
CUR_DIR     = "{cur_dir}"
SCHEME_NAME = "{scheme_name(n)}"
"""


NATIVE = r"""Add-Type -Namespace Win32 -Name Cur -MemberDefinition @'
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
'@"""

PS_APPLY = r"""# Naiwa Cursor - 安装（无需管理员权限）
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
__ROLES__
}
$files = [ordered]@{
__FILES__
}
foreach ($k in $roles.Keys) { Set-ItemProperty -Path $reg -Name $k -Value (Join-Path $dst $roles[$k]) }
$scheme = ($roles.Values | ForEach-Object { Join-Path $dst $_ }) -join ','
Set-ItemProperty -Path $reg -Name '__SCHEME__' -Value $scheme
Set-ItemProperty -Path $reg -Name 'Scheme Source' -Value 1
Set-Item -Path $reg -Value '__SCHEME__'

if ($NoApply) {
    Write-Host '  已写入注册表，注销重登后生效。' -ForegroundColor Yellow
    return
}

# 4) 逐个角色调用 SetSystemCursor 立即生效
#    SPI_SETCURSORS 在部分机器（远程会话、部分显卡驱动环境）会返回 False：
#    注册表写进去了，但指针不动。所以这里以 SetSystemCursor 为准，SPI 只做兜底。
__NATIVE__

$ocr = [ordered]@{
__OCR__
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
"""

PS_RESTORE = r"""# Naiwa Cursor - 还原为 Windows 默认指针
$ErrorActionPreference = 'Stop'
$reg = 'HKCU:\Control Panel\Cursors'
$roleNames = '__ROLE_NAMES__' -split ','
foreach ($k in $roleNames) { Set-ItemProperty -Path $reg -Name $k -Value '' }
Set-ItemProperty -Path $reg -Name 'Scheme Source' -Value 0
Set-Item -Path $reg -Value ''

__NATIVE__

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
"""


def write_ps(path: Path, text: str):
    path.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))


def export_windows() -> None:
    base = DIST / "windows"
    # 每档尺寸一个独立目录：.cur 单图、.ani 每帧单图，都是 Windows 能直接加载的形态
    for n in WIN_SIZES:
        d = base / "sizes" / str(n)
        d.mkdir(parents=True, exist_ok=True)
        for key in FILES:
            name, blob = build_windows_state(key, n)
            (d / name).write_bytes(blob)
        (d / "install.inf").write_text(inf_text(n), encoding="utf-16")

    roles = "\n".join(f"    {role} = '{FILES[k]}'" for role, k in INF_ROLES)
    files = "\n".join(f"    '{k}' = '{FILES[k]}'" for k in FILES)
    ocr = "\n".join(f"    '{k}' = {v}" for k, v in OCR_ID.items())
    role_names = ",".join(r for r, _ in INF_ROLES)
    write_ps(base / "install.ps1",
             PS_APPLY.replace("__ROLES__", roles)
                     .replace("__FILES__", files)
                     .replace("__OCR__", ocr)
                     .replace("__NATIVE__", NATIVE)
                     .replace("__SCHEME__", "Naiwa"))
    write_ps(base / "restore.ps1",
             PS_RESTORE.replace("__NATIVE__", NATIVE).replace("__ROLE_NAMES__", role_names))


def export_macos() -> None:
    base = DIST / "macos"
    rows = [("type", "file", "size_px", "frames", "frame_duration_s", "hotspot_x", "hotspot_y")]
    for key, cn, _, mac, animated in STATES:
        if not mac:
            continue
        d = base / mac.replace(" ", "_")
        d.mkdir(parents=True, exist_ok=True)
        hot = HOTSPOTS[key]
        seq = frames(key)
        for n in MAC_SIZES:
            tag = {32: "1x", 64: "2x", 160: "5x", 320: "10x"}[n]
            hs = [scaled(m, n, hot) for m in seq]
            hx, hy = hs[0][1], hs[0][2]
            if animated:
                fd = d / f"frames_{tag}"
                fd.mkdir(exist_ok=True)
                for i, (im, _, _) in enumerate(hs):
                    im.save(fd / f"{i:02d}.png", optimize=True)
                strip = Image.new("RGBA", (n, n * len(hs)), (0, 0, 0, 0))
                for i, (im, _, _) in enumerate(hs):
                    strip.paste(im, (0, n * i))
                strip.save(d / f"strip_{tag}.png", optimize=True)
                rows.append((mac, f"strip_{tag}.png / frames_{tag}/", n, len(hs), ANI_JIFFIES / 60, hx, hy))
            else:
                im = hs[0][0]
                im.save(d / f"{tag}.png", optimize=True)
                rows.append((mac, f"{tag}.png", n, 1, 0, hx, hy))
    with open(base / "hotspots.csv", "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows(rows)


# ================================================================ 预览图
def export_preview() -> None:
    """15 个状态的总览图（纯图形，不带任何文字）。"""
    cols, cw, ch, pad, top = 5, 290, 300, 28, 60
    W = pad * 2 + cols * cw
    H = top + pad + 3 * ch + pad
    img = Image.new("RGB", (W, H), (255, 244, 224))
    d = ImageDraw.Draw(img)
    for i, (key, *_rest) in enumerate(STATES):
        x = pad + (i % cols) * cw
        y = top + (i // cols) * ch
        d.rounded_rectangle([x + 10, y + 10, x + cw - 10, y + ch - 10], radius=26, fill=(255, 253, 248),
                            outline=(244, 226, 190), width=2)
        m = frames(key)[0]
        big = m.resize((192, 192), Image.LANCZOS)
        img.paste(big, (x + (cw - 192) // 2, y + 46), big)
        for j, n in enumerate([32, 48, 64]):
            s = m.resize((n, n), Image.LANCZOS)
            img.paste(s, (x + cw // 2 - 92 + j * 64, y + ch - 80 - (n - 32) // 2), s)
    DIST.mkdir(parents=True, exist_ok=True)
    img.save(DIST / "preview.png", optimize=True)


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    export_windows()
    export_macos()
    export_preview()
    print("构建完成 ->", DIST)
    return 0


if __name__ == "__main__":
    import shutil  # noqa: E402

    sys.exit(main())
