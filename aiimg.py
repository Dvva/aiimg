#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aiimg - 把 Markdown / 剪贴板内容生成分享图（命令行工具）

特点：
  - 默认读剪贴板，也可以读文件 / stdin
  - 配置组切换品牌（DeepSeek / ChatGPT / Claude / Gemini / 评论区 / 推文 / 博客 / 问答）
  - logo 直接放图片文件，HTML 自动留足空间（宽图自动识别为整图 logo）
  - Markdown 图片、Mermaid 图、表格、代码块都会渲染
  - 2x 超采样截图，文字清晰

用法示例：
    aiimg                      # 读剪贴板
    aiimg answer.md            # 读文件
    aiimg - < answer.md        # 读 stdin
    aiimg -p gpt               # 切换配置组（别名）
    aiimg -p cm                # 评论区（无 logo）
    aiimg -o out.png           # 指定输出路径
    aiimg --list-profiles      # 列出所有配置组
"""

import argparse
import base64
import html
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    import tomli as tomllib  # type: ignore

# 配置目录：默认 ~/.config/aiimg，可用 AIIMG_HOME 覆盖
CONFIG_DIR = Path(os.environ.get("AIIMG_HOME", str(Path.home() / ".config" / "aiimg")))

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
]


class _Safe(dict):
    """文件名模板里未知占位符原样保留"""

    def __missing__(self, key):
        return "{" + key + "}"


def load_toml(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_config():
    p = CONFIG_DIR / "config.toml"
    if not p.exists():
        sys.exit(f"找不到配置文件：{p}")
    return load_toml(p)


def load_theme(name):
    p = CONFIG_DIR / "themes" / name / "theme.toml"
    if not p.exists():
        sys.exit(f"找不到主题：{p}")
    return load_toml(p)


def get_profiles(cfg, theme):
    """配置组：优先 config.toml，兼容旧格式 theme.toml"""
    profiles = dict(theme.get("profiles", {}))
    profiles.update(cfg.get("profiles", {}))
    return profiles


def find_profile(profiles, name):
    """按 key 或 alias 查找配置组，返回 (key, profile)"""
    for key, p in profiles.items():
        if key == name:
            return key, p
        if name in (p.get("alias") or []):
            return key, p
    return None, None


def read_clipboard(cfg):
    """读剪贴板：配置命令 > Termux API > tkinter"""
    cmd = (cfg.get("clipboard", {}).get("command") or "").strip()
    if cmd:
        out = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            return out.stdout
        sys.exit(f"剪贴板命令失败：{out.stderr.strip()}")

    if shutil.which("termux-clipboard-get"):
        out = subprocess.run(["termux-clipboard-get"], capture_output=True, text=True, timeout=15)
        if out.returncode == 0:
            return out.stdout

    try:
        import tkinter

        root = tkinter.Tk()
        root.withdraw()
        try:
            return root.clipboard_get()
        finally:
            root.destroy()
    except Exception:
        pass

    sys.exit("无法读取剪贴板：请安装 Termux:API，或把内容保存成文件再传入")


def find_browser():
    for b in BROWSER_PATHS:
        if Path(b).exists():
            return b
    for name in ("google-chrome", "chromium", "chrome", "msedge", "microsoft-edge"):
        p = shutil.which(name)
        if p:
            return p
    sys.exit("找不到 Chrome / Edge / Chromium，请先安装")


def resolve_logo_path(spec):
    """logo 文件名 → 实际文件；支持 themes/logo/ 下简写"""
    if not spec:
        return None
    p = Path(spec)
    if p.is_file():
        return p
    for cand in (
        CONFIG_DIR / "themes" / "logo" / spec,
        CONFIG_DIR / "themes" / "logo" / (spec + ".svg"),
        CONFIG_DIR / "themes" / "logo" / (spec + ".png"),
    ):
        if cand.is_file():
            return cand
    return None


def svg_size(path):
    """读 SVG viewBox 宽高（用于判断图标/整图）"""
    text = path.read_text(encoding="utf-8")
    m = re.search(
        r'viewBox="\s*([\d.\-]+)[\s,]+([\d.\-]+)[\s,]+([\d.\-]+)[\s,]+([\d.\-]+)\s*"',
        text,
    )
    if m:
        return float(m.group(3)), float(m.group(4))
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


def make_logo_html(spec, accent, label):
    """
    logo → <div class="brand">。
    宽高比 > 1.6 视为「带文字的整图 logo」，不再叠加文字；
    否则视为图标，右侧叠加品牌名。
    """
    path = resolve_logo_path(spec)
    if not path:
        return ""

    size = None
    if path.suffix.lower() == ".svg":
        uri = svg_to_data_uri(path, accent)
        size = svg_size(path)
    else:
        uri = file_to_data_uri(path)
        try:
            from PIL import Image

            with Image.open(path) as im:
                size = im.size
        except Exception:
            size = None

    is_wordmark = bool(size and size[1] and size[0] / size[1] > 1.6)
    img = f'<img class="logo" src="{uri}" alt="">'
    if is_wordmark or not label:
        return f'<div class="brand">{img}</div>'
    return f'<div class="brand">{img}<span class="name">{html.escape(label)}</span></div>'


def convert_mermaid_blocks(html_text):
    """```mermaid 代码块 → <div class="mermaid">，交给页面里的 mermaid.js 渲染"""
    pattern = re.compile(
        r"<pre><code[^>]*class=\"[^\"]*language-mermaid[^\"]*\"[^>]*>(.*?)</code></pre>",
        re.S,
    )

    def repl(m):
        return '<div class="mermaid">' + html.unescape(m.group(1)) + "</div>"

    return pattern.sub(repl, html_text)


def convert_local_images(html_text, base_dir):
    """本地图片 → data URI（离线可渲染）；网络图片保持原样"""
    def repl(m):
        prefix, src, suffix = m.group(1), m.group(2), m.group(3)
        if src.startswith(("http://", "https://", "data:")):
            return m.group(0)
        p = Path(src)
        if not p.is_absolute():
            p = (base_dir / p) if base_dir else p
        if p.is_file():
            try:
                return prefix + file_to_data_uri(p) + suffix
            except Exception:
                return m.group(0)
        return m.group(0)

    return re.sub(r'(<img[^>]+src=")([^"]+)(")', repl, html_text)


def md_to_html(text):
    """Markdown → HTML（表格/删除线/任务列表 + mermaid 代码块转换）"""
    try:
        import mistune
    except ImportError:
        sys.exit("缺少 mistune，请先执行：pip install mistune")
    md = mistune.create_markdown(escape=False, plugins=["strikethrough", "table", "task_lists"])
    return convert_mermaid_blocks(md(text))


def fmt_template(tpl, values):
    return tpl.format_map(_Safe(values))


def _font_face(name, value):
    """字体值若是文件路径则生成 @font-face，返回 (family, css)"""
    v = (value or "").strip()
    if not v:
        return "", ""
    p = Path(v)
    if p.is_file() and p.suffix.lower() in (".ttf", ".otf", ".ttc"):
        css = f'@font-face {{ font-family: "{name}"; src: url("{p.resolve().as_uri()}"); }}'
        return name, css
    return v, ""


def build_html(cfg, theme, profile, content_html, now, width, theme_name, base_dir):
    """组装最终页面"""
    theme_dir = CONFIG_DIR / "themes" / theme_name
    tpl = (theme_dir / "template.html").read_text(encoding="utf-8")
    css = (theme_dir / "style.css").read_text(encoding="utf-8")

    accent = profile.get("accent") or "#4D6BFE"
    label = profile.get("label") or ""

    # 字体：profile > theme > config
    fonts = cfg.get("fonts", {})
    th_font = theme.get("font", {})
    font_cjk = profile.get("font_cjk") or th_font.get("cjk") or fonts.get("cjk") or "Noto Sans SC"
    font_latin = profile.get("font_latin") or th_font.get("latin") or fonts.get("latin") or "Segoe UI"
    font_mono = th_font.get("mono") or fonts.get("mono") or "Cascadia Code"

    face_css = ""
    font_cjk, extra = _font_face("aiimg-cjk", font_cjk)
    face_css += extra
    font_latin, extra = _font_face("aiimg-latin", font_latin)
    face_css += extra
    font_mono, extra = _font_face("aiimg-mono", font_mono)
    face_css += extra

    content_html = convert_local_images(content_html, base_dir)
    logo_html = make_logo_html(profile.get("logo") or "", accent, label)

    layout = theme.get("layout", {})
    pad_x = layout.get("padding_x", 72)
    pad_top = layout.get("padding_top", 72)
    pad_bottom = layout.get("padding_bottom", 56)
    page_bg = layout.get("bg", "#FFFFFF")

    values = {
        "datetime": now.strftime("%Y-%m-%d %H:%M"),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M"),
        "brand": label,
        "tagline": "",
        "title": label or "AI回答",
    }

    # 底部信息条
    footer_cfg = theme.get("footer", {})
    footer_html = ""
    if footer_cfg.get("divider", True):
        values["tagline"] = fmt_template(str(profile.get("tagline") or ""), values)
        left = fmt_template(str(footer_cfg.get("left") or ""), values)
        right = fmt_template(str(footer_cfg.get("right") or "{tagline}"), values)
        footer_html = (
            '<div class="footer"><div class="divider"></div>'
            f'<div class="meta"><span class="left">{left}</span>'
            f'<span class="right">{right}</span></div></div>'
        )

    # 本地 mermaid 脚本
    vendor = CONFIG_DIR / "themes" / "vendor" / "mermaid.min.js"
    mermaid_js = vendor.resolve().as_uri() if vendor.exists() else ""

    html_text = tpl
    html_text = html_text.replace("{{css}}", face_css + css)
    html_text = html_text.replace("{{title}}", html.escape(label or "AI回答"))
    html_text = html_text.replace("{{accent}}", accent)
    html_text = html_text.replace("{{page_bg}}", page_bg)
    html_text = html_text.replace("{{font_cjk}}", font_cjk)
    html_text = html_text.replace("{{font_latin}}", font_latin)
    html_text = html_text.replace("{{font_mono}}", font_mono)
    html_text = html_text.replace("{{width}}", str(width))
    html_text = html_text.replace("{{pad_x}}", str(pad_x))
    html_text = html_text.replace("{{pad_top}}", str(pad_top))
    html_text = html_text.replace("{{pad_bottom}}", str(pad_bottom))
    html_text = html_text.replace("{{logo_html}}", logo_html)
    html_text = html_text.replace("{{mermaid_js}}", mermaid_js)
    html_text = html_text.replace("{{footer_html}}", footer_html)
    html_text = html_text.replace("{{content}}", content_html)  # 最后替换，避免内容被误处理
    return html_text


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

        for _ in range(100):  # 最多等 10 秒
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


def page_bbox(png_path):
    """返回 (宽, 高, 内容包围盒)"""
    from PIL import Image, ImageChops

    im = Image.open(png_path).convert("RGB")
    w, h = im.size
    bg = im.getpixel((w // 2, h - 5))
    diff = ImageChops.difference(im, Image.new("RGB", im.size, bg))
    return w, h, diff.getbbox()


def crop_png(png_path, bottom_margin):
    """裁掉截图底部多余空白"""
    from PIL import Image

    w, h, bbox = page_bbox(png_path)
    if not bbox:
        return
    bottom = min(h, bbox[3] + bottom_margin)
    Image.open(png_path).convert("RGB").crop((0, 0, w, bottom)).save(png_path)


def build_output_path(cfg, profile, now):
    """按文件名模板生成输出路径"""
    tpl = cfg.get("output", {}).get("filename") or "AI回答_{brand}_{date}_{time}.png"
    raw_dir = os.environ.get("AIIMG_OUT_DIR") or cfg.get("output", {}).get("dir") or "."
    brand = profile.get("label") or "AI"
    values = {
        "brand": brand,
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H%M"),
        "timestamp": now.strftime("%Y%m%d%H%M%S"),
        "title": brand,
    }
    return Path(raw_dir) / fmt_template(tpl, values)


def list_profiles(profiles):
    print("可用配置组（key / 别名 / 名称）：")
    for key, p in profiles.items():
        alias = ", ".join(p.get("alias") or []) or "-"
        print(f"  {key:10} [{alias}]  {p.get('label', '')}")


def list_themes():
    themes_dir = CONFIG_DIR / "themes"
    names = sorted(d.name for d in themes_dir.iterdir() if (d / "theme.toml").exists())
    print("可用主题：")
    for n in names:
        print(f"  {n}")


def main():
    # Windows 控制台按 UTF-8 输出，避免中文乱码
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = argparse.ArgumentParser(
        prog="aiimg",
        description="Markdown / 剪贴板 → 分享图（仿 AI App 分享图样式）",
        epilog="示例：aiimg answer.md -p gpt -o out.png",
    )
    parser.add_argument("input", nargs="?", help="Markdown 文件；省略=读剪贴板；- = stdin")
    parser.add_argument("--profile", "-p", help="配置组（key 或别名）")
    parser.add_argument("--theme", "-t", help="主题名")
    parser.add_argument("--logo", help="logo 图片名或路径，覆盖配置组")
    parser.add_argument("--out", "-o", help="输出文件路径")
    parser.add_argument("--width", type=int, help="页面逻辑宽度（默认 1080）")
    parser.add_argument("--dpr", type=int, help="截图倍率 1-3（默认 2）")
    parser.add_argument("--list-profiles", action="store_true", help="列出配置组")
    parser.add_argument("--list-themes", action="store_true", help="列出主题")
    args = parser.parse_args()

    cfg = load_config()

    if args.list_themes:
        list_themes()
        return 0

    theme_name = args.theme or os.environ.get("AIIMG_THEME") or cfg["general"]["theme"]
    theme = load_theme(theme_name)
    profiles = get_profiles(cfg, theme)

    if args.list_profiles:
        list_profiles(profiles)
        return 0

    profile_name = args.profile or os.environ.get("AIIMG_PROFILE") or cfg["general"]["profile"]
    key, profile = find_profile(profiles, profile_name)
    if profile is None:
        sys.exit(f"未知配置组：{profile_name}\n可用：{', '.join(profiles)}")
    profile = dict(profile)

    if args.logo is not None:
        profile["logo"] = args.logo

    # 配置组可以指定别的主题（theme = "current" 表示沿用）
    if profile.get("theme") and profile["theme"] != "current":
        theme_name = profile["theme"]
        theme = load_theme(theme_name)

    # 输入
    base_dir = Path.cwd()
    if args.input:
        if args.input == "-":
            text = sys.stdin.read()
            src = "stdin"
        else:
            p = Path(args.input)
            if not p.is_file():
                sys.exit(f"找不到输入文件：{p}")
            text = p.read_text(encoding="utf-8")
            src = str(p)
            base_dir = p.parent
    else:
        text = read_clipboard(cfg)
        src = "剪贴板"

    if not text.strip():
        sys.exit("输入内容为空")

    width = args.width or cfg["general"]["width"]
    dpr = args.dpr or int(os.environ.get("AIIMG_DPR") or cfg["general"]["dpr"])
    now = datetime.now()

    content_html = md_to_html(text)
    html_text = build_html(cfg, theme, profile, content_html, now, width, theme_name, base_dir)

    tmp_dir = Path(tempfile.mkdtemp(prefix="aiimg-"))
    html_path = tmp_dir / "page.html"
    html_path.write_text(html_text, encoding="utf-8")
    png_tmp = tmp_dir / "out.png"

    # 给足高度截图再裁剪：内容接近底部时加大高度重截
    height = 8000
    w = h = 0
    bbox = None
    for _ in range(3):
        screenshot(html_path, png_tmp, width, dpr, height)
        w, h, bbox = page_bbox(png_tmp)
        if bbox and bbox[3] < h - 300:
            break
        height = int(height * 1.4)

    if bbox and bbox[3] >= h - 300:
        print(
            f"警告：内容过长（约 {bbox[3] // dpr}px），可能仍有截断，建议精简内容",
            file=sys.stderr,
        )

    crop_png(png_tmp, int(theme.get("layout", {}).get("padding_bottom", 56)) * dpr)

    out = Path(args.out) if args.out else build_output_path(cfg, profile, now)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(png_tmp), str(out))
    shutil.rmtree(tmp_dir, ignore_errors=True)

    kb = out.stat().st_size / 1024
    print(f"已生成：{out.resolve()}  ({kb:.0f} KB)")
    print(f"来源：{src}｜配置组：{key}｜主题：{theme_name}｜宽度：{width}px @{dpr}x")
    return 0


if __name__ == "__main__":
    sys.exit(main())
