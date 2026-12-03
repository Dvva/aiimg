# core/profiles.py

## 一句话

配置组（品牌）的合并、查找与列表，纯 dict 操作。

## 职责

- 合并 `theme.toml` 与 `config.toml` 里的 `[profiles.*]`（config 优先）
- 按 key 或 alias 查找配置组
- 打印配置组列表

## 依赖

外部：无
内部：无

## 公开接口

| 函数 | 说明 |
|---|---|
| `get_profiles(cfg, theme)` | 合并两个来源的 profiles，返回 dict |
| `find_profile(profiles, name)` | 返回 `(key, profile)`；找不到返回 `(None, None)` |
| `list_profiles(profiles)` | 打印「key / 别名 / 名称」 |

## 调用方

`cli.py`

## 坑 / 注意

- 兼容旧格式：老版本把 profiles 写在 `theme.toml` 里，所以是「theme 打底、config 覆盖」。
- `find_profile` 先精确匹配 key，再匹配 alias 列表。

## 测试

```bash
aiimg --list-profiles          # 应列出 8 个组
aiimg -p gpt ...               # 别名命中 ChatGPT
```
