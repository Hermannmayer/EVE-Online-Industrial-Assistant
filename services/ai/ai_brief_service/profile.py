"""用户 AI 交易画像的枚举归一化、提示词格式化与读写。"""

from __future__ import annotations

from services.ai import ai_brief_repo

_DEFAULT_PROFILE_CAPITAL = "10-50b"


_DEFAULT_PROFILE_FOCUS = "manufacturing"


_DEFAULT_PROFILE_RISK = "balanced"


_PROFILE_CAPITAL_LABELS: dict[str, str] = {
    "lt10b": "小资金（<10B ISK）",
    "10-50b": "中型资金（10B–50B ISK）",
    "50-200b": "大资金（50B–200B ISK）",
    "gt200b": "巨量资金（>200B ISK）",
}


_PROFILE_FOCUS_LABELS: dict[str, str] = {
    "manufacturing": "T1/T2 制造",
    "faction_lp": "势力 LP 兑换",
    "materials": "矿产与原料套利",
    "hauling": "跨星域运输倒卖",
}


_PROFILE_RISK_LABELS: dict[str, str] = {
    "conservative": "保守（稳健高流动性优先）",
    "balanced": "均衡（兼顾收益与周转）",
    "aggressive": "进取（允许波段囤货与高赔率）",
}


_LEGACY_CAPITAL_MAP: dict[str, str] = {
    "lt10b": "lt10b",
    "lt_10b": "lt10b",
    "<10b": "lt10b",
    "小资金": "lt10b",
    "10-50b": "10-50b",
    "10b_50b": "10-50b",
    "10b-50b": "10-50b",
    "中型": "10-50b",
    "50-200b": "50-200b",
    "50b_200b": "50-200b",
    "50b-200b": "50-200b",
    "大资金": "50-200b",
    "gt200b": "gt200b",
    "gt_200b": "gt200b",
    ">200b": "gt200b",
    "巨量": "gt200b",
}


_LEGACY_FOCUS_MAP: dict[str, str] = {
    "manufacturing": "manufacturing",
    "t1/t2 制造": "manufacturing",
    "t1/t2制造": "manufacturing",
    "制造": "manufacturing",
    "faction_lp": "faction_lp",
    "lp": "faction_lp",
    "势力lp": "faction_lp",
    "势力 lp": "faction_lp",
    "lp 兑换": "faction_lp",
    "materials": "materials",
    "原料": "materials",
    "矿物": "materials",
    "矿产": "materials",
    "hauling": "hauling",
    "运输": "hauling",
    "倒卖": "hauling",
    "搬砖": "hauling",
}


_LEGACY_RISK_MAP: dict[str, str] = {
    "conservative": "conservative",
    "保守": "conservative",
    "稳健": "conservative",
    "balanced": "balanced",
    "均衡": "balanced",
    "中性": "balanced",
    "aggressive": "aggressive",
    "进取": "aggressive",
    "激进": "aggressive",
}


def _normalize_profile_capital(val: str) -> str:
    raw = str(val or "").strip().lower()
    if raw in _PROFILE_CAPITAL_LABELS:
        return raw
    return _LEGACY_CAPITAL_MAP.get(raw, _DEFAULT_PROFILE_CAPITAL)


def _normalize_profile_focus(val: str) -> str:
    raw = str(val or "").strip().lower()
    if raw in _PROFILE_FOCUS_LABELS:
        return raw
    return _LEGACY_FOCUS_MAP.get(raw, _DEFAULT_PROFILE_FOCUS)


def _normalize_profile_risk(val: str) -> str:
    raw = str(val or "").strip().lower()
    if raw in _PROFILE_RISK_LABELS:
        return raw
    return _LEGACY_RISK_MAP.get(raw, _DEFAULT_PROFILE_RISK)


def _format_profile_for_prompt(profile: dict[str, str]) -> str:
    cap = _normalize_profile_capital(profile.get("capital", _DEFAULT_PROFILE_CAPITAL))
    foc = _normalize_profile_focus(profile.get("focus", _DEFAULT_PROFILE_FOCUS))
    rsk = _normalize_profile_risk(profile.get("risk", _DEFAULT_PROFILE_RISK))
    return (
        f"用户交易画像：资金规模={_PROFILE_CAPITAL_LABELS[cap]}，"
        f"关注方向={_PROFILE_FOCUS_LABELS[foc]}，"
        f"风险偏好={_PROFILE_RISK_LABELS[rsk]}。"
    )


def _load_ai_trading_profile() -> dict[str, str]:
    """从 user.db 读取用户交易画像（失败退回默认值，兼容旧枚举自动映射）。"""
    row = ai_brief_repo.load_trading_profile_row()
    if row:
        return {
            "capital": _normalize_profile_capital(str(row[0] or _DEFAULT_PROFILE_CAPITAL)),
            "focus": _normalize_profile_focus(str(row[1] or _DEFAULT_PROFILE_FOCUS)),
            "risk": _normalize_profile_risk(str(row[2] or _DEFAULT_PROFILE_RISK)),
        }
    return {
        "capital": _DEFAULT_PROFILE_CAPITAL,
        "focus": _DEFAULT_PROFILE_FOCUS,
        "risk": _DEFAULT_PROFILE_RISK,
    }


def _save_ai_trading_profile(capital: str, focus: str, risk: str) -> None:
    """持久化用户交易画像到 user.db（best-effort）。"""
    ai_brief_repo.save_trading_profile_row(capital, focus, risk)
