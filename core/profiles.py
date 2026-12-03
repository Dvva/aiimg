# -*- coding: utf-8 -*-
"""配置组：theme 与 config 的 profiles 合并、按 key / 别名查找、列表打印。"""
from __future__ import annotations


def get_profiles(cfg, theme):
    """配置组：优先 config.toml，兼容旧格式 theme.toml"""
    profiles = dict(theme.get("profiles", {}))
    profiles.update(cfg.get("profiles", {}))
    return profiles


def find_profile(profiles, name):
    """按 key 或 alias 查找配置组，返回 (key, profile)"""
    for key, p in profiles.items():
        if key == name:
            return key, p
        if name in (p.get("alias") or []):
            return key, p
    return None, None


def list_profiles(profiles):
    print("可用配置组（key / 别名 / 名称）：")
    for key, p in profiles.items():
        alias = ", ".join(p.get("alias") or []) or "-"
        print(f"  {key:10} [{alias}]  {p.get('label', '')}")
