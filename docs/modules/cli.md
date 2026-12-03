# core/cli.py

## 一句话

命令行入口：参数解析、三种模式（网页来源 / 批量 / 单篇）的主流程、读剪贴板、错误日志。

## 职责

- 定义全部命令行参数（与 README 一致）
- 读输入：文件 / stdin / 剪贴板（配置命令 > Termux API > Windows 原生 > tkinter）
- 分发三种模式，汇总成功/失败数
- 意外异常写 `~/.config/aiimg/logs/error-*.log`

## 依赖

外部：`argparse`、`os`、`shutil`、`subprocess`、`sys`、`datetime`、`pathlib`
内部：`config`、`output`、`profiles`、`shots.render_one`、`brandbar.add_brand_bars`、`webshot`

## 公开接口

| 函数 | 说明 |
|---|---|
| `run()` | 脚本入口；`SystemExit` 透传，其它异常写日志后返回 1 |
| `main()` | 完整流程，返回退出码 |
| `read_clipboard(cfg)` | 多级回退读取，失败给出可操作提示 |
| `_win_clipboard_text()` | Windows ctypes 原生读剪贴板 |
| `_write_error_log()` | 写 traceback 到日志目录 |

## 调用方

`aiimg.py`（薄壳）只调 `run()`。

## 坑 / 注意

- Windows 下优先 ctypes 读剪贴板：tkinter 在 MINGW64 启动的 Python 里可能拿不到剪贴板，且对「剪贴板里是图片」的判断不准。
- 网页模式里单条失败不中断整批，最后打印成功/失败数。
- `--out` 在网页/批量模式是**目录**，在单篇模式是**文件**，传入 `.png` 时按文件名处理。
- 批量模式传 `-o xxx.png` 会直接报错提示给目录。
- 异常日志只对「非 SystemExit」生效（主动 `sys.exit(提示)` 不写日志）。

## 测试

```bash
aiimg --help
aiimg preview/sample_short.md -o /tmp/a.png
aiimg --dir preview -o /tmp/out
aiimg --chat-url <链接> --no-source -o /tmp/w.png
```
