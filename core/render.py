# -*- coding: utf-8 -*-
"""渲染：模板占位符、Markdown → HTML、把主题模板组装成完整页面。"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from core.assets import file_to_data_uri, logo_to_uri
from core.config import CONFIG_DIR


class _Safe(dict):
    """文件名模板里未知占位符原样保留"""

    def __missing__(self, key):
        return "{" + key + "}"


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
    logo_url = logo_to_uri(profile.get("logo") or "", accent)
    brand_name = html.escape(label) if label else ""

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

    # 底部：模板里结构固定，这里只准备 left / right / divider 的值
    footer_cfg = theme.get("footer", {})
    values["tagline"] = fmt_template(str(profile.get("tagline") or ""), values)
    footer_left = fmt_template(str(footer_cfg.get("left") or ""), values)
    footer_right = fmt_template(str(footer_cfg.get("right") or "{tagline}"), values)
    divider_style = "" if footer_cfg.get("divider", True) else "display:none"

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
    html_text = html_text.replace("{{logo_url}}", logo_url)
    html_text = html_text.replace("{{brand_name}}", brand_name)
    html_text = html_text.replace("{{footer_left}}", footer_left)
    html_text = html_text.replace("{{footer_right}}", footer_right)
    html_text = html_text.replace("{{footer_divider_style}}", divider_style)
    html_text = html_text.replace("{{mermaid_js}}", mermaid_js)
    html_text = html_text.replace("{{content}}", content_html)  # 最后替换，避免内容被误处理
    return html_text
