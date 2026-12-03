# core/config.py

## 一句话

配置与主题的唯一入口：配置目录、5 份默认模板、TOML 读取、主题/配置组加载。

## 职责

- 定义配置目录（默认 `~/.config/aiimg`，`AIIMG_HOME` 可覆盖）
- 内嵌首次运行要生成的默认文件（config.toml / theme.toml / template.html / style.css / deepseek.svg）
- 读 TOML，格式错时给**行号 + 可读提示**，不抛 traceback
- 列主题

## 依赖

外部：`os`、`re`、`sys`、`pathlib`、`tomllib`（<3.11 回退 `tomli`）
内部：无

## 公开接口

| 名称 | 说明 |
|---|---|
| `CONFIG_DIR` | 配置根目录（Path） |
| `DEFAULT_CONFIG/THEME/TEMPLATE/CSS/LOGO` | 默认模板字符串 |
| `_ensure_config()` | 配置不存在时生成一套默认文件 |
| `load_toml(path)` | 读 TOML；`TOMLDecodeError` 转成带行号的中文提示 |
| `load_config()` | 读 `CONFIG_DIR/config.toml` |
| `load_theme(name)` | 读 `CONFIG_DIR/themes/<name>/theme.toml` |
| `list_themes()` | 打印可用主题 |

## 调用方

`cli.py`（全部）、`assets.py`（`CONFIG_DIR`）、`render.py`（`CONFIG_DIR`）

## 坑 / 注意

- TOML 里 Windows 路径必须写双反斜杠；`load_toml` 会检测单反斜杠并直接提示改法。
- 默认配置字符串里有 `{brand}` 之类占位符（给文件名模板用），修改时别被格式化逻辑误伤。
- 主题目录结构固定：`themes/<name>/{theme.toml,template.html,style.css}`，缺一个就报错。

## 测试

```bash
python -c "from core.config import load_config; print(load_config()['general'])"
aiimg --list-themes
```
