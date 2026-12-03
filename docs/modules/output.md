# core/output.py

## 一句话

输出层：文件名模板、输出路径、唯一文件名、剪贴板 Markdown 存档、批量收集 md。

## 职责

- 按 `[output] filename` 模板生成输出路径（支持 `{brand}` `{date}` `{time}` `{timestamp}` `{title}`）
- 同名文件自动改名 `(2)(3)…`（批量模式不覆盖）
- 从剪贴板读到内容时，把原文另存一份 `.md`（失败不中断出图）
- 收集批量模式的 Markdown 文件（目录或 glob）

## 依赖

外部：`os`、`sys`、`pathlib`
内部：`render.fmt_template`

## 公开接口

| 函数 | 说明 |
|---|---|
| `collect_md(target, recursive)` | 目录 / glob / 单文件 → 文件列表 |
| `_name_values(profile, now)` | 文件名模板占位符取值 |
| `build_output_path(cfg, profile, now)` | 按模板生成输出路径 |
| `_unique_path(path)` | 已存在则追加 `(2)(3)…` |
| `save_clipboard_md(cfg, text, profile, now, out_path, md_name="")` | 另存 md，返回路径或 None |

## 调用方

`cli.py`

## 坑 / 注意

- `save_clipboard_md` 只在**剪贴板来源**时被调用（文件输入有原文件，网页来源没有 markdown 原文）。
- 保存失败会依次换文件名、换到 home 目录重试，全失败只警告。
- 输出目录支持 `~` 展开；`AIIMG_OUT_DIR` 环境变量优先于配置。

## 测试

```bash
aiimg preview/sample_short.md -o /tmp/x.png
aiimg --dir preview -o /tmp/out        # 批量
```
