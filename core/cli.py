# -*- coding: utf-8 -*-
"""命令行入口：参数解析、读输入、三种模式（网页来源 / 批量 / 单篇）的主流程。"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from core.config import CONFIG_DIR, _ensure_config, list_themes, load_config, load_theme
from core.output import _unique_path, build_output_path, collect_md, save_clipboard_md
from core.profiles import find_profile, get_profiles, list_profiles
from core.shots import render_one
from core.brandbar import add_brand_bars
from core.webshot import append_source, capture_chat_url, collect_links


def _win_clipboard_text():
    """Windows 原生读剪贴板文本：ctypes 直接调 Win32，不依赖 tkinter 的窗口环境"""
    import ctypes

    CF_UNICODETEXT = 13
    user32 = ctypes.windll.user32
    if not user32.OpenClipboard(None):
        return ""
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = ctypes.windll.kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            ctypes.windll.kernel32.GlobalUnlock(h)
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


def read_clipboard(cfg):
    """读剪贴板：配置命令 > Termux API > Windows 原生 > tkinter"""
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

    if sys.platform == "win32":
        txt = _win_clipboard_text()
        if txt:
            return txt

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

    sys.exit(
        "无法读取剪贴板：剪贴板里可能不是文本（图片 / 文件），或 tkinter 不可用。\n"
        "  把内容存成文件再传入：aiimg 内容.md\n"
        "  手机端可装 termux-api 支持剪贴板"
    )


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
                if web.get("apply_brand", True):
                    add_brand_bars(target, cfg, theme, profile, url, now, web_width, dpr)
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


def run():
    """脚本入口：正常返回码交给 sys.exit；意外异常写日志后返回 1"""
    try:
        return main()
    except SystemExit:
        raise  # 主动 sys.exit(提示信息) 不记日志
    except Exception:
        _write_error_log()
        return 1
