# core/images.py

## 一句话

纯图像运算层：裁白、找切点、清点内容行、按偏移拼接。只依赖 PIL，不依赖任何内部模块。

## 职责

- 从截图中找出内容包围盒、裁掉底部空白
- 判断某一行是否整行背景色（找分段切点用）
- 把多张分段截图纵向拼成一张（支持按真实滚动偏移裁剪）
- 数「非背景行数」，用于判断网页是否被限流成空壳

## 依赖

外部：`PIL`（函数内延迟 import）、`pathlib`
内部：无

## 公开接口

| 函数 | 说明 |
|---|---|
| `page_bbox(png_path, bg=None)` | 返回 `(宽, 高, 内容包围盒)`；`bg` 不传则取最后一行像素 |
| `crop_png(png_path, bottom_margin)` | 原地裁掉底部空白（保留 margin） |
| `find_cut_row(im, bg, start_y, min_y)` | 从 `start_y` 往上找第一行纯背景，作为分段切点 |
| `trim_bottom(canvas, bg, pad=24)` | 返回裁掉底部空白的**新图**（不改入参） |
| `count_content_rows(path, bg, tol=6)` | 缩放 8 倍后数非背景行，返回估算的真实行数 |
| `stitch_parts(parts, overlap_px, bg, offsets=None)` | 纵向拼接；传 `offsets` 时按每段真实滚动位置裁剪重叠 |

## 调用方

- `shots.py`：`page_bbox`、`find_cut_row`、`crop_png`
- `webshot.py`：`count_content_rows`、`stitch_parts`、`trim_bottom`

## 坑 / 注意

- **页面左右各 1px 边线会被误判成内容**，所以 `_row_is_bg` 只采样中间 90%。
- `Image.MAX_IMAGE_PIXELS = None`：产物动辄数万像素高，必须关掉解压炸弹限制。
- `stitch_parts` 不传 `offsets` 时按固定 `overlap*2` 找切点；传了则按「上一段底部 − 本段顶部」的真实重叠裁，**网页链路必须传**，否则滚到底的重复屏会留在图里。
- 默认期望背景是纯色；深浅不一的渐变图会让切点判断失效（目前只用于分享图，可接受）。

## 测试

```python
page_bbox('a.png') → (2160, 1916, (0, 0, 2160, 1916-尾白))
stitch_parts(parts, 300, offsets=[0, 8400, 15600])  # 长度与 parts 一致
```
