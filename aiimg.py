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
    "/data/data/com.termux/files/usr/bin/chromium-browser",
    "/data/data/com.termux/files/usr/bin/headless_shell",
]


class _Safe(dict):
    """文件名模板里未知占位符原样保留"""

    def __missing__(self, key):
        return "{" + key + "}"


# ============================================================
# 首次运行自动生成的默认配置（没有配置文件时使用）
# ============================================================

DEFAULT_CONFIG = """# ============================================================
# aiimg 主配置
# 优先级：命令行参数 > 环境变量 > 本文件
# 每项上面就是说明，不需要另外的文档
# ============================================================

[general]
# 默认主题：themes/<name>/
theme = "default"
# 默认配置组（见文件末尾 [profiles.*]）
profile = "deepseek"
# 截图倍率：2 = 2x 超采样，文字最清晰（1~3）
dpr = 2
# 页面逻辑宽度（px），输出物理宽度 = width * dpr
width = 1080

[output]
# 输出目录；留空 = 当前工作目录
dir = ""
# 文件名模板，可用占位符：{brand} {date} {time} {timestamp}
filename = "AI回答_{brand}_{date}_{time}.png"

[fonts]
# 中文字体：系统字体名，或字体文件路径（.ttf/.otf）
cjk = "Noto Sans SC"
# 英文字体
latin = "Segoe UI"
# 等宽字体（代码块）
mono = "Cascadia Code"

[clipboard]
# 剪贴板命令；留空自动探测（Windows 用 tkinter，Termux 用 termux-clipboard-get）
command = ""
# 从剪贴板读取内容时，是否顺带把原始 Markdown 存成 .md 文件（默认开启）
save_md = true
# .md 保存目录；留空 = 跟着图片走（图片输出目录）
save_md_dir = ""
# .md 文件名模板，占位符同 [output] filename；留空 = 沿用图片文件名，只把后缀换成 .md
save_md_filename = ""

[screenshot]
# 单张截图高度上限（物理像素）；超过就按下面两种策略之一处理
max_height = 30000
# 超长内容是否分段截图再拼接成一张（保持 2x 清晰度）
stitch = true
# 分段拼接时每段的高度（逻辑 px，实际物理高度 = 本值 × dpr）
segment_height = 6000
# 是否允许「装不下就自动降到 1x」的保底做法（stitch = false 时默认开启）
auto_lower_dpr = true

# 批量处理（--dir）时的默认行为
[batch]
# 同名图片已存在时是否直接覆盖；false = 自动改名为 xxx_2.png
overwrite = false
# 是否递归子目录
recursive = false

# 网页截图（--chat-url / --chat-file）
[web]
# 成图宽度（逻辑像素）
width = 1080
# 视口高度：每次滚动截多高，越大分段越少
viewport_height = 2400
# 相邻两段的重叠像素，拼接时从重叠区的空白行切开，避免切到文字
overlap = 300
# 浏览器 channel：chrome / msedge；留空 = playwright 自带 chromium
browser_channel = "chrome"
# 代理；留空不走代理
proxy = ""
# cookie 文件（Netscape 格式，可用 cred 导出）；留空 = 不带登录态
cookie_file = ""
# 是否把来源链接追加到记录文件
save_source = true
# 记录文件；留空 = 输出目录下 sources.txt
source_file = ""
# 页面拿到空壳（ChatGPT 限流）时自动重试次数
retry = 2
# 每次重试前的等待秒数；太短更容易继续被限流
retry_delay = 30

# ============================================================
# 配置组（profile）
# 切换方式：-p <名字或别名>，例如 -p ds / -p gpt / -p comment
# theme = "current" 表示沿用当前主题；也可以写其他主题名
# logo 写法（留空 = 不显示）：
#   "./logo/googlegemini.svg"  相对 themes/ 目录（可用 ./ 指向 themes 下任意子目录，如 ./file/new.png）
#   "googlegemini.svg"         简写，自动去 themes/logo/ 下找
#   绝对路径 / 相对当前目录的路径（文件存在时优先用）
# ============================================================

[profiles.deepseek]
label   = "DeepSeek"
alias   = ["ds", "dpsk"]
logo    = "./logo/deepseek.svg"
theme   = "current"
accent  = "#4D6BFE"
tagline = "由 {brand} 生成"

[profiles.chatgpt]
label   = "ChatGPT"
alias   = ["gpt", "g"]
logo    = "./logo/openai.svg"
theme   = "current"
accent  = "#10A37F"
tagline = "由 {brand} 生成"

[profiles.claude]
label   = "Claude"
alias   = ["c"]
logo    = "./logo/claude.svg"
theme   = "current"
accent  = "#D97757"
tagline = "由 {brand} 生成"

[profiles.gemini]
label   = "Gemini"
alias   = ["gem"]
logo    = "./logo/googlegemini.svg"
theme   = "current"
accent  = "#4285F4"
tagline = "由 {brand} 生成"

[profiles.comment]
label   = "评论区"
alias   = ["cm"]
logo    = ""
theme   = "current"
accent  = "#6B7280"
tagline = "来自评论区"

[profiles.tweet]
label   = "推文"
alias   = ["tw"]
logo    = ""
theme   = "current"
accent  = "#1DA1F2"
tagline = ""

[profiles.blog]
label   = "博客"
alias   = ["b"]
logo    = ""
theme   = "current"
accent  = "#8B5CF6"
tagline = ""

[profiles.qa]
label   = "问答"
alias   = ["q"]
logo    = ""
theme   = "current"
accent  = "#10B981"
tagline = ""
"""

DEFAULT_THEME = """# ============================================================
# 主题 default：白底长图（仿 AI App 分享图）
# 主题只放样式参数；配置组（logo / 文案 / 配色）在 config.toml
# ============================================================

[template]
html = "template.html"
css  = "style.css"

[layout]
width          = 1080
padding_x      = 72
padding_top    = 72
padding_bottom = 56
bg             = "#FFFFFF"

[footer]
divider = true
left    = "{datetime}"
right   = "{tagline}"

[font]
cjk   = ""
latin = ""
mono  = ""
"""

DEFAULT_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{title}}</title>
<style>
:root {
  --accent: {{accent}};
  --font-cjk: "{{font_cjk}}";
  --font-latin: "{{font_latin}}";
  --font-mono: "{{font_mono}}";
  --page-bg: {{page_bg}};
}
{{css}}
</style>
</head>
<body>
<div class="page" style="width: {{width}}px; padding: {{pad_top}}px {{pad_x}}px {{pad_bottom}}px;">

  <!-- 品牌区：结构固定，工具只填 logo_url / brand_name；空值由 CSS 隐藏 -->
  <div class="brand">
    <img class="logo" src="{{logo_url}}" alt="">
    <span class="name">{{brand_name}}</span>
  </div>

  <main class="content">{{content}}</main>

  <!-- 底部信息条：结构固定，工具只填 left / right / divider 样式 -->
  <div class="footer">
    <div class="divider" style="{{footer_divider_style}}"></div>
    <div class="meta">
      <span class="left">{{footer_left}}</span>
      <span class="right">{{footer_right}}</span>
    </div>
  </div>

</div>
<script src="{{mermaid_js}}"></script>
<script>
(function () {
  function done() { document.title = String(Math.ceil(document.body.scrollHeight)); }
  if (window.mermaid) {
    try {
      mermaid.initialize({ startOnLoad: false, theme: 'neutral' });
      mermaid.run().then(done).catch(done);
    } catch (e) { done(); }
  } else { done(); }
})();
</script>
</body>
</html>
"""

DEFAULT_CSS = """/* 主题 default：白底长图（仿 AI App 分享图） */
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body { background: var(--page-bg, #FFFFFF); }
body { display: flex; justify-content: center; }
.page {
  background: var(--page-bg, #FFFFFF);
  font-family: var(--font-cjk), var(--font-latin), "Microsoft YaHei", sans-serif;
  color: #1F2937;
}

/* 品牌 logo：只放图片，高度固定、宽度自适应 */
.brand { display: flex; align-items: center; gap: 20px; margin-bottom: 72px; }
.brand .logo { display: block; height: 84px; width: auto; max-width: 100%; flex: none; }
.brand .logo[src=""] { display: none; }
.brand:has(.logo[src=""]):has(.name:empty) { display: none; }
.brand .name {
  font-size: 56px; font-weight: 700; color: var(--accent);
  letter-spacing: 1px; line-height: 1; white-space: nowrap;
}

/* 正文 */
.content h1, .content h2, .content h3 { color: #111827; line-height: 1.4; }
.content h1 { font-size: 42px; margin: 0 0 24px; }
.content h2 { font-size: 36px; margin: 0 0 22px; }
.content h3 { font-size: 32px; margin: 26px 0 14px; }
.content p { font-size: 30px; line-height: 1.8; margin: 0 0 22px; color: #374151; }
.content ul, .content ol { font-size: 30px; line-height: 1.8; margin: 0 0 22px; padding-left: 44px; color: #374151; }
.content li { margin-bottom: 10px; }
.content strong { font-weight: 700; color: #111827; }
.content a { color: #2563EB; text-decoration: none; word-break: break-all; }
.content code { font-family: var(--font-mono); font-size: 0.9em; background: #F3F4F6; border-radius: 8px; padding: 2px 8px; }
.content pre { background: #F7F8FA; border: 1px solid #E5E7EB; border-radius: 16px; padding: 24px 28px; margin: 0 0 24px; overflow: hidden; }
.content pre code { background: none; padding: 0; font-size: 24px; line-height: 1.7; white-space: pre-wrap; color: #1F2937; }
.content img { display: block; max-width: 100%; height: auto; border-radius: 12px; margin: 8px 0 20px; }
.content .mermaid { margin: 0 0 24px; text-align: center; }
.content .mermaid svg { max-width: 100%; height: auto; }
.content blockquote { border-left: 6px solid var(--accent); background: #F7F8FA; border-radius: 0 12px 12px 0; padding: 18px 26px; margin: 0 0 24px; }
.content blockquote p { margin: 0; color: #374151; }
.content table { width: 100%; border-collapse: collapse; font-size: 26px; margin: 0 0 26px; }
.content th, .content td { border: 1px solid #E5E7EB; padding: 14px 18px; text-align: left; }
.content th { background: #F3F4F6; font-weight: 700; color: #111827; }

/* 底部信息条 */
.footer { margin-top: 56px; }
.footer .divider { border-top: 1px solid #E5E7EB; }
.footer .meta { display: flex; justify-content: space-between; align-items: center; padding-top: 24px; font-size: 22px; color: #9CA3AF; }
"""

DEFAULT_LOGO = """<svg role="img" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><title>DeepSeek</title><path d="M23.748 4.651c-.254-.124-.364.113-.512.233-.051.04-.094.09-.137.137-.372.397-.806.657-1.373.626-.829-.046-1.537.214-2.163.848-.133-.782-.575-1.248-1.247-1.548-.352-.155-.708-.311-.955-.65-.172-.24-.219-.509-.305-.774-.055-.16-.11-.323-.293-.35-.2-.031-.278.136-.356.276-.313.572-.434 1.202-.422 1.84.027 1.436.633 2.58 1.838 3.393.137.094.172.187.129.323-.082.28-.18.553-.266.833-.055.179-.137.218-.328.14a5.5 5.5 0 0 1-1.737-1.179c-.857-.828-1.631-1.743-2.597-2.46a12 12 0 0 0-.689-.47c-.985-.957.13-1.743.387-1.836.27-.098.094-.433-.778-.428-.872.003-1.67.295-2.687.685a3 3 0 0 1-.465.136 9.6 9.6 0 0 0-2.883-.101c-1.885.21-3.39 1.1-4.497 2.622C.082 8.776-.231 10.854.152 13.02c.403 2.284 1.568 4.175 3.36 5.653 1.857 1.533 3.997 2.284 6.438 2.14 1.482-.085 3.132-.284 4.994-1.86.47.234.962.328 1.78.398.629.058 1.235-.031 1.705-.129.735-.155.684-.836.418-.961-2.155-1.004-1.682-.595-2.112-.926 1.095-1.295 2.768-3.598 3.284-6.733.05-.346.115-.834.108-1.114-.004-.171.035-.238.23-.257a4.2 4.2 0 0 0 1.545-.475c1.397-.763 1.96-2.016 2.093-3.517.02-.23-.004-.467-.247-.588M11.58 18.168c-2.088-1.642-3.101-2.183-3.52-2.16-.39.024-.32.472-.234.763.09.288.207.487.371.74.114.167.192.416-.113.603-.673.416-1.842-.14-1.897-.168-1.361-.801-2.5-1.86-3.301-3.306-.775-1.393-1.225-2.888-1.299-4.482-.02-.385.094-.522.477-.592a4.7 4.7 0 0 1 1.53-.038c2.131.311 3.946 1.264 5.467 2.774.868.86 1.525 1.887 2.202 2.89.72 1.066 1.494 2.082 2.48 2.915.348.291.626.513.892.677-.802.09-2.14.109-3.055-.615zm1.001-6.44a.306.306 0 0 1 .415-.287.3.3 0 0 1 .113.074.3.3 0 0 1 .086.214c0 .17-.136.307-.308.307a.303.303 0 0 1-.306-.307m3.11 1.596c-.2.081-.4.151-.591.16a1.25 1.25 0 0 1-.798-.254c-.274-.23-.47-.358-.551-.758a1.7 1.7 0 0 1 .015-.588c.07-.327-.007-.537-.238-.727-.188-.156-.426-.199-.689-.199a.6.6 0 0 1-.254-.078.253.253 0 0 1-.114-.358 1 1 0 0 1 .192-.21c.356-.202.767-.136 1.146.016.352.144.618.408 1.001.782.392.451.462.576.685.915.176.264.336.536.446.848.066.194-.02.353-.25.45"/></svg>
"""


def _ensure_config():
    """配置不存在时，在配置目录生成一份默认配置（首次运行体验）"""
    cfg_path = CONFIG_DIR / "config.toml"
    if cfg_path.exists():
        return
    theme_dir = CONFIG_DIR / "themes" / "default"
    logo_dir = CONFIG_DIR / "themes" / "logo"
    theme_dir.mkdir(parents=True, exist_ok=True)
    logo_dir.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(DEFAULT_CONFIG, encoding="utf-8")
    (theme_dir / "theme.toml").write_text(DEFAULT_THEME, encoding="utf-8")
    (theme_dir / "template.html").write_text(DEFAULT_TEMPLATE, encoding="utf-8")
    (theme_dir / "style.css").write_text(DEFAULT_CSS, encoding="utf-8")
    (logo_dir / "deepseek.svg").write_text(DEFAULT_LOGO, encoding="utf-8")
    print(f"已生成默认配置：{CONFIG_DIR}")
    print("  提示：Mermaid 渲染需要 themes/vendor/mermaid.min.js（可选）")


def load_toml(path):
    """读 TOML；格式错时给出行号和可读提示，不抛原始 traceback"""
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        msg = str(e)
        m = re.search(r"at line (\d+), column (\d+)", msg)
        if not m:
            sys.exit(f"配置文件格式错误：{path}\n  {msg}")
        lineno = int(m.group(1))
        try:
            src_line = path.read_text(encoding="utf-8").splitlines()[lineno - 1].strip()
        except Exception:
            src_line = ""
        hint = ""
        if "\\" in src_line:  # 最常见的坑：Windows 路径只写了一个反斜杠
            hint = "\n  提示：TOML 里的反斜杠要写两个（\\\\），Windows 路径建议直接用正斜杠 /"
        sys.exit(
            f"配置文件格式错误：{path}\n"
            f"  第 {lineno} 行：{src_line}\n"
            f"  {msg}{hint}"
        )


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


# ============================================================
# 网页来源：把在线分享页（ChatGPT 等）截成干净长图
# 走 Playwright（真实浏览器，能带 cookie、能等渲染），与本地 HTML 截图分开
# ============================================================

CHAT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# 隐藏页面外壳：侧栏、顶栏、底部输入框。注入 CSS 让元素不渲染，
# 截图拿到的就是干净的 HTML 渲染结果，不是事后修图。
CHAT_HIDE_CSS = """
html, body { background: #ffffff !important; }
nav, aside, header { display: none !important; }
form, #thread-bottom, [data-testid="composer"] { display: none !important; }
"""

# 按文字内容隐藏的元素（CSS 选不中、又没有稳定 class 的提示条）
CHAT_HIDE_TEXTS = ["这是共享 ChatGPT 聊天的副本", "举报对话"]


def _import_playwright():
    """延迟导入：只有用 --chat-url / --chat-file 时才要求装 playwright"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit(
            "网页截图需要 playwright：\n"
            "  pip install playwright\n"
            "  playwright install chrome"
        )
    return sync_playwright


def load_netscape_cookies(path):
    """Netscape 格式 cookie 文件 → Playwright cookie 列表

    __Host- 前缀要求 domain 不带点、path=/、secure；__Secure- 必须 secure，
    少一样 Playwright 就整条拒收。
    """
    cookies = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.rstrip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 7:
            continue
        domain, _flag, cpath, secure, exp, name, value = parts
        c = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": cpath,
            "secure": secure.upper() == "TRUE",
            "httpOnly": False,
            "sameSite": "Lax",
        }
        if exp.isdigit() and int(exp) > 0:
            c["expires"] = int(exp)
        if name.startswith("__Host-"):
            c["domain"] = domain.lstrip(".")
            c["path"] = "/"
            c["secure"] = True
        if name.startswith("__Secure-"):
            c["secure"] = True
        cookies.append(c)
    return cookies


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
            # 找到一块内容；若它很矮且上方隔了大段空白，当页脚噪声继续往上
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


def stitch_chat_parts(parts, overlap_px, bg=(255, 255, 255)):
    """分段截图拼成一张。

    相邻两段故意留 overlap 重叠；拼接时后一段从重叠区里的第一行空白开始，
    这样切点落在段落间隙，不会把半行字切掉。
    """
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    ims = [Image.open(p).convert("RGB") for p in parts]
    crops = []
    for i, im in enumerate(ims):
        if i == 0:
            crops.append(im)
            continue
        cut = _find_blank_top(im, 0, min(im.height, overlap_px * 2), bg)
        crops.append(im.crop((0, cut, im.width, im.height)))

    total_h = sum(c.height for c in crops)
    canvas = Image.new("RGB", (crops[0].width, total_h), bg)
    y = 0
    for c in crops:
        canvas.paste(c, (0, y))
        y += c.height
    return canvas


def shot_element(page, selector, path, dpr=1):
    """截「元素宽度」但要整屏高度，再按元素左边界裁掉两侧留白。

    两个坑：
    - locator.screenshot() 会 scrollIntoView，把 main 的滚动位置弄乱 → 白图
    - screenshot(clip=...) 在 device_scale_factor=2 下只截到顶部一条
    所以：整屏截图 → 用元素矩形换算成物理像素 → 裁左右。
    """
    from PIL import Image

    box = page.evaluate(
        """(sel) => { const el = document.querySelector(sel); if (!el) return null;
        const r = el.getBoundingClientRect();
        return {x: r.x, y: r.y, width: r.width, height: r.height}; }""",
        selector,
    )
    page.screenshot(path=str(path))
    if not box:
        return
    x = max(0, int(box["x"] * dpr))
    w = int(box["width"] * dpr)
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as im:
        im = im.convert("RGB")
        if w > 10 and x + w <= im.width:
            im.crop((x, 0, x + w, im.height)).save(path)


def capture_chat_url(url, out_png, cfg, dpr, width, cookie_file=None):
    """打开网页 → 隐藏外壳 → 分段滚动截图 → 拼接 → 裁白边，写到 out_png

    网页正文通常在 height:100vh 的滚动容器里，靠"加高窗口"永远截不全，
    只能滚动分段再拼。
    """
    from PIL import Image

    sync_playwright = _import_playwright()
    web = cfg.get("web", {})
    vh = int(web.get("viewport_height", 2400))
    overlap = int(web.get("overlap", 300))
    channel = (web.get("browser_channel", "chrome") or "").strip()
    proxy = (web.get("proxy") or "").strip()
    bg = (255, 255, 255)

    tmp = Path(tempfile.mkdtemp(prefix="aiimg-web-"))
    try:
        with sync_playwright() as p:
            launch_kw = {"headless": True,
                         "args": ["--disable-blink-features=AutomationControlled"]}
            if channel:
                launch_kw["channel"] = channel
            if proxy:
                launch_kw["proxy"] = {"server": proxy}
            browser = p.chromium.launch(**launch_kw)
            ctx = browser.new_context(
                viewport={"width": width + 100, "height": vh},
                device_scale_factor=dpr,
                user_agent=CHAT_UA,
            )
            if cookie_file:
                got = 0
                for c in load_netscape_cookies(cookie_file):
                    try:
                        ctx.add_cookies([c])
                        got += 1
                    except Exception:
                        pass
                print(f"cookie：{got} 条已注入", file=sys.stderr)

            # 打开页面 → 隐藏外壳 → 按像素检测是否真画出来了
            # 限流时 ChatGPT 返回的是「DOM 里有文字、整页却空白」的壳，
            # 只看 innerText 会误判为正常，所以这里截图检测像素。
            retry = int(web.get("retry", 2))
            retry_delay = int(web.get("retry_delay", 30))
            page = None
            for attempt in range(retry + 1):
                if page is not None:
                    page.close()
                page = ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=90000)
                try:
                    page.wait_for_selector("main", timeout=60000)
                except Exception:
                    raise RuntimeError("页面没有渲染出 main，可能被风控或链接失效")
                page.wait_for_timeout(8000)

                # 注入 CSS 隐藏外壳 + 限制正文宽度
                page.add_style_tag(
                    content=CHAT_HIDE_CSS
                    + f"main{{margin:0 auto!important;max-width:{width}px!important}}"
                )
                # 按文字隐藏提示条（选最小容器，避免连带正文）
                page.evaluate(
                    """(texts) => {
                      for (const t of texts) {
                        const els = [...document.querySelectorAll('div,p,span')].filter(
                          e => e.innerText && e.innerText.includes(t) &&
                               ![...e.children].some(c => c.innerText && c.innerText.includes(t)));
                        for (const n of els) n.style.display = 'none';
                      }
                    }""",
                    CHAT_HIDE_TEXTS,
                )
                page.wait_for_timeout(1500)

                probe = tmp / f"probe{attempt}.png"
                page.screenshot(path=str(probe))
                rows = count_content_rows(probe)
                if rows > 800:   # 正常页面内容行数远大于这个值
                    break
                if attempt >= retry:
                    raise RuntimeError(
                        f"页面只有 {rows} 行内容（疑似限流），请隔几分钟再试")
                print(
                    f"页面内容太少（{rows} 行，疑似限流），{retry_delay}s 后重试 "
                    f"{attempt + 1}/{retry}",
                    file=sys.stderr,
                )
                time.sleep(retry_delay)

            info = page.evaluate(
                """() => {
                  let best = null;
                  for (const e of document.querySelectorAll('*')) {
                    const st = getComputedStyle(e);
                    if (e.scrollHeight > e.clientHeight + 100 &&
                        (st.overflowY === 'auto' || st.overflowY === 'scroll')) {
                      if (!best || e.scrollHeight > best.scrollHeight) best = e;
                    }
                  }
                  if (!best) return null;
                  best.setAttribute('data-scroller', '1');
                  return {sh: best.scrollHeight, ch: best.clientHeight};
                }"""
            )

            parts = []
            if info:
                total, ch = info["sh"], info["ch"]
                step = max(600, ch - overlap)
                y, idx = 0, 0
                while True:
                    page.evaluate(
                        "(y) => { const s = document.querySelector('[data-scroller]');"
                        "if (s) s.scrollTop = y; }", y)
                    page.wait_for_timeout(700)
                    pth = tmp / f"part{idx}.png"
                    shot_element(page, "main", pth, dpr)
                    parts.append(pth)
                    if y + ch >= total or idx >= 80:
                        break
                    y += step
                    idx += 1
            else:   # 内容没超出视口，一张就够
                pth = tmp / "part0.png"
                shot_element(page, "main", pth, dpr)
                parts.append(pth)

            browser.close()

        canvas = stitch_chat_parts(parts, overlap * dpr, bg)
        bottom = _find_last_content_row(canvas, bg) + 24
        canvas = canvas.crop((0, 0, canvas.width, min(canvas.height, bottom)))
        out_png.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_png)
        canvas.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def collect_links(target):
    """读链接清单：一行一个 URL，# 开头注释，空行忽略。

    target 可以是文件，也可以直接是目录（取其中所有 .txt/.md）。
    """
    p = Path(target).expanduser()
    if p.is_dir():
        files = sorted([f for f in p.rglob("*")
                        if f.is_file() and f.suffix.lower() in (".txt", ".md")])
    elif p.is_file():
        files = [p]
    else:
        sys.exit(f"找不到链接清单：{p}")

    urls = []
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            for tok in line.split():
                if tok.startswith(("http://", "https://")):
                    urls.append(tok)
    return urls


def append_source(target, image_name, url, now):
    """把来源链接追加到记录文件末尾（一行一条，方便溯源）"""
    line = f"{image_name}\t{url}\t{now:%Y-%m-%d %H:%M}\n"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as f:
            f.write(line)
        return True
    except OSError as e:
        print(f"警告：来源没写进记录文件（{e}）", file=sys.stderr)
        return False


def collect_md(target, recursive):
    """批量模式收集 Markdown：target 可以是目录，也可以是 *.md 这类 glob"""
    if any(ch in target for ch in "*?["):
        files = sorted(Path().glob(target))
    else:
        p = Path(target)
        if p.is_file():  # 单个文件也允许
            return [p] if p.suffix.lower() == ".md" else []
        if not p.is_dir():
            sys.exit(f"找不到目录：{p}")
        files = sorted(p.rglob("*.md") if recursive else p.glob("*.md"))
    return [f for f in files if f.is_file() and f.suffix.lower() == ".md"]


def _name_values(profile, now):
    """文件名模板占位符取值：{brand} {date} {time} {timestamp} {title}"""
    brand = profile.get("label") or "AI"
    return {
        "brand": brand,
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H%M"),
        "timestamp": now.strftime("%Y%m%d%H%M%S"),
        "title": brand,
    }


def build_output_path(cfg, profile, now):
    """按文件名模板生成输出路径"""
    tpl = cfg.get("output", {}).get("filename") or "AI回答_{brand}_{date}_{time}.png"
    raw_dir = os.environ.get("AIIMG_OUT_DIR") or cfg.get("output", {}).get("dir") or "."
    return Path(raw_dir).expanduser() / fmt_template(tpl, _name_values(profile, now))


def _unique_path(path):
    """同名文件已存在时，追加 (2)(3)… 换个名字，避免覆盖"""
    if not path.exists():
        return path
    for i in range(2, 100):
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
    return path


def save_clipboard_md(cfg, text, profile, now, out_path, md_name=""):
    """从剪贴板读到内容时，把原始 Markdown 另存一份

    [clipboard] save_md = false 可关闭（默认开启）
    save_md_dir      保存目录；留空 = 跟着图片走
    save_md_filename 文件名模板，占位符同 [output] filename；留空 = 沿用图片名只换后缀
    md_name          命令行 -m 指定的文档名，优先级最高
    写不进去不中断出图：先换文件名、再换到家目录，全失败只给警告
    """
    cb = cfg.get("clipboard", {})
    if not cb.get("save_md", True):
        return None
    raw_dir = (os.environ.get("AIIMG_MD_DIR") or cb.get("save_md_dir") or "").strip()
    target_dir = Path(raw_dir).expanduser() if raw_dir else Path(out_path).parent
    name = (md_name or "").strip()
    if not name:
        tpl = (cb.get("save_md_filename") or "").strip()
        if tpl:
            name = fmt_template(tpl, _name_values(profile, now))
        else:  # 默认跟着图片名走，只把后缀换成 .md
            name = Path(out_path).with_suffix(".md").name
    target = target_dir / name
    if target.suffix.lower() != ".md":  # 没写后缀时补上
        target = target.with_suffix(".md")
    body = text.rstrip() + "\n"

    last_err = None
    for cand in (target, _unique_path(target), Path.home() / "aiimg" / target.name):
        try:
            cand.parent.mkdir(parents=True, exist_ok=True)
            cand.write_text(body, encoding="utf-8")
            if cand != target:
                print(f"Markdown 原位置写不进去，已改存到：{cand}", file=sys.stderr)
            return cand
        except OSError as e:  # 目录只读 / 文件被占用等，换个位置重试
            last_err = e
    print(f"警告：Markdown 未保存（{last_err}），图片照常生成", file=sys.stderr)
    return None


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
    parser.add_argument(
        "--md-name",
        "-m",
        help="剪贴板内容存 Markdown 用的文件名（可含子目录），如 -m 对话A",
    )
    parser.add_argument("--width", type=int, help="页面逻辑宽度（默认 1080）")
    parser.add_argument("--dpr", type=int, help="截图倍率 1-3（默认 2）")
    parser.add_argument(
        "--dir",
        dest="batch_dir",
        help="批量：目录或 glob（如 *.md），对其中的 Markdown 逐个生成图片",
    )
    parser.add_argument("--recursive", action="store_true", help="批量时递归子目录")
    parser.add_argument("--overwrite", action="store_true", help="批量时同名图片直接覆盖")
    parser.add_argument(
        "--chat-url",
        action="append",
        metavar="URL",
        help="网页来源：把分享页截成干净长图（可重复指定多个）",
    )
    parser.add_argument(
        "--chat-file",
        metavar="FILE",
        help="网页来源：链接清单文件（一行一个 URL，# 开头为注释），批量生成",
    )
    parser.add_argument(
        "--cookie-file",
        metavar="FILE",
        help="网页来源用的 cookie 文件（Netscape 格式，可用 cred 导出）",
    )
    parser.add_argument(
        "--no-source",
        action="store_true",
        help="不要把来源链接追加到记录文件",
    )
    parser.add_argument("--list-profiles", action="store_true", help="列出配置组")
    parser.add_argument("--list-themes", action="store_true", help="列出主题")
    args = parser.parse_args()

    _ensure_config()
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

    width = args.width or cfg["general"]["width"]
    dpr = args.dpr or int(os.environ.get("AIIMG_DPR") or cfg["general"]["dpr"])
    now = datetime.now()

    # 网页来源：--chat-url / --chat-file
    if args.chat_url or args.chat_file:
        urls = list(args.chat_url or [])
        if args.chat_file:
            urls += collect_links(args.chat_file)
        if not urls:
            sys.exit("没有可处理的链接")

        web = cfg.get("web", {})
        web_width = int(web.get("width", 1080))
        cookie_file = (args.cookie_file or web.get("cookie_file") or "").strip() or None

        single_name = ""
        if args.out:
            op = Path(args.out)
            if op.suffix.lower() == ".png":
                out_dir, single_name = op.parent or Path("."), op.name
            else:
                out_dir = op
        else:
            out_dir = Path(
                os.environ.get("AIIMG_OUT_DIR") or cfg.get("output", {}).get("dir") or "."
            ).expanduser()

        save_source = bool(web.get("save_source", True)) and not args.no_source
        src_file = Path(web.get("source_file") or "sources.txt").expanduser()
        if not src_file.is_absolute():
            src_file = out_dir / src_file

        print(f"网页截图：{len(urls)} 个链接 → {out_dir}")
        ok = fail = 0
        for i, url in enumerate(urls, 1):
            if single_name and len(urls) == 1:
                name = single_name
            else:
                name = f"chat_{now:%Y%m%d}_{i:02d}.png"
            target = out_dir / name
            try:
                capture_chat_url(url, target, cfg, dpr, web_width, cookie_file)
                kb = target.stat().st_size / 1024
                ok += 1
                print(f"[{i}/{len(urls)}] {url} → {target.name} ({kb:.0f} KB)")
                if save_source:
                    append_source(src_file, target.name, url, now)
            except Exception as e:
                fail += 1
                print(f"[{i}/{len(urls)}] 失败：{url}：{e}", file=sys.stderr)
        if save_source and ok:
            print(f"来源记录：{src_file.resolve()}")
        print(f"完成：成功 {ok}，失败 {fail}")
        return 0 if fail == 0 else 1

    # 批量模式：--dir 目录或 glob
    if args.batch_dir:
        batch_cfg = cfg.get("batch", {})
        recursive = args.recursive or bool(batch_cfg.get("recursive", False))
        overwrite = args.overwrite or bool(batch_cfg.get("overwrite", False))
        files = collect_md(args.batch_dir, recursive)
        if not files:
            sys.exit(f"没有找到 Markdown：{args.batch_dir}")
        if args.out:
            out_dir = Path(args.out)
            if out_dir.suffix.lower() == ".png":
                sys.exit("批量模式下 -o 请给输出目录，不要给文件名")
        else:
            out_dir = Path(
                os.environ.get("AIIMG_OUT_DIR") or cfg.get("output", {}).get("dir") or "."
            ).expanduser()
        print(f"批量处理 {len(files)} 个文件 → {out_dir}（递归：{'是' if recursive else '否'}）")
        ok = fail = 0
        for i, f in enumerate(files, 1):
            target = out_dir / (f.stem + ".png")
            if not overwrite:
                target = _unique_path(target)
            try:
                text = f.read_text(encoding="utf-8")
                if not text.strip():
                    print(f"[{i}/{len(files)}] 跳过空文件：{f.name}")
                    continue
                dpr_used = render_one(
                    cfg, theme, profile, text, f.parent, target,
                    width, dpr, theme_name, now,
                )
                ok += 1
                print(f"[{i}/{len(files)}] {f.name} → {target.name} (@{dpr_used}x)")
            except Exception as e:
                fail += 1
                print(f"[{i}/{len(files)}] 失败：{f.name}：{e}", file=sys.stderr)
        print(f"完成：成功 {ok}，失败 {fail}，输出目录 {out_dir.resolve()}")
        return 0 if fail == 0 else 1

    # 输入
    base_dir = Path.cwd()
    from_clipboard = not args.input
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

    out = Path(args.out) if args.out else build_output_path(cfg, profile, now)

    # 剪贴板来源：先把原始 Markdown 存下来（截图失败也不丢内容）
    md_saved = None
    if from_clipboard:
        md_saved = save_clipboard_md(cfg, text, profile, now, out, args.md_name or "")

    dpr_eff = render_one(
        cfg, theme, profile, text, base_dir, out, width, dpr, theme_name, now
    )

    kb = out.stat().st_size / 1024
    print(f"已生成：{out.resolve()}  ({kb:.0f} KB)")
    if md_saved:
        print(f"已保存 Markdown：{md_saved.resolve()}")
    print(f"来源：{src}｜配置组：{key}｜主题：{theme_name}｜宽度：{width}px @{dpr_eff}x")
    return 0


def _write_error_log():
    """意外报错时把完整 traceback 落到 ~/.config/aiimg/logs/，方便事后查"""
    import traceback

    tb = traceback.format_exc()
    try:
        log_dir = CONFIG_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / f"error-{datetime.now():%Y%m%d-%H%M%S}.log"
        log_path.write_text(tb, encoding="utf-8")
        print(f"出错，完整日志：{log_path}", file=sys.stderr)
    except Exception:
        log_path = None
    print(tb, file=sys.stderr)
    return log_path


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise  # 主动 sys.exit(提示信息) 不记日志
    except Exception:
        _write_error_log()
        sys.exit(1)
