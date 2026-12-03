#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aiimg - 把 Markdown / 剪贴板内容生成分享图（命令行工具）

实现按职责拆在 core/ 下：
    cli.py      参数解析与主流程（三种模式：网页来源 / 批量 / 单篇）
    render.py   Markdown → HTML、模板占位符、页面组装
    shots.py    本地 HTML 截图、按高度自适应、超长分段拼接
    webshot.py  网页分享页截图（Playwright + cookie）
    output.py   输出路径、唯一文件名、剪贴板 Markdown 存档
    assets.py   浏览器查找、logo / 图片转 data URI
    config.py   配置目录与默认模板
用法见 README.md。
"""

import sys

from core.cli import run

if __name__ == "__main__":
    sys.exit(run())
