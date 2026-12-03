# -*- coding: utf-8 -*-
"""纯图像处理：裁白边、找切点、分段拼接。

这一层只依赖 PIL，不 import 项目内任何其他模块，可以单独测试和复用。
调用方（本地 HTML 截图、网页截图）只通过这些公开函数操作像素，
不自己碰 PIL。
"""
from __future__ import annotations

from pathlib import Path


def page_bbox(png_path, bg=None):
    """返回 (宽, 高, 内容包围盒)；bg 不传则取最后一行像素当背景色"""
    from PIL import Image, ImageChops

    Image.MAX_IMAGE_PIXELS = None  # 自己生成的超长图，关掉解压炸弹限制
    im = Image.open(png_path).convert("RGB")
    w, h = im.size
    if bg is None:
        bg = im.getpixel((w // 2, h - 5))
    diff = ImageChops.difference(im, Image.new("RGB", im.size, bg))
    return w, h, diff.getbbox()


def _row_blank(im, y, bg):
    """判断第 y 行是否整行都是背景色"""
    w = im.width
    return im.crop((0, y, w, y + 1)).tobytes() == bytes(bg) * w


def find_cut_row(im, bg, start_y, min_y):
    """从 start_y 往上找第一行纯背景，当分段切点用，避免把文字行切成两半"""
    for y in range(start_y, min_y, -1):
        if _row_blank(im, y, bg):
            return y
    return start_y


def crop_png(png_path, bottom_margin):
    """裁掉截图底部多余空白"""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    w, h, bbox = page_bbox(png_path)
    if not bbox:
        return
    bottom = min(h, bbox[3] + bottom_margin)
    Image.open(png_path).convert("RGB").crop((0, 0, w, bottom)).save(png_path)


def _row_is_bg(px, y, w, bg, tol=6, left_ratio=0.05, right_ratio=0.95):
    """第 y 行是否整行都是背景色（只看中间 90%，避开截图边线）"""
    left = int(w * left_ratio)
    right = int(w * right_ratio)
    for x in range(left, right, 4):
        p = px[x, y]
        if (abs(p[0] - bg[0]) > tol or abs(p[1] - bg[1]) > tol
                or abs(p[2] - bg[2]) > tol):
            return False
    return True


def _find_blank_top(im, from_y, to_y, bg):
    """在 [from_y, to_y) 里从上往下找第一整行背景色，用作拼接切点"""
    px = im.load()
    w = im.width
    for y in range(max(0, from_y), min(im.height, to_y)):
        if _row_is_bg(px, y, w, bg):
            return y
    return max(0, from_y)


def _find_last_content_row(im, bg):
    """从下往上找最后一行有内容的行（忽略贴底的孤立页脚小字）"""
    px = im.load()
    w, h = im.size
    y = h - 1
    while y >= 0:
        if not _row_is_bg(px, y, w, bg):
            end = y
            while y >= 0 and not _row_is_bg(px, y, w, bg):
                y -= 1
            height = end - y
            if height < 60:
                gap = y
                while y >= 0 and _row_is_bg(px, y, w, bg):
                    y -= 1
                if gap - y > 120:   # 上方隔了大段空白 → 孤立页脚
                    continue
            return end
        y -= 1
    return h - 1


def trim_bottom(canvas, bg=(255, 255, 255), pad=24):
    """裁掉图片底部空白，返回裁好的图像（原地不修改入参）"""
    bottom = _find_last_content_row(canvas, bg) + pad
    return canvas.crop((0, 0, canvas.width, min(canvas.height, bottom)))


def count_content_rows(path, bg=(255, 255, 255), tol=6):
    """数这张图有多少行「不是纯背景」，用来判断网页是不是空壳。

    限流时 ChatGPT 返回的是「DOM 里有文字、页面却基本空白」的壳，
    这种图裁完只剩顶部一行提示，行数极少；正常页面动辄几千行。
    """
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as im:
        im = im.convert("RGB")
        scale = 8
        im = im.resize((max(1, im.width // scale), max(1, im.height // scale)))
        px = im.load()
        w, h = im.size
        rows = 0
        for y in range(h):
            for x in range(0, w, 2):
                p = px[x, y]
                if (abs(p[0] - bg[0]) > tol or abs(p[1] - bg[1]) > tol
                        or abs(p[2] - bg[2]) > tol):
                    rows += 1
                    break
    return rows * scale


def _find_blank_bottom(im, from_y, to_y, bg):
    """在 [to_y, from_y] 里从下往上找第一整行背景色（按真实重叠量裁剪时用）"""
    px = im.load()
    w = im.width
    y = min(from_y, im.height - 1)
    while y > max(0, to_y):
        if _row_is_bg(px, y, w, bg):
            return y
        y -= 1
    return max(0, to_y)


def stitch_parts(parts, overlap_px, bg=(255, 255, 255), offsets=None):
    """把多张分段截图纵向拼成一张。

    相邻两段故意留 overlap 重叠；拼接时后一段从重叠区里的第一行空白开始，
    这样切点落在段落间隙，不会把半行字切掉。

    offsets 给出每段对应的页面滚动位置（物理像素）时按**真实重叠量**裁剪：
    最后一段滚到底会被浏览器夹住，与上一段重叠远大于 overlap，只按固定
    overlap 裁就会把同一屏内容重复拼进去。
    """
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    ims = [Image.open(p).convert("RGB") for p in parts]
    use_offsets = bool(offsets) and len(offsets) == len(ims)
    crops = []
    for i, im in enumerate(ims):
        if i == 0:
            crops.append(im)
            continue
        if use_offsets:
            # 上一段可见底部 与 本段顶部 的重叠高度（物理像素）
            real = offsets[i - 1] + ims[i - 1].height - offsets[i]
            real = max(0, min(real, im.height))
            cut = _find_blank_bottom(im, real, max(0, real - 600), bg) if real > 0 else 0
        else:
            cut = _find_blank_top(im, 0, min(im.height, overlap_px * 2), bg)
        crops.append(im.crop((0, cut, im.width, im.height)))

    total_h = sum(c.height for c in crops)
    canvas = Image.new("RGB", (crops[0].width, total_h), bg)
    y = 0
    for c in crops:
        canvas.paste(c, (0, y))
        y += c.height
    return canvas
