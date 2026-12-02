#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""素材预处理：把带浅色底的姿态图抠成透明底，并统一裁切、命名。

思路：先找出与画面边缘连通的背景区域（白、浅灰渐变），再按「到最近背景颜色的
距离」给边缘过渡带计算 alpha，同时把混进边缘像素的背景色减掉。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "raw"
DST = ROOT / "assets" / "sprites"

def key_out(img: Image.Image) -> Image.Image:
    """抠掉浅色背景。

    奶蛙的肚皮是浅奶油色，所以不能简单地把"浅色"当背景。这里分两步：
    1. 找出确定的背景：与边缘背景色几乎相同的像素，或"又亮又几乎无彩色"的像素
       （白、浅灰渐变都算），并且必须与画面边缘连通——角色身上的白色高光不算。
    2. 边缘过渡带的 alpha 按"到最近背景颜色的距离"计算，再据此把混进去的背景色减掉。
    """
    rgb = np.asarray(img.convert("RGB")).astype(np.float64)
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg_ref = np.median(border, axis=0)
    dist = np.sqrt(((rgb - bg_ref) ** 2).sum(axis=2))
    chroma = rgb.max(axis=2) - rgb.min(axis=2)

    sure_bg = (dist < 20) | ((rgb.min(axis=2) > 200) & (chroma < 22))
    lab, n = ndimage.label(sure_bg)
    edge_labels = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    edge_labels = edge_labels[edge_labels != 0]
    bg = np.isin(lab, edge_labels)

    # 每个像素"最近的背景像素"的颜色，作为该处的局部背景色
    _, idx = ndimage.distance_transform_edt(~bg, return_indices=True)
    local_bg = rgb[idx[0], idx[1]]
    local = np.sqrt(((rgb - local_bg) ** 2).sum(axis=2))

    alpha = np.clip((local - 10) / 45.0, 0.0, 1.0)
    alpha[~ndimage.binary_dilation(bg, iterations=5)] = 1.0
    alpha[bg] = 0.0
    # 去掉零星噪点，补上被误判的小洞
    solid = alpha > 0.5
    keep = ndimage.binary_fill_holes(ndimage.binary_opening(solid, iterations=1))
    keep = ndimage.binary_dilation(keep, iterations=2)
    # 去掉贴着身体的细条状浅色"接地高光"：又细、又亮、颜色又淡的结构
    thin = keep & ~ndimage.binary_opening(keep, structure=np.ones((13, 13)))
    pale = (rgb.min(axis=2) > 185) & (chroma < 60)
    keep &= ~(ndimage.binary_dilation(thin & pale, iterations=6))
    alpha[~keep] = 0.0

    a3 = alpha[..., None]
    fg = np.where(a3 > 0.02, (rgb - (1.0 - a3) * local_bg) / np.maximum(a3, 0.02), 0.0)
    out = np.dstack([np.clip(fg, 0, 255), alpha * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def trim(img: Image.Image, pad: int = 12) -> Image.Image:
    bbox = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if not bbox:
        return img
    x0, y0, x1, y1 = bbox
    x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
    x1, y1 = min(img.width, x1 + pad), min(img.height, y1 + pad)
    return img.crop((x0, y0, x1, y1))


def main() -> int:
    DST.mkdir(parents=True, exist_ok=True)
    for f in sorted(SRC.glob("*.png")):
        img = Image.open(f)
        if img.mode == "RGB":
            img = key_out(img)
            tag = "keyed"
        else:
            img = img.convert("RGBA")
            tag = "alpha"
        img = trim(img)
        img.save(DST / f.name, optimize=True)
        print(f"{f.name:16s} {tag:6s} -> {img.size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
