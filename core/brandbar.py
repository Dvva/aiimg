# -*- coding: utf-8 -*-
"""品牌条：给网页来源的长图补顶部 logo/品牌名、底部时间/来源。

网页截图画的是别人的正文，PIL 直接贴文字会丢字体、也画不了 SVG logo，
所以条子先由本地 Chrome 渲染成图，再和正文纵向拼接。
背景色可配（[web] brand_bg），留空跟随主题 bg。
"""
from __future__ import annotations

import html
import tempfile
from pathlib import Path

from core.assets import logo_to_uri
from core.shots import screenshot

TOP_H = 96
BOTTOM_H = 72


def _bar_html(cfg, theme, profile, kind, url, now, bg):
    accent = profile.get("accent") or "#4D6BFE"
    label = html.escape(profile.get("label") or "")
    fonts = cfg.get("fonts", {})
    th_font = theme.get("font", {})
    cjk = profile.get("font_cjk") or th_font.get("cjk") or fonts.get("cjk") or "Noto Sans SC"
    latin = profile.get("font_latin") or th_font.get("latin") or fonts.get("latin") or "Segoe UI"
    logo = logo_to_uri(profile.get("logo") or "", accent)

    if kind == "top":
        height, fs = TOP_H, 40
        body = (f'<img class="logo" src="{logo}">' if logo else "") + \
               f'<span class="name">{label}</span>'
        cls = "bar top"
        justify = "flex-start"
    else:
        height, fs = BOTTOM_H, 24
        left = html.escape(now.strftime("%Y-%m-%d %H:%M"))
        show_url = bool(cfg.get("web", {}).get("brand_url", False))
        if show_url:
            u = html.escape(url)
            if len(u) > 70:
                u = u[:67] + "…"
            body = f'<span class="l">{left}</span><span class="r">{u}</span>'
        else:
            body = f'<span class="l">{left}</span>'
        cls = "bar bottom"
        justify = "space-between"

    logo_h = int(height * 0.58) if kind == "top" else 0
    return f'''<!doctype html><html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; padding: 0; background: {bg}; }}
.{cls.replace(" ", ".")} {{
  display: flex; align-items: center; justify-content: {justify};
  height: {height}px; padding: 0 48px; box-sizing: border-box; background: {bg};
  font-family: "{cjk}", "{latin}", sans-serif;
}}
.logo {{ height: {logo_h}px; margin-right: 24px; }}
.name {{ font-size: {fs}px; font-weight: 700; color: {accent}; letter-spacing: 1px; }}
.l, .r {{ font-size: {fs}px; color: #9CA3AF; }}
.r {{ max-width: 70%; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }}
</style></head><body><div class="{cls}">{body}</div></body></html>'''


def add_brand_bars(png_path, cfg, theme, profile, url, now, width, dpr):
    """在 png_path 顶部/底部各拼一条品牌条（原地覆盖）"""
    from PIL import Image, ImageColor

    Image.MAX_IMAGE_PIXELS = None
    web = cfg.get("web", {})
    bg = (web.get("brand_bg") or "").strip() or theme.get("layout", {}).get("bg", "#FFFFFF")
    rgb = ImageColor.getrgb(bg)

    png_path = Path(png_path)
    with tempfile.TemporaryDirectory(prefix="aiimg-bar-") as tmp:
        tmp = Path(tmp)
        tops, bots = tmp / "top.png", tmp / "bottom.png"

        for kind, out, h in (("top", tops, TOP_H), ("bottom", bots, BOTTOM_H)):
            html_path = tmp / f"{kind}.html"
            html_path.write_text(
                _bar_html(cfg, theme, profile, kind, url, now, bg), encoding="utf-8"
            )
            screenshot(html_path, out, width, dpr, h)

        with Image.open(png_path) as body:
            body = body.convert("RGB")
            with Image.open(tops) as t, Image.open(bots) as b:
                top, bot = t.convert("RGB"), b.convert("RGB")
                canvas = Image.new("RGB", (body.width, top.height + body.height + bot.height), rgb)
                canvas.paste(top, (0, 0))
                canvas.paste(body, (0, top.height))
                canvas.paste(bot, (0, top.height + body.height))
                canvas.save(png_path)
                canvas.close()
