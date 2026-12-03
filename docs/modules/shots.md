# core/shots.py

## 一句话

本地 HTML 截图链路：headless Chrome 出图、按内容高度自适应、超长内容分段拼接。

## 职责

- `screenshot`：调浏览器 `--headless=new --screenshot`，轮询等文件落盘（Chrome 启动器会先退出）
- `capture_page`：内容贴底就加高重截，直到截全或到单张上限
- `stitch_segments`：超长时按段渲染（`margin-top:-offset`）再拼接，切点对齐空白行
- `render_one`：把「Markdown → HTML → 截图 → 裁剪」串起来

## 依赖

外部：`shutil`、`subprocess`、`sys`、`tempfile`、`time`、`pathlib`、`PIL`
内部：`assets.find_browser`、`images`（`crop_png`/`find_cut_row`/`page_bbox`）、`render`（`build_html`/`md_to_html`）

## 公开接口

| 函数 | 说明 |
|---|---|
| `screenshot(html_path, out_png, width, dpr, height)` | 截一张；失败重试 2 次后抛 `RuntimeError` |
| `capture_page(html_path, png_tmp, width, dpr, max_phys=None)` | 返回 `(w, h, bbox, 是否截全)` |
| `stitch_segments(html_text, tmp_dir, width, dpr, seg_h, page_bg, bottom_margin)` | 返回 `(拼接图路径, 总高)` |
| `render_one(cfg, theme, profile, text, base_dir, out, width, dpr, theme_name, now)` | 返回实际使用的 dpr |

## 调用方

`cli.py`（`render_one`）

## 坑 / 注意

- Chrome 截图是**异步落盘**：启动器退出 ≠ 文件写好，必须轮询（最多 30s）。
- 单张上限：2x 时 30000 物理像素，1x 时 60000；超出且 `stitch=false` 时可能截断（会打印警告）。
- `stitch_segments` 最多 80 段；切点找不到空白行就硬切。
- 临时目录用 `tempfile.mkdtemp`，`finally` 里清理。

## 测试

```bash
aiimg preview/sample_short.md -o /tmp/a.png     # 单张 2160×1916
aiimg preview/sample.md -o /tmp/b.png           # 2160×29739，自适应加高
# 内容×2 → 触发「内容超长，改为分段截图后拼接」
```
