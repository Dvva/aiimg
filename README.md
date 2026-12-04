# aiimg

把 Markdown 或剪贴板内容生成一张分享图（命令行工具），风格参照 AI App 的分享长图。

![示例 - DeepSeek](preview/v2_deepseek.png)

## 特性

- 默认读剪贴板，也可读文件 / stdin
- 配置组一键切换品牌：DeepSeek / ChatGPT / Claude / Gemini，以及评论区 / 推文 / 博客 / 问答
- logo 直接放图片：图标自动配品牌名，宽图（带文字的整图 logo）原样显示
- Markdown：标题、列表、表格、代码块、引用、链接
- 图片：本地图片自动内联（离线可用），网络图片直接加载
- Mermaid 流程图 / 时序图自动渲染
- 2x 超采样截图，文字清晰
- 网页来源：把在线分享页（ChatGPT 等）直接截成干净长图，支持单个链接或链接清单批量
- 超长内容自动分段截图再拼接，完整且保持清晰度
- 主题和配置在用户目录，改配置即可换样式

![示例 - Mermaid](preview/v2_mermaid.png)

## 安装

需要 Python 3.11+、Google Chrome 或 Microsoft Edge。

```bash
pip install pillow mistune
```

网页来源截图（`--chat-url` / `--chat-file`）额外需要 Playwright：

```bash
pip install playwright
playwright install chrome
```

不用网页来源就不必装 Playwright。

仓库自带 `config.toml` 和 `themes/`（含 logo 和 mermaid），复制到配置目录即可：

```bash
mkdir -p ~/.config/aiimg
cp -r config.toml themes ~/.config/aiimg/
```

Windows 配置目录是 `C:\Users\<你>\.config\aiimg\`。

> 图片大小全部交给 CSS（固定高度 + 宽度自适应），程序不会修改图片尺寸。
> 品牌区、底部的 HTML 结构都写在模板里，程序只做内容替换；没有 logo 时模板里的空值会被 CSS 隐藏。
> 首次运行（配置不存在）会自动在配置目录生成一份默认配置，直接跑就能出图。

## 安装为命令

### Windows（git bash）

```bash
mkdir -p ~/bin
cp packaging/aiimg_gitbash ~/bin/aiimg
chmod +x ~/bin/aiimg
echo 'export PATH="$HOME/bin:$PATH"' >> ~/.bashrc   # 已有则跳过
```

### Termux（手机）

```bash
mkdir -p ~/bin
cp packaging/aiimg_termux ~/bin/aiimg
chmod +x ~/bin/aiimg
echo 'export PATH="$HOME/bin:$PATH"' >> ~/.zshrc    # Termux 默认 zsh
```

之后两端都直接敲 `aiimg`。

手机端也可以直接 `git clone` 本仓库，在仓库目录里跑 `python aiimg.py`：`core/` 包与 `aiimg.py` 同级，无需额外安装。

网页来源（`--chat-url`）在手机端不依赖 Playwright：Termux 上 Playwright 官方不支持 Android，
`[web].backend = "auto"` 会自动改用系统 Chromium 的 DevTools 协议截图，先装浏览器即可：

```bash
pkg install chromium
```

## 用法

```bash
aiimg                       # 读剪贴板，默认 DeepSeek
aiimg answer.md             # 读 Markdown 文件
aiimg - < answer.md         # 读 stdin
aiimg -p gpt                # ChatGPT 配置组（别名）
aiimg -p cm                 # 评论区（无 logo）
aiimg -o out.png            # 指定输出
aiimg --list-profiles       # 列出配置组
aiimg --list-themes         # 列出主题

# 网页来源：把分享页截成干净长图
aiimg --chat-url https://chatgpt.com/s/xxxx
aiimg --chat-file links.txt                 # 一行一个 URL，# 开头为注释
aiimg --chat-url URL --cookie-file c.txt    # 带 cookie（cred 可导出 Netscape 格式）
aiimg --chat-url URL --no-source            # 不把来源追加到记录文件

# 批量处理本地 Markdown
aiimg --dir notes/            # 目录下的 *.md
aiimg --dir 'notes/*.md'      # 也吃 glob
aiimg --dir notes/ --recursive --overwrite
```

## 配置

所有配置项都有中文注释，直接看 `config.toml` 和 `themes/default/theme.toml` 即可，不需要另外的文档。

- `[general]` 默认主题 / 配置组 / 倍率 / 宽度
- `[output]` 输出目录和文件名模板（`{brand}` `{date}` `{time}`）
- `[fonts]` 中英文字体，可填系统字体名或字体文件路径
- `[profiles.*]` 配置组：`logo`、`theme`、`accent`、`tagline`、字体覆盖
- `[web]` 网页来源截图：`width`、`viewport_height`、`overlap`、`browser_channel`、`backend`、`cdp_browser`、`proxy`、`cookie_file`、`save_source`、`source_file`、`retry`、`retry_delay`
- `[batch]` 批量模式：`recursive`、`overwrite`
- `[clipboard]` 剪贴板读取命令，以及是否把内容另存 Markdown
- `[screenshot]` 单张高度上限、是否分段拼接、分段高度、是否自动降倍率

配置组可以指定 `theme = "current"`（沿用当前主题）或具体主题名，切换品牌时只改 logo / 配色 / 文案。

## 目录结构

```
~/.config/aiimg/
├─ config.toml
└─ themes/
   ├─ default/
   │  ├─ theme.toml       # 布局 / 底部 / 字体
   │  ├─ template.html    # 页面模板
   │  └─ style.css        # 样式
   ├─ logo/               # 品牌图片（图标或带文字的整图）
   │  ├─ deepseek.svg
   │  ├─ openai.svg
   │  ├─ claude.svg
   │  └─ googlegemini.svg
   └─ vendor/
      └─ mermaid.min.js   # 本地 mermaid，离线渲染
```

## 源码结构

`aiimg.py` 是 21 行薄壳，实现按职责拆在 `core/`（上层只依赖下层，无循环依赖）：

| 模块 | 职责 |
|---|---|
| `core/cli.py` | 参数解析与主流程（网页来源 / 批量 / 单篇三种模式） |
| `core/render.py` | Markdown → HTML、模板占位符、页面组装 |
| `core/shots.py` | 本地 HTML 截图、按高度自适应、超长分段拼接 |
| `core/webshot.py` | 网页分享页截图（Playwright + cookie + 分段拼接） |
| `core/brandbar.py` | 网页长图叠品牌条（顶部 logo/品牌名、底部时间） |
| `core/output.py` | 输出路径、唯一文件名、剪贴板 Markdown 存档 |
| `core/assets.py` | 浏览器查找、logo / 图片转 data URI |
| `core/config.py` | 配置目录与默认模板 |
| `core/profiles.py` | 配置组合并、按 key/别名查找、列表 |
| `core/images.py` | 纯 PIL 图像运算（裁白边 / 切点 / 拼接） |

详细文档：

- [设计文档](docs/设计.md)：分层与依赖方向、三种模式的数据流、关键决策、已知限制
- [模块文档](docs/modules/)：每个模块的职责、接口、调用方与坑

## 自定义主题

复制 `themes/default/` 为 `themes/<名字>/`，修改 `style.css` 和 `theme.toml`，然后：

```bash
aiimg -t <名字>
```

或修改 `config.toml` 里的 `[general].theme`。

## 开源协议

MIT
