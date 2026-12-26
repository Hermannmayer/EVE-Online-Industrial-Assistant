"""路由层动态文案的中英双语选择辅助。

显示语言取 `services.infra.user_settings.get_language()`：en-US 取英文，其余（含默认 zh-CN）取中文。
本模块只负责「选哪一侧」，不翻译用户数据与 SDE 名称。
"""

from __future__ import annotations

from collections.abc import Mapping

from services.infra import user_settings

_EN_US = "en-US"


def language() -> str:
    """当前界面语言代码（zh-CN / en-US）。"""
    return user_settings.get_language()


def is_english() -> bool:
    """当前界面语言是否为英文（en-US）。"""
    return language() == _EN_US


def text(zh: str, en: str) -> str:
    """按当前界面语言选择文案：en-US 返回 en，其余返回 zh。"""
    return en if is_english() else zh


def pick(pairs: Mapping[str, tuple[str, str]], key: str, fallback: str = "") -> str:
    """按稳定业务 key 从双语表取文案；缺 key 时返回 fallback（为空则回退 key 本身）。"""
    pair = pairs.get(key)
    if pair is None:
        return fallback or key
    return text(pair[0], pair[1])
