# core/cdp.py

## 一句话

网页来源的备用后端：直连系统 Chromium 的 DevTools 协议（CDP）完成「打开 → 隐藏外壳 → 滚动分段截图 → 拼接」，让 Termux/Android 不依赖 Playwright。

## 职责

- 启动 headless Chromium（独立 `--user-data-dir`、随机端口、可带代理）
- 等 DevTools 端口就绪，接管启动时的 `about:blank` page target
- 极简 WebSocket 客户端（标准库实现，不新增依赖）
- 设置视口 / DPR / UA，注入 cookie
- 与 Playwright 版一致的：隐藏外壳 CSS、按文字隐藏提示条、像素探针判空壳、找滚动容器、按真实 `scrollTop` 拼接
- 退出时杀掉整个进程组并清理临时目录

## 依赖

外部：`socket`、`struct`、`subprocess`、`urllib`、`tempfile`、`PIL`（延迟）
内部：`assets.find_browser`、`images`（`count_content_rows`、`stitch_parts`、`trim_bottom`）、`webshot.load_netscape_cookies`（延迟，函数内 import 避免循环依赖）

## 公开接口

| 函数 / 类 | 说明 |
|---|---|
| `capture_chat_url(url, out_png, cfg, dpr, width, cookie_file=None)` | 主流程，写到 `out_png`；签名与 `webshot.capture_chat_url` 一致 |
| `WebSocket(url)` | 极简文本帧 WebSocket 客户端（握手 / 发送 / 接收 / ping 回 pong） |
| `Session(ws_url)` | CDP 会话：`call(method, **params)`、`evaluate(expr)`、`screenshot(path)` |

## 调用方

`webshot.capture_chat_url`：`[web].backend = auto` 且判定为 Termux 时转发到本模块。
`[web].backend = cdp` 可在任何平台强制使用（PC 上也可用来验证）。

## 坑 / 注意

- **Termux 上 Playwright 不可用**：node driver 直接报 `Unsupported platform: android`；`PLAYWRIGHT_NODEJS_PATH` 只能绕过第一个错，接着还是这个错。不要试图 patch。
- **Chromium 必须带 `--no-sandbox`**（Android 上无法创建沙箱），并给独立的 `--user-data-dir`，否则会和用户日常浏览器抢单实例。
- **事件消息要丢弃**：`Session.call` 只等自己 id 的响应，其余（`Page.loadEventFired` 等）不缓存；不要假设事件顺序。
- **截图是视口尺寸**：`Page.captureScreenshot` 默认 `fromSurface=true`，拿到的是当前视口；分段靠滚动容器 `scrollTop` + 记录真实偏移。
- **滚动到底会被夹住**：连续两次 `scrollTop` 相同即视为到底，必须 break，否则整段重复。
- **进程组**：Chromium 会 fork 子进程，`start_new_session=True` + `os.killpg` 才能收干净。
- **端口竞争**：`_free_port()` 先绑再放，理论上存在竞态；失败时重跑一次即可。
- **中文日志**：失败时把 `chromium.log` 尾部打到 stderr，手机上没有 strace 也能看到原因。

## 测试

```bash
# PC 上强制走 CDP（本地文件页面）
python -c "from core.cdp import capture_chat_url; ..."
# 手机
ssh android 'cd ~/aiimg && python3 aiimg.py --chat-url <链接> -o /tmp/x.png'
```
