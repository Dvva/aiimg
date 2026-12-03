# core/assets.py

## 一句话

素材层：找浏览器、定位 logo、把 SVG / 图片转成 data URI。

## 职责

- 在多个已知路径与 `shutil.which` 结果里找 Chrome / Edge / Chromium
- 把配置里的 logo 写法（绝对路径 / `./themes/` 相对 / `themes/logo/` 简写）解析成真实文件
- SVG 单色染色后转 data URI；普通图片按 MIME 转 data URI
- 找不到 logo 时返回空串（由模板 CSS 隐藏）

## 依赖

外部：`base64`、`mimetypes`、`re`、`shutil`、`sys`、`pathlib`
内部：`config.CONFIG_DIR`

## 公开接口

| 名称 | 说明 |
|---|---|
| `BROWSER_PATHS` | 常见浏览器绝对路径列表（Win / Linux / Termux） |
| `find_browser()` | 返回可用浏览器路径；都没有则 `sys.exit` |
| `resolve_logo_path(spec)` | 解析 logo 规格为 Path 或 `None` |
| `svg_to_data_uri(svg_path, color)` | 单色 SVG 染色 + base64 |
| `file_to_data_uri(path)` | 任意文件按 MIME 转 data URI |
| `logo_to_uri(spec, accent)` | 组合：SVG 走染色，其它走文件 |

## 调用方

`render.py`（`logo_to_uri`、`file_to_data_uri`）、`shots.py`（`find_browser`）、`brandbar.py`（`logo_to_uri`）

## 坑 / 注意

- SVG 里 `currentColor` 会被替换成品牌色；已有 `fill=` 的原样保留。
- `find_browser` 找不到浏览器直接退出——本地截图是主路径，不降级。
- Termux 的浏览器路径写在 `BROWSER_PATHS` 里，别指望 `which` 一定有。

## 测试

```bash
python -c "from core.assets import find_browser; print(find_browser())"
aiimg --list-profiles   # 走 logo_to_uri，能出图说明 logo 解析正常
```
