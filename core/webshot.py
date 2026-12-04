# -*- coding: utf-8 -*-
"""网页来源截图：Playwright 打开分享页 → 隐藏外壳 → 分段滚动截图 → 拼接裁白。

与本地 HTML 截图（core/shots.py）分开：这条链路需要真实浏览器、cookie 和等待渲染。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from core.images import count_content_rows, stitch_parts, trim_bottom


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


def _is_termux():
    """Termux（Android）上 Playwright 的 node driver 报 Unsupported platform: android。"""
    return "com.termux" in os.environ.get("PREFIX", "") or Path(
        "/data/data/com.termux"
    ).is_dir()


def _use_cdp(web):
    """选择截图后端：[web].backend = auto / playwright / cdp。

    auto：Termux 走 CDP（系统 Chromium），其他平台走 Playwright。
    """
    backend = (web.get("backend") or "auto").strip().lower()
    if backend == "cdp":
        return True
    if backend == "playwright":
        return False
    return _is_termux()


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

    web = cfg.get("web", {})
    if _use_cdp(web):
        # Termux 等 Playwright 不可用的平台：用系统 Chromium 走 CDP
        from core.cdp import capture_chat_url as cdp_capture

        return cdp_capture(url, out_png, cfg, dpr, width, cookie_file)

    sync_playwright = _import_playwright()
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
            offs = []   # 每段对应的页面滚动位置（物理像素），拼接时按真实重叠裁
            if info:
                total, ch = info["sh"], info["ch"]
                step = max(600, ch - overlap)
                max_y = max(0, total - ch)   # 滚动容器能到的最大 scrollTop
                y, idx = 0, 0
                last_scroll = -1
                while True:
                    actual = page.evaluate(
                        "(y) => { const s = document.querySelector('[data-scroller]');"
                        "if (!s) return -1; s.scrollTop = y; return s.scrollTop; }", y)
                    page.wait_for_timeout(700)
                    if idx and actual == last_scroll:
                        break   # 滚不动了（已到底），再截就是同一屏重复
                    last_scroll = actual
                    offs.append(max(0, int(actual * dpr)))
                    pth = tmp / f"part{idx}.png"
                    shot_element(page, "main", pth, dpr)
                    parts.append(pth)
                    if idx >= 80 or y >= max_y:
                        break
                    y = min(y + step, max_y)
                    idx += 1
            else:   # 内容没超出视口，一张就够
                pth = tmp / "part0.png"
                shot_element(page, "main", pth, dpr)
                parts.append(pth)
                offs.append(0)

            browser.close()

        canvas = stitch_parts(parts, overlap * dpr, bg, offsets=offs)
        canvas = trim_bottom(canvas, bg)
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

