# -*- coding: utf-8 -*-
"""配置与主题：默认模板、TOML 读取、主题与配置组加载。

只依赖标准库；配置目录默认 ~/.config/aiimg，可用 AIIMG_HOME 覆盖。
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    import tomli as tomllib  # type: ignore

# 配置目录：默认 ~/.config/aiimg，可用 AIIMG_HOME 覆盖
CONFIG_DIR = Path(os.environ.get("AIIMG_HOME", str(Path.home() / ".config" / "aiimg")))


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
# 网页截图后端：auto = Termux 自动用系统 Chromium，其他平台用 Playwright
#   playwright = 强制 Playwright；cdp = 强制走 Chromium DevTools 协议
# Termux/Android 上 Playwright 官方不支持，auto 会自动切到 cdp
backend = "auto"
# CDP 后端用的 Chromium 路径；留空 = 自动查找（Termux 下一般是 chromium-browser）
cdp_browser = ""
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
# 是否给成图叠品牌条（顶部 logo+品牌名 / 底部时间+来源）
apply_brand = true
# 品牌条背景色；留空 = 跟随主题 bg
brand_bg = ""
# 品牌条底部是否显示来源网址（默认只显示时间，不显示网址）
brand_url = false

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


def list_themes():
    themes_dir = CONFIG_DIR / "themes"
    names = sorted(d.name for d in themes_dir.iterdir() if (d / "theme.toml").exists())
    print("可用主题：")
    for n in names:
        print(f"  {n}")
