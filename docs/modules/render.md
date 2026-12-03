# core/render.py

## 一句话

渲染层：Markdown → HTML、模板占位符填充、把主题模板组装成完整页面。

## 职责

- `mistune` 渲染 Markdown（表格 / 删除线 / 任务列表）
- ` ```mermaid ` 代码块转成 `<div class="mermaid">`
- 本地图片内联成 data URI（离线可渲染），网络图片保留
- 字体值若是字体文件则生成 `@font-face`
- 把 `template.html` 的 `{{...}}` 占位符全部填掉

## 依赖

外部：`html`、`re`、`sys`、`pathlib`、`mistune`（延迟 import）
内部：`assets`（`file_to_data_uri`、`logo_to_uri`）、`config.CONFIG_DIR`

## 公开接口

| 名称 | 说明 |
|---|---|
| `_Safe(dict)` | 格式化时未知占位符原样保留（`{unknown}` 不被吃掉） |
| `convert_mermaid_blocks(html)` | 代码块 → mermaid div |
| `convert_local_images(html, base_dir)` | 本地图片 → data URI |
| `md_to_html(text)` | Markdown → HTML（含 mermaid 转换） |
| `fmt_template(tpl, values)` | `str.format_map(_Safe(values))` |
| `_font_face(name, value)` | 字体文件 → `@font-face` CSS，返回 `(family, css)` |
| `build_html(cfg, theme, profile, content_html, now, width, theme_name, base_dir)` | 组装最终页面 |

## 调用方

`shots.py`（`build_html`、`md_to_html`）、`output.py`（`fmt_template`）、`cli.py`（间接）

## 坑 / 注意

- **`{{content}}` 必须最后替换**，否则正文里的 `{{...}}` 会被模板替换逻辑误伤（注释已标注）。
- 本地图片内联失败只吞异常、保留原 src，不中断出图。
- `_Safe` 同时服务文件名模板（`{brand}_{date}`）与页脚文案，改动会影响两处。
- 字体路径用 `as_uri()`，Windows 盘符也能被 Chrome 正确加载。

## 测试

```bash
aiimg preview/sample_short.md -o /tmp/a.png   # 覆盖 md→html→模板全链路
aiimg preview/sample_mermaid.md               # 覆盖 mermaid 分支
```
