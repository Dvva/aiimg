# core/brandbar.py

## 一句话

给网页来源的长图补品牌条：顶部 logo + 品牌名，底部时间（可选来源网址）。

## 职责

- 用本地 Chrome 渲染两条 HTML（顶部 96px、底部 72px 逻辑高度），保证 SVG logo 与字体和主题一致
- 与正文纵向拼接，背景色可配（`[web] brand_bg`，留空跟随主题 `bg`）
- 网址默认不显示（`[web] brand_url = false`）

## 依赖

外部：`html`、`tempfile`、`pathlib`、`PIL`
内部：`assets.logo_to_uri`、`shots.screenshot`

## 公开接口

| 函数 | 说明 |
|---|---|
| `add_brand_bars(png_path, cfg, theme, profile, url, now, width, dpr)` | 原地在图片顶部/底部拼品牌条 |

内部：`_bar_html(...)` 生成顶部/底部两种条。

## 调用方

`cli.py`（网页模式，`apply_brand` 为 true 时）

## 坑 / 注意

- 不能直接用 PIL 画字/画 SVG：没有字体回退、也没有 SVG 渲染，所以条子必须交给 Chrome。
- 条子高度按逻辑像素定义、乘 dpr；背景色必须与主题 `bg` 一致，否则顶部会出现色带。
- 品牌名与 URL 都要 `html.escape`，避免注入/破版。
- 字体取 profile > theme > config 的 `cjk`/`latin`，与 `render.build_html` 同一套优先级。

## 测试

```bash
aiimg --chat-url <链接> -o /tmp/b.png
# 裁顶部 300px / 底部 300px 看 logo、品牌名、时间、无网址
```
