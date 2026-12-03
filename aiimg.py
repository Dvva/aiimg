#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aiimg - 把 Markdown / 剪贴板内容生成分享图（命令行工具）

特点：
  - 默认读剪贴板，也可以读文件 / stdin
  - 配置组切换品牌（DeepSeek / ChatGPT / Claude / Gemini / 评论区 / 推文 / 博客 / 问答）
  - logo 直接放图片文件，HTML 自动留足空间（宽图自动识别为整图 logo）
  - Markdown 图片、Mermaid 图、表格、代码块都会渲染
  - 2x 超采样截图，文字清晰

用法示例：
    aiimg                      # 读剪贴板
    aiimg answer.md            # 读文件
    aiimg - < answer.md        # 读 stdin
    aiimg -p gpt               # 切换配置组（别名）
    aiimg -p cm                # 评论区（无 logo）
    aiimg -o out.png           # 指定输出路径
    aiimg --list-profiles      # 列出所有配置组
"""

import argparse
import base64
import html
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from core.images import (
    count_content_rows,
    crop_png,
    find_cut_row,
    page_bbox,
    stitch_parts,
    trim_bottom,
)

from core.config import (
    CONFIG_DIR,
    _ensure_config,
    list_themes,
    load_config,
    load_theme,
)
from core.assets import find_browser
from core.render import build_html, fmt_template, md_to_html
from core.profiles import find_profile, get_profiles, list_profiles
from core.shots import render_one
from core.webshot import append_source, capture_chat_url, collect_links

def read_clipboard(cfg):
    """读剪贴板：配置命令 > Termux API > tkinter"""
    cmd = (cfg.get("clipboard", {}).get("command") or "").strip()
    if cmd:
        out = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            return out.stdout
        sys.exit(f"剪贴板命令失败：{out.stderr.strip()}")

    if shutil.which("termux-clipboard-get"):
        out = subprocess.run(["termux-clipboard-get"], capture_output=True, text=True, timeout=15)
        if out.returncode == 0:
            return out.stdout

    try:
        import tkinter

        root = tkinter.Tk()
        root.withdraw()
        try:
            return root.clipboard_get()
        finally:
            root.destroy()
    except Exception:
        pass

    sys.exit("无法读取剪贴板：请安装 Termux:API，或把内容保存成文件再传入")


def collect_md(target, recursive):
    """批量模式收集 Markdown：target 可以是目录，也可以是 *.md 这类 glob"""
    if any(ch in target for ch in "*?["):
        files = sorted(Path().glob(target))
    else:
        p = Path(target)
        if p.is_file():  # 单个文件也允许
            return [p] if p.suffix.lower() == ".md" else []
        if not p.is_dir():
            sys.exit(f"找不到目录：{p}")
        files = sorted(p.rglob("*.md") if recursive else p.glob("*.md"))
    return [f for f in files if f.is_file() and f.suffix.lower() == ".md"]


def _name_values(profile, now):
    """文件名模板占位符取值：{brand} {date} {time} {timestamp} {title}"""
    brand = profile.get("label") or "AI"
    return {
        "brand": brand,
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H%M"),
        "timestamp": now.strftime("%Y%m%d%H%M%S"),
        "title": brand,
    }


def build_output_path(cfg, profile, now):
    """按文件名模板生成输出路径"""
    tpl = cfg.get("output", {}).get("filename") or "AI回答_{brand}_{date}_{time}.png"
    raw_dir = os.environ.get("AIIMG_OUT_DIR") or cfg.get("output", {}).get("dir") or "."
    return Path(raw_dir).expanduser() / fmt_template(tpl, _name_values(profile, now))


def _unique_path(path):
    """同名文件已存在时，追加 (2)(3)… 换个名字，避免覆盖"""
    if not path.exists():
        return path
    for i in range(2, 100):
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
    return path


def save_clipboard_md(cfg, text, profile, now, out_path, md_name=""):
    """从剪贴板读到内容时，把原始 Markdown 另存一份

    [clipboard] save_md = false 可关闭（默认开启）
    save_md_dir      保存目录；留空 = 跟着图片走
    save_md_filename 文件名模板，占位符同 [output] filename；留空 = 沿用图片名只换后缀
    md_name          命令行 -m 指定的文档名，优先级最高
    写不进去不中断出图：先换文件名、再换到家目录，全失败只给警告
    """
    cb = cfg.get("clipboard", {})
    if not cb.get("save_md", True):
        return None
    raw_dir = (os.environ.get("AIIMG_MD_DIR") or cb.get("save_md_dir") or "").strip()
    target_dir = Path(raw_dir).expanduser() if raw_dir else Path(out_path).parent
    name = (md_name or "").strip()
    if not name:
        tpl = (cb.get("save_md_filename") or "").strip()
        if tpl:
            name = fmt_template(tpl, _name_values(profile, now))
        else:  # 默认跟着图片名走，只把后缀换成 .md
            name = Path(out_path).with_suffix(".md").name
    target = target_dir / name
    if target.suffix.lower() != ".md":  # 没写后缀时补上
        target = target.with_suffix(".md")
    body = text.rstrip() + "\n"

    last_err = None
    for cand in (target, _unique_path(target), Path.home() / "aiimg" / target.name):
        try:
            cand.parent.mkdir(parents=True, exist_ok=True)
            cand.write_text(body, encoding="utf-8")
            if cand != target:
                print(f"Markdown 原位置写不进去，已改存到：{cand}", file=sys.stderr)
            return cand
        except OSError as e:  # 目录只读 / 文件被占用等，换个位置重试
            last_err = e
    print(f"警告：Markdown 未保存（{last_err}），图片照常生成", file=sys.stderr)
    return None


def main():
    # Windows 控制台按 UTF-8 输出，避免中文乱码
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    parser = argparse.ArgumentParser(
        prog="aiimg",
        description="Markdown / 剪贴板 → 分享图（仿 AI App 分享图样式）",
        epilog="示例：aiimg answer.md -p gpt -o out.png",
    )
    parser.add_argument("input", nargs="?", help="Markdown 文件；省略=读剪贴板；- = stdin")
    parser.add_argument("--profile", "-p", help="配置组（key 或别名）")
    parser.add_argument("--theme", "-t", help="主题名")
    parser.add_argument("--logo", help="logo 图片名或路径，覆盖配置组")
    parser.add_argument("--out", "-o", help="输出文件路径")
    parser.add_argument(
        "--md-name",
        "-m",
        help="剪贴板内容存 Markdown 用的文件名（可含子目录），如 -m 对话A",
    )
    parser.add_argument("--width", type=int, help="页面逻辑宽度（默认 1080）")
    parser.add_argument("--dpr", type=int, help="截图倍率 1-3（默认 2）")
    parser.add_argument(
        "--dir",
        dest="batch_dir",
        help="批量：目录或 glob（如 *.md），对其中的 Markdown 逐个生成图片",
    )
    parser.add_argument("--recursive", action="store_true", help="批量时递归子目录")
    parser.add_argument("--overwrite", action="store_true", help="批量时同名图片直接覆盖")
    parser.add_argument(
        "--chat-url",
        action="append",
        metavar="URL",
        help="网页来源：把分享页截成干净长图（可重复指定多个）",
    )
    parser.add_argument(
        "--chat-file",
        metavar="FILE",
        help="网页来源：链接清单文件（一行一个 URL，# 开头为注释），批量生成",
    )
    parser.add_argument(
        "--cookie-file",
        metavar="FILE",
        help="网页来源用的 cookie 文件（Netscape 格式，可用 cred 导出）",
    )
    parser.add_argument(
        "--no-source",
        action="store_true",
        help="不要把来源链接追加到记录文件",
    )
    parser.add_argument("--list-profiles", action="store_true", help="列出配置组")
    parser.add_argument("--list-themes", action="store_true", help="列出主题")
    args = parser.parse_args()

    _ensure_config()
    cfg = load_config()

    if args.list_themes:
        list_themes()
        return 0

    theme_name = args.theme or os.environ.get("AIIMG_THEME") or cfg["general"]["theme"]
    theme = load_theme(theme_name)
    profiles = get_profiles(cfg, theme)

    if args.list_profiles:
        list_profiles(profiles)
        return 0

    profile_name = args.profile or os.environ.get("AIIMG_PROFILE") or cfg["general"]["profile"]
    key, profile = find_profile(profiles, profile_name)
    if profile is None:
        sys.exit(f"未知配置组：{profile_name}\n可用：{', '.join(profiles)}")
    profile = dict(profile)

    if args.logo is not None:
        profile["logo"] = args.logo

    # 配置组可以指定别的主题（theme = "current" 表示沿用）
    if profile.get("theme") and profile["theme"] != "current":
        theme_name = profile["theme"]
        theme = load_theme(theme_name)

    width = args.width or cfg["general"]["width"]
    dpr = args.dpr or int(os.environ.get("AIIMG_DPR") or cfg["general"]["dpr"])
    now = datetime.now()

    # 网页来源：--chat-url / --chat-file
    if args.chat_url or args.chat_file:
        urls = list(args.chat_url or [])
        if args.chat_file:
            urls += collect_links(args.chat_file)
        if not urls:
            sys.exit("没有可处理的链接")

        web = cfg.get("web", {})
        web_width = int(web.get("width", 1080))
        cookie_file = (args.cookie_file or web.get("cookie_file") or "").strip() or None

        single_name = ""
        if args.out:
            op = Path(args.out)
            if op.suffix.lower() == ".png":
                out_dir, single_name = op.parent or Path("."), op.name
            else:
                out_dir = op
        else:
            out_dir = Path(
                os.environ.get("AIIMG_OUT_DIR") or cfg.get("output", {}).get("dir") or "."
            ).expanduser()

        save_source = bool(web.get("save_source", True)) and not args.no_source
        src_file = Path(web.get("source_file") or "sources.txt").expanduser()
        if not src_file.is_absolute():
            src_file = out_dir / src_file

        print(f"网页截图：{len(urls)} 个链接 → {out_dir}")
        ok = fail = 0
        for i, url in enumerate(urls, 1):
            if single_name and len(urls) == 1:
                name = single_name
            else:
                name = f"chat_{now:%Y%m%d}_{i:02d}.png"
            target = out_dir / name
            try:
                capture_chat_url(url, target, cfg, dpr, web_width, cookie_file)
                kb = target.stat().st_size / 1024
                ok += 1
                print(f"[{i}/{len(urls)}] {url} → {target.name} ({kb:.0f} KB)")
                if save_source:
                    append_source(src_file, target.name, url, now)
            except Exception as e:
                fail += 1
                print(f"[{i}/{len(urls)}] 失败：{url}：{e}", file=sys.stderr)
        if save_source and ok:
            print(f"来源记录：{src_file.resolve()}")
        print(f"完成：成功 {ok}，失败 {fail}")
        return 0 if fail == 0 else 1

    # 批量模式：--dir 目录或 glob
    if args.batch_dir:
        batch_cfg = cfg.get("batch", {})
        recursive = args.recursive or bool(batch_cfg.get("recursive", False))
        overwrite = args.overwrite or bool(batch_cfg.get("overwrite", False))
        files = collect_md(args.batch_dir, recursive)
        if not files:
            sys.exit(f"没有找到 Markdown：{args.batch_dir}")
        if args.out:
            out_dir = Path(args.out)
            if out_dir.suffix.lower() == ".png":
                sys.exit("批量模式下 -o 请给输出目录，不要给文件名")
        else:
            out_dir = Path(
                os.environ.get("AIIMG_OUT_DIR") or cfg.get("output", {}).get("dir") or "."
            ).expanduser()
        print(f"批量处理 {len(files)} 个文件 → {out_dir}（递归：{'是' if recursive else '否'}）")
        ok = fail = 0
        for i, f in enumerate(files, 1):
            target = out_dir / (f.stem + ".png")
            if not overwrite:
                target = _unique_path(target)
            try:
                text = f.read_text(encoding="utf-8")
                if not text.strip():
                    print(f"[{i}/{len(files)}] 跳过空文件：{f.name}")
                    continue
                dpr_used = render_one(
                    cfg, theme, profile, text, f.parent, target,
                    width, dpr, theme_name, now,
                )
                ok += 1
                print(f"[{i}/{len(files)}] {f.name} → {target.name} (@{dpr_used}x)")
            except Exception as e:
                fail += 1
                print(f"[{i}/{len(files)}] 失败：{f.name}：{e}", file=sys.stderr)
        print(f"完成：成功 {ok}，失败 {fail}，输出目录 {out_dir.resolve()}")
        return 0 if fail == 0 else 1

    # 输入
    base_dir = Path.cwd()
    from_clipboard = not args.input
    if args.input:
        if args.input == "-":
            text = sys.stdin.read()
            src = "stdin"
        else:
            p = Path(args.input)
            if not p.is_file():
                sys.exit(f"找不到输入文件：{p}")
            text = p.read_text(encoding="utf-8")
            src = str(p)
            base_dir = p.parent
    else:
        text = read_clipboard(cfg)
        src = "剪贴板"

    if not text.strip():
        sys.exit("输入内容为空")

    out = Path(args.out) if args.out else build_output_path(cfg, profile, now)

    # 剪贴板来源：先把原始 Markdown 存下来（截图失败也不丢内容）
    md_saved = None
    if from_clipboard:
        md_saved = save_clipboard_md(cfg, text, profile, now, out, args.md_name or "")

    dpr_eff = render_one(
        cfg, theme, profile, text, base_dir, out, width, dpr, theme_name, now
    )

    kb = out.stat().st_size / 1024
    print(f"已生成：{out.resolve()}  ({kb:.0f} KB)")
    if md_saved:
        print(f"已保存 Markdown：{md_saved.resolve()}")
    print(f"来源：{src}｜配置组：{key}｜主题：{theme_name}｜宽度：{width}px @{dpr_eff}x")
    return 0


def _write_error_log():
    """意外报错时把完整 traceback 落到 ~/.config/aiimg/logs/，方便事后查"""
    import traceback

    tb = traceback.format_exc()
    try:
        log_dir = CONFIG_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / f"error-{datetime.now():%Y%m%d-%H%M%S}.log"
        log_path.write_text(tb, encoding="utf-8")
        print(f"出错，完整日志：{log_path}", file=sys.stderr)
    except Exception:
        log_path = None
    print(tb, file=sys.stderr)
    return log_path


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise  # 主动 sys.exit(提示信息) 不记日志
    except Exception:
        _write_error_log()
        sys.exit(1)
