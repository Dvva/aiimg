# -*- coding: utf-8 -*-
"""素材：找浏览器、定位 logo、把 svg / 图片转成 data URI。"""
from __future__ import annotations

import base64
import mimetypes
import re
import shutil
import sys
from pathlib import Path

from core.config import CONFIG_DIR


# 常见浏览器路径（Windows / Linux）
BROWSER_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/data/data/com.termux/files/usr/bin/chromium-browser",
    "/data/data/com.termux/files/usr/bin/headless_shell",
]


def find_browser():
    for b in BROWSER_PATHS:
        if Path(b).exists():
            return b
    for name in (
        "google-chrome",
        "chromium",
        "chromium-browser",
        "chrome",
        "headless_shell",
        "msedge",
        "microsoft-edge",
    ):
        p = shutil.which(name)
        if p:
            return p
    sys.exit("找不到 Chrome / Edge / Chromium，请先安装")


def resolve_logo_path(spec):
    """logo 规格 → 实际文件
    支持三种写法：
      - 绝对路径 / 相对当前工作目录的路径（文件存在时优先）
      - "./xxx/yyy.png"：相对 themes/ 目录，可引用 themes 下任意子目录
      - "yyy.png" 简写：自动去 themes/logo/ 下找
    """
    if not spec:
        return None
    spec = spec.strip()
    p = Path(spec)
    if p.is_absolute():
        return p if p.is_file() else None
    # 相对当前目录（保持旧行为）
    if p.is_file():
        return p
    # 相对 themes/ 目录（./logo/x.svg、./file/new.png 等）
    cand = CONFIG_DIR / "themes" / spec
    if cand.is_file():
        return cand
    # 简写：themes/logo/ 下找
    for cand in (
        CONFIG_DIR / "themes" / "logo" / spec,
        CONFIG_DIR / "themes" / "logo" / (spec + ".svg"),
        CONFIG_DIR / "themes" / "logo" / (spec + ".png"),
    ):
        if cand.is_file():
            return cand
    return None


def svg_to_data_uri(svg_path, color):
    """单色 SVG 染色后转 data URI；本身带填充色的 SVG 原样保留"""
    text = svg_path.read_text(encoding="utf-8")
    if "currentColor" in text:
        text = text.replace("currentColor", color)
    elif 'fill="' not in text:
        text = re.sub(r"<svg\b", f'<svg fill="{color}"', text, count=1)
    b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def file_to_data_uri(path):
    mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def logo_to_uri(spec, accent):
    """logo 图片 → data URI；找不到返回空字符串（空值由模板 CSS 隐藏）"""
    path = resolve_logo_path(spec)
    if not path:
        return ""
    if path.suffix.lower() == ".svg":
        return svg_to_data_uri(path, accent)
    return file_to_data_uri(path)
