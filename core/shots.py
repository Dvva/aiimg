# -*- coding: utf-8 -*-
"""截图链路：headless 浏览器出图、超长内容分段拼接、按内容高度自适应、整段渲染。"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from core.assets import find_browser
from core.images import crop_png, find_cut_row, page_bbox
from core.render import build_html, md_to_html


def screenshot(html_path, out_png, width, dpr, height):
    """headless 浏览器截图；Chrome 启动器先退出、文件异步落盘，需要轮询"""
    browser = find_browser()
    last_err = ""
    for _attempt in range(2):
        try:
            out_png.unlink(missing_ok=True)
        except Exception:
            pass

        profile_dir = tempfile.mkdtemp(prefix="aiimg-profile-")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            f"--user-data-dir={profile_dir}",
            f"--force-device-scale-factor={dpr}",
            f"--window-size={width},{height}",
            "--virtual-time-budget=8000",
            f"--screenshot={out_png}",
            html_path.resolve().as_uri(),
        ]
        proc = None
        try:
            proc = subprocess.run(cmd, check=False, timeout=180, capture_output=True, text=True)
        except Exception:
            pass

        for _ in range(300):  # 最多等 30 秒（手机端截图较慢）
            if out_png.exists() and out_png.stat().st_size > 0:
                shutil.rmtree(profile_dir, ignore_errors=True)
                return
            time.sleep(0.1)

        last_err = ((proc.stderr or proc.stdout) if proc else "")[-600:]
        shutil.rmtree(profile_dir, ignore_errors=True)
        try:
            out_png.unlink(missing_ok=True)
        except Exception:
            pass
    raise RuntimeError(f"浏览器截图失败（{browser}）：{last_err}")


def stitch_segments(html_text, tmp_dir, width, dpr, seg_h, page_bg, bottom_margin):
    """超长内容分段截图后纵向拼接成一张，保持原倍率清晰度

    每段切点从底部往上找最近的空白行，避免把一行文字切成两半
    返回 (拼接后的 png 路径, 总高物理像素)
    """
    from PIL import Image, ImageColor

    Image.MAX_IMAGE_PIXELS = None
    bg = ImageColor.getrgb(page_bg) if isinstance(page_bg, str) else page_bg
    seg_logic = max(1000, int(seg_h))
    offset = 0.0
    parts = []
    i = 0
    while i < 80:
        injected = html_text.replace(
            "</head>",
            f"<style>body{{margin-top:-{int(offset)}px;background:{page_bg};"
            f"margin-bottom:0}}</style></head>",
        )
        seg_html = tmp_dir / f"seg{i}.html"
        seg_png = tmp_dir / f"seg{i}.png"
        seg_html.write_text(injected, encoding="utf-8")
        screenshot(seg_html, seg_png, width, dpr, seg_logic)

        w, h, bbox = page_bbox(seg_png, bg)
        if not bbox:  # 整段空白，说明内容已经截完
            seg_png.unlink(missing_ok=True)
            break
        with Image.open(seg_png) as im:
            im = im.convert("RGB")
            last = bbox[3] < h - 50  # 底部还有空白 = 最后一段
            if last:
                cut = min(h, bbox[3] + bottom_margin)
            else:
                cut = find_cut_row(im, bg, h - 1, max(0, h - 1200))
                if cut <= 200:  # 找不到合适切点就不动了，硬切
                    cut = h
            im.crop((0, 0, w, cut)).save(seg_png)
        parts.append(seg_png)
        if last or cut >= h:
            break
        offset += cut / dpr
        i += 1

    if not parts:
        raise RuntimeError("分段截图失败：没有截到任何内容")

    total = 0
    for p in parts:
        with Image.open(p) as im:
            total += im.height
    canvas = Image.new("RGB", (int(width * dpr), total), bg)
    y = 0
    for p in parts:
        with Image.open(p) as im:
            canvas.paste(im, (0, y))
            y += im.height
    stitched = tmp_dir / "stitched.png"
    canvas.save(stitched)
    canvas.close()
    return stitched, total


def capture_page(html_path, png_tmp, width, dpr, max_phys=None):
    """按内容实际高度截图：内容贴底就加高重截，直到截全或到单张上限

    1x 物理上限 60000（Chrome 实测可出）；2x 收紧到 30000，
    否则产出 2000 多万像素宽的巨图，手机打不开
    返回 (宽, 高, 包围盒, 是否已截全)
    """
    if max_phys is None:
        max_phys = 30000 if dpr >= 2 else 60000
    limit = max(4000, int(max_phys / dpr))  # 逻辑高度上限
    height = 4000
    w = h = 0
    bbox = None
    for _ in range(8):
        screenshot(html_path, png_tmp, width, dpr, height)
        w, h, bbox = page_bbox(png_tmp)
        if not bbox or bbox[3] < h - 200:  # 底部留白 = 内容已截全
            return w, h, bbox, True
        if height >= limit:
            return w, h, bbox, False
        height = min(limit, int(height * 1.6))
    return w, h, bbox, False


def render_one(cfg, theme, profile, text, base_dir, out, width, dpr, theme_name, now):
    """把一段 Markdown 渲染成 PNG 写到 out，返回实际使用的倍率"""
    content_html = md_to_html(text)
    html_text = build_html(cfg, theme, profile, content_html, now, width, theme_name, base_dir)

    sc = cfg.get("screenshot", {})
    max_phys = int(sc.get("max_height", 30000))
    stitch = bool(sc.get("stitch", True))
    seg_h = int(sc.get("segment_height", 6000))
    auto_lower = bool(sc.get("auto_lower_dpr", True))
    page_bg = theme.get("layout", {}).get("bg", "#FFFFFF")
    pad_bottom = int(theme.get("layout", {}).get("padding_bottom", 56))

    tmp_dir = Path(tempfile.mkdtemp(prefix="aiimg-"))
    try:
        html_path = tmp_dir / "page.html"
        html_path.write_text(html_text, encoding="utf-8")
        png_tmp = tmp_dir / "out.png"

        dpr_eff = dpr
        while True:
            w, h, bbox, full = capture_page(html_path, png_tmp, width, dpr_eff, max_phys)
            if full:
                crop_png(png_tmp, pad_bottom * dpr_eff)
                break
            if stitch:  # 分段截图再拼接，保持清晰度
                print("内容超长，改为分段截图后拼接（保持原倍率）", file=sys.stderr)
                png_tmp, _ = stitch_segments(
                    html_text, tmp_dir, width, dpr_eff, seg_h, page_bg, pad_bottom * dpr_eff
                )
                break
            if not auto_lower or dpr_eff <= 1:
                print(
                    "警告：内容超出单张上限，底部可能被截断；建议拆成几段分别生成",
                    file=sys.stderr,
                )
                crop_png(png_tmp, pad_bottom * dpr_eff)
                break
            dpr_eff = 1 if dpr_eff <= 3 else dpr_eff - 2
            print(f"内容极长，已自动降到 {dpr_eff}x 以保证完整出图", file=sys.stderr)

        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(png_tmp), str(out))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return dpr_eff

