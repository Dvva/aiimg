# -*- coding: utf-8 -*-
"""直连 Chromium DevTools 协议（CDP）的网页截图后端。

为什么需要它：Playwright 的 node driver 在 Termux/Android 上直接报
`Unsupported platform: android`，官方不支持，无法靠配置绕过。而 Termux
自带的 Chromium 可以 `--headless` + `--remote-debugging-port` 跑起来，
这里用 CDP 完成和 Playwright 后端同样的工作：

    打开分享页 → 隐藏外壳 → 找滚动容器 → 逐屏截图 → 按真实偏移拼接 → 裁白边

只依赖标准库（socket / json / urllib）和项目已有的 PIL，不新增安装依赖。
仅当 webshot 判定需要 CDP 后端时才 import 本模块。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from core.assets import find_browser
from core.images import count_content_rows, stitch_parts, trim_bottom

# 与 webshot.py 保持一致：伪装成桌面 Chrome，避免分享页走移动端布局
CHAT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
           "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# 和 webshot.CHAT_HIDE_CSS 保持一致（这里单独维护一份，避免循环 import）
CHAT_HIDE_CSS = """
html, body { background: #ffffff !important; }
nav, aside, header { display: none !important; }
form, #thread-bottom, [data-testid="composer"] { display: none !important; }
"""

CHAT_HIDE_TEXTS = ["这是共享 ChatGPT 聊天的副本", "举报对话"]


# ============================================================
# 极简 WebSocket 客户端（只实现 CDP 需要的那部分）
# ============================================================

class WebSocket:
    """文本帧 WebSocket 客户端；不支持压缩扩展，够 CDP 用。"""

    def __init__(self, url, timeout=120):
        if not url.startswith("ws://"):
            raise RuntimeError(f"只支持 ws:// 地址：{url}")
        rest = url[len("ws://"):]
        host_port, _, path = rest.partition("/")
        host, _, port = host_port.partition(":")
        self.host = host or "127.0.0.1"
        self.port = int(port or 80)
        self.path = "/" + path
        self.sock = socket.create_connection((self.host, self.port), timeout=timeout)
        self.sock.settimeout(timeout)
        self._handshake()
        self._buf = b""

    def _handshake(self):
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {self.path} HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("CDP 握手失败：连接被关闭")
            head += chunk
        first = head.split(b"\r\n", 1)[0].decode("latin-1")
        if "101" not in first:
            raise RuntimeError(f"CDP 握手失败：{first}")
        # 握手响应可能和第一帧挤在同一个 recv 里
        self._buf = head.split(b"\r\n\r\n", 1)[1]

    def _recv_exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("CDP 连接已断开")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def send(self, text):
        payload = text.encode("utf-8")
        header = bytearray([0x81])   # FIN + text
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + body)

    def recv(self):
        """返回一条完整文本消息；分片消息在这里拼好，ping 自动回 pong。"""
        parts = []
        while True:
            b1, b2 = self._recv_exact(2)
            fin = b1 & 0x80
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else None
            payload = self._recv_exact(length) if length else b""
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:            # close
                raise RuntimeError("CDP 连接被关闭")
            if opcode == 0x9:            # ping → pong
                self._send_control(0xA, payload)
                continue
            if opcode == 0xA:            # pong
                continue
            parts.append(payload)
            if fin:
                return b"".join(parts).decode("utf-8")

    def _send_control(self, opcode, payload):
        header = bytearray([0x80 | opcode])
        header.append(0x80 | len(payload))
        mask = os.urandom(4)
        header += mask
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + body)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


# ============================================================
# CDP 会话
# ============================================================

class Session:
    """一个 page target 的 CDP 会话；只同步调用，事件消息直接丢弃。"""

    def __init__(self, ws_url):
        self.ws = WebSocket(ws_url)
        self._id = 0

    def call(self, method, **params):
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message', msg['error'])}")
                return msg.get("result", {})
            # 其余是事件（Page.loadEventFired 等），这里不需要

    def evaluate(self, expression):
        r = self.call("Runtime.evaluate", expression=expression, returnByValue=True)
        if r.get("exceptionDetails"):
            detail = r["exceptionDetails"].get("text") or "JS 执行失败"
            raise RuntimeError(detail)
        return r.get("result", {}).get("value")

    def screenshot(self, path):
        data = self.call("Page.captureScreenshot", format="png", fromSurface=True)
        Path(path).write_bytes(base64.b64decode(data["data"]))


# ============================================================
# 启动 / 关闭 Chromium
# ============================================================

def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _http_json(port, path, method="GET", timeout=5):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def _wait_devtools(port, proc, timeout=40):
    """等 Chromium 把 DevTools 端口开起来；顺便发现进程提前退出。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Chromium 启动后立即退出（退出码 {proc.returncode}）")
        try:
            return _http_json(port, "/json/version")
        except (urllib.error.URLError, ConnectionError, OSError):
            time.sleep(0.4)
    raise RuntimeError("等 Chromium DevTools 端口超时")


def _launch(browser, port, profile_dir, width, height, proxy, log_path):
    args = [
        browser,
        "--headless=new",
        "--no-sandbox",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir}",
        f"--window-size={width},{height}",
        "about:blank",
    ]
    if proxy:
        args.insert(1, f"--proxy-server={proxy}")
    log = open(log_path, "wb")
    try:
        proc = subprocess.Popen(
            args, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    finally:
        log.close()
    return proc


def _kill(proc):
    if proc is None:
        return
    try:
        if os.name != "nt":
            os.killpg(os.getpgid(proc.pid), 15)
        else:
            proc.terminate()
    except OSError:
        pass
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        try:
            if os.name != "nt":
                os.killpg(os.getpgid(proc.pid), 9)
            else:
                proc.kill()
        except OSError:
            pass


# ============================================================
# 页面操作
# ============================================================

def _wait_for(cdp, expr, timeout=60, interval=0.5, label="页面元素"):
    """轮询 JS 表达式，直到返回真值；超时抛错。"""
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            last = cdp.evaluate(expr)
        except RuntimeError as e:
            last = f"ERR: {e}"
        if last:
            return True
        time.sleep(interval)
    raise RuntimeError(f"等待{label}超时（最后结果：{last}）")


def _crop_to_element(png_path, box, dpr):
    """整屏截图后按 main 的左右边界裁掉两侧留白（与 Playwright 版同一个思路）。"""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    x = max(0, int(box["x"] * dpr))
    w = int(box["width"] * dpr)
    with Image.open(png_path) as im:
        im = im.convert("RGB")
        if w > 10 and x + w <= im.width:
            im.crop((x, 0, x + w, im.height)).save(png_path)


def _load_cookies(cookie_file):
    """复用 webshot 的 Netscape 解析，再转成 CDP 的 cookie 结构。"""
    from core.webshot import load_netscape_cookies

    out = []
    for c in load_netscape_cookies(cookie_file):
        item = {"name": c["name"], "value": c["value"],
                "domain": c["domain"], "path": c["path"],
                "secure": bool(c.get("secure")), "httpOnly": bool(c.get("httpOnly"))}
        if c.get("expires"):
            item["expires"] = c["expires"]
        if c.get("sameSite"):
            item["sameSite"] = c["sameSite"]
        out.append(item)
    return out


# ============================================================
# 主流程
# ============================================================

def capture_chat_url(url, out_png, cfg, dpr, width, cookie_file=None):
    """CDP 版网页长图：打开页面 → 隐藏外壳 → 滚动分段截图 → 拼接裁白。"""
    from PIL import Image

    web = cfg.get("web", {})
    vh = int(web.get("viewport_height", 2400))
    overlap = int(web.get("overlap", 300))
    proxy = (web.get("proxy") or "").strip() or None
    retry = int(web.get("retry", 2))
    retry_delay = int(web.get("retry_delay", 30))
    bg = (255, 255, 255)

    browser = (web.get("cdp_browser") or "").strip() or find_browser()
    if not Path(browser).is_file():
        raise RuntimeError(f"找不到 Chromium：{browser}")

    tmp = Path(tempfile.mkdtemp(prefix="aiimg-cdp-"))
    profile_dir = tmp / "profile"
    log_path = tmp / "chromium.log"
    proc = None
    cdp = None
    try:
        port = _free_port()
        proc = _launch(browser, port, profile_dir, width + 100, vh, proxy, log_path)
        _wait_devtools(port, proc)

        # 启动时打开的 about:blank 就是我们要用的 page target
        pages = _http_json(port, "/json/list")
        page = next((p for p in pages if p.get("type") == "page"), None)
        if not page:
            raise RuntimeError("Chromium 没有可用的 page target")
        cdp = Session(page["webSocketDebuggerUrl"])

        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Network.enable")
        cdp.call("Emulation.setDeviceMetricsOverride",
                 width=width + 100, height=vh, deviceScaleFactor=dpr, mobile=False)
        cdp.call("Network.setUserAgentOverride", userAgent=CHAT_UA)

        if cookie_file:
            cookies = _load_cookies(cookie_file)
            if cookies:
                cdp.call("Network.setCookies", cookies=cookies)
                print(f"cookie：{len(cookies)} 条已注入", file=sys.stderr)

        # 打开页面；限流时页面是「有文字、没画出来」的空壳，靠像素探针识别重试
        for attempt in range(retry + 1):
            r = cdp.call("Page.navigate", url=url)
            if r.get("errorText"):
                raise RuntimeError(f"打开页面失败：{r['errorText']}")
            try:
                _wait_for(cdp, "document.readyState === 'complete'", timeout=90)
                _wait_for(cdp, "!!document.querySelector('main')", timeout=60,
                          label="页面正文 main")
            except RuntimeError:
                raise RuntimeError("页面没有渲染出 main，可能被风控或链接失效")
            time.sleep(8)

            # 注入 CSS 隐藏外壳 + 限制正文宽度
            css = json.dumps(
                CHAT_HIDE_CSS + f"main{{margin:0 auto!important;max-width:{width}px!important}}"
            )
            cdp.evaluate(
                "(() => { const s = document.createElement('style');"
                f"s.textContent = {css}; document.head.appendChild(s); return true; }})()"
            )
            # 按文字隐藏提示条（选最小容器，避免连带正文）
            texts = json.dumps(CHAT_HIDE_TEXTS, ensure_ascii=False)
            cdp.evaluate(
                "((texts) => { for (const t of texts) {"
                " const els = [...document.querySelectorAll('div,p,span')].filter("
                "  e => e.innerText && e.innerText.includes(t) &&"
                "       ![...e.children].some(c => c.innerText && c.innerText.includes(t)));"
                " for (const n of els) n.style.display = 'none'; } return true; })"
                f"({texts})"
            )
            time.sleep(1.5)

            probe = tmp / f"probe{attempt}.png"
            cdp.screenshot(probe)
            rows = count_content_rows(probe)
            if rows > 800:
                break
            if attempt >= retry:
                raise RuntimeError(f"页面只有 {rows} 行内容（疑似限流），请隔几分钟再试")
            print(f"页面内容太少（{rows} 行，疑似限流），{retry_delay}s 后重试 "
                  f"{attempt + 1}/{retry}", file=sys.stderr)
            time.sleep(retry_delay)

        # 找最大滚动容器
        info = cdp.evaluate(
            """(() => {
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
            })()"""
        )

        box = cdp.evaluate(
            "(() => { const el = document.querySelector('main'); if (!el) return null;"
            " const r = el.getBoundingClientRect();"
            " return {x: r.x, y: r.y, width: r.width, height: r.height}; })()"
        )

        parts = []
        offs = []
        if info:
            total, ch = info["sh"], info["ch"]
            step = max(600, ch - overlap)
            max_y = max(0, total - ch)
            y, idx = 0, 0
            last_scroll = -1
            while True:
                actual = cdp.evaluate(
                    "((y) => { const s = document.querySelector('[data-scroller]');"
                    " if (!s) return -1; s.scrollTop = y; return s.scrollTop; })"
                    f"({y})"
                )
                time.sleep(0.7)
                if idx and actual == last_scroll:
                    break
                last_scroll = actual
                offs.append(max(0, int(actual * dpr)))
                pth = tmp / f"part{idx}.png"
                cdp.screenshot(pth)
                if box:
                    _crop_to_element(pth, box, dpr)
                parts.append(pth)
                if idx >= 80 or y >= max_y:
                    break
                y = min(y + step, max_y)
                idx += 1
        else:
            pth = tmp / "part0.png"
            cdp.screenshot(pth)
            if box:
                _crop_to_element(pth, box, dpr)
            parts.append(pth)
            offs.append(0)

        canvas = stitch_parts(parts, overlap * dpr, bg, offsets=offs)
        canvas = trim_bottom(canvas, bg)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_png)
        canvas.close()
    except Exception:
        # 失败时把 Chromium 日志带上，方便在手机上排障
        try:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
            if tail.strip():
                print("Chromium 日志（尾部）：\n" + tail, file=sys.stderr)
        except OSError:
            pass
        raise
    finally:
        if cdp:
            cdp.ws.close()
        _kill(proc)
        shutil.rmtree(tmp, ignore_errors=True)
