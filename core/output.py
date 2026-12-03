# -*- coding: utf-8 -*-
"""输出：文件名模板、唯一路径、剪贴板内容另存 Markdown、批量收集 md。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from core.render import fmt_template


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
