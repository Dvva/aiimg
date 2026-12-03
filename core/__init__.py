# -*- coding: utf-8 -*-
"""aiimg 内部模块包。

拆分原则：每个模块只依赖比自己更底层的模块，不出现循环依赖。

    images.py    纯 PIL 图像运算（无内部依赖）
    config.py    配置目录、默认模板、TOML / 主题加载（无内部依赖）
    profiles.py  配置组合并、按 key/别名查找、列表打印（无内部依赖）
    assets.py    浏览器查找、logo 定位、svg / 图片转 data URI
    render.py    模板占位符、Markdown → HTML、页面组装（依赖 assets / config）
    shots.py     本地 HTML 截图、按高度自适应、超长分段拼接（依赖 assets / images / render）
    webshot.py   网页分享页截图（Playwright + cookie + 分段拼接）
    brandbar.py  网页长图叠品牌条（顶部 logo/品牌名、底部时间+来源）
    output.py    输出路径、唯一文件名、剪贴板 Markdown 存档
    cli.py       参数解析与主流程（入口）
    aiimg.py     薄壳：只调 core.cli.run()
"""
__all__ = []
