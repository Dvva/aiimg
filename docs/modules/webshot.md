# core/webshot.py

## 一句话

网页来源链路入口：选择后端（Playwright / CDP）→ 打开分享页 → 隐藏外壳 → 逐屏滚动截图 → 按真实偏移拼接 → 裁白。

## 职责

- 按 `[web].backend`（auto / playwright / cdp）选后端；auto 下 Termux 走 `core/cdp.py`
- 延迟导入 Playwright（只有真正走 Playwright 时才需要）
- 解析 Netscape cookie 文件（处理 `__Host-` / `__Secure-` 的强制要求）
- 注入 CSS 隐藏侧栏 / 顶栏 / 输入框；按文字隐藏提示条
- 像素探针判断限流空壳，退避重试
- 找滚动容器，逐屏截 `main`，记录每段真实 `scrollTop`
- 批量读链接清单、写来源记录

## 依赖

外部：`os`、`shutil`、`sys`、`tempfile`、`time`、`pathlib`、`PIL`（延迟）、Playwright（延迟）
内部：`images`（`count_content_rows`、`stitch_parts`、`trim_bottom`）、`cdp`（延迟，Android 后端）

## 公开接口

| 函数 | 说明 |
|---|---|
| `_import_playwright()` | 缺包时给出安装命令并退出 |
| `_is_termux()` | 判断是否 Termux（Playwright 不支持 Android） |
| `_use_cdp(web)` | 按 `[web].backend` 决定后端；auto 下 Termux → cdp |
| `load_netscape_cookies(path)` | 返回 Playwright cookie 列表 |
| `shot_element(page, selector, path, dpr=1)` | 截整屏后按元素左右边界裁剪（避开两个 Playwright 坑） |
| `capture_chat_url(url, out_png, cfg, dpr, width, cookie_file=None)` | 主流程，写到 `out_png`；必要时转 `core/cdp.py` |
| `collect_links(target)` | 读链接清单（文件或目录） |
| `append_source(target, image_name, url, now)` | 追加一行来源记录 |

## 调用方

`cli.py`（`capture_chat_url`、`collect_links`、`append_source`）

## 坑 / 注意

- **`locator.screenshot()` 会先 scrollIntoView**，把滚动位置弄乱 → 白图；**`page.screenshot(clip=...)` 在 2x 下只截顶部一条**。所以只能整屏截图 + PIL 裁左右。
- 限流空壳有 DOM、有 innerText，但整页没画出来 → 用 `count_content_rows > 800` 判定。
- 滚动循环必须记录实际 `scrollTop`：滚到底后浏览器会夹住数值，继续截就是同一屏（曾导致整段重复）。
- `__Secure-` 前缀必须 `secure=True`；`__Host-` 还要 domain 去点、path=/。
- `main` 是 flex 锁高，`style.height=auto` 无效；靠视口高度 + 滚动容器解决。

## 测试

```bash
aiimg --chat-url <公开分享链接> -o /tmp/web.png
# 检查：尺寸、首尾内容、是否存在重复段落
```
