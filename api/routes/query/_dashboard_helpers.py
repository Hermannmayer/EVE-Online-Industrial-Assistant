"""物品查询域仪表盘共享的资产序列与产线占用计算辅助函数。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from core.logger import log
from services.esi import char_config_resolver
from services.esi.char_capacity import (
    CAPACITY_LINE_MANUFACTURING,
    CAPACITY_LINE_REACTION,
    CAPACITY_LINE_RESEARCH,
    LINE_TYPES,
    capacity_line_for_category,
    line_label,
)
from services.industry import launcher_service

from .._i18n_text import text

_RANGE_ALL_DAYS = 3650

_MIN_LINE_POINTS = 2

_ASSET_SERIES: tuple[tuple[str, tuple[str, str], str], ...] = (
    ("total", ("总资产", "Total assets"), "PRIMARY"),
    ("orders", ("挂单金额", "Order value"), "ACCENT_GREEN"),
    ("inventory", ("库存材料", "Inventory materials"), "ACCENT_ORANGE"),
    ("line_value", ("运行中产线价值", "Active line value"), "ACCENT_CYAN"),
    ("wallet", ("钱包余额", "Wallet balance"), "ACCENT_YELLOW"),
)

_LINE_COLORS: dict[str, str] = {
    CAPACITY_LINE_MANUFACTURING: "ACCENT_GREEN",
    CAPACITY_LINE_RESEARCH: "ACCENT_CYAN",
    CAPACITY_LINE_REACTION: "ACCENT_PURPLE",
}


def _parse_iso_date(value: Any) -> date | None:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _range_window(range_key: str, today: date | None = None) -> tuple[int, date | None]:
    """区间键 → (取数天数上限, 自然起点日期)；``all`` 返回 ``(3650, None)``。"""
    ref = today or datetime.now(UTC).date()
    key = (range_key or "month").strip().lower()
    if key == "7d":
        return 7, ref - timedelta(days=6)
    if key == "month":
        start = ref.replace(day=1)
        return (ref - start).days + 1, start
    if key == "year":
        start = ref.replace(month=1, day=1)
        return (ref - start).days + 1, start
    return _RANGE_ALL_DAYS, None


def _safe_finite_float(raw: Any, default: float = 0.0) -> float:
    if raw is None or isinstance(raw, bool):
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return default
    return val if math.isfinite(val) else default


def _normalize_asset_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """统一资产快照行键名，兼容 ``snap_date`` / ``date`` 与五条曲线字段。"""
    dt = str(row.get("date") or row.get("snap_date") or "")
    total = _safe_finite_float(row.get("total"))
    orders = _safe_finite_float(row.get("orders"))
    inventory = _safe_finite_float(row.get("inventory"))
    line_value = _safe_finite_float(row.get("line_value"))
    wallet = _safe_finite_float(row.get("wallet"))
    return {
        "date": dt,
        "snap_date": dt,
        "total": total,
        "orders": orders,
        "inventory": inventory,
        "line_value": line_value,
        "wallet": wallet,
    }


def _slice_asset_series(
    all_rows: Sequence[Mapping[str, Any]], range_key: str
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """按自然月/自然年裁剪快照，并在单点窗口补入前序锚点，返回 ``(序列, 基准行)``。"""
    normalized = [_normalize_asset_row(r) for r in all_rows]
    days, start = _range_window(range_key)
    if start is not None:
        trimmed = [
            r
            for r in normalized
            if (_parse_iso_date(r["date"]) is None or (_parse_iso_date(r["date"]) or start) >= start)
        ]
    else:
        trimmed = list(normalized)
    if len(trimmed) > days:
        trimmed = trimmed[-days:]

    earlier: list[tuple[date, dict[str, Any]]] = []
    if start is not None:
        for r in normalized:
            parsed = _parse_iso_date(r["date"])
            if parsed is not None and parsed < start:
                earlier.append((parsed, r))

    if len(trimmed) == _MIN_LINE_POINTS - 1 and earlier:
        anchor = max(earlier, key=lambda pair: pair[0])[1]
        trimmed = [dict(anchor), *trimmed]

    baseline: dict[str, Any] | None = None
    if trimmed:
        if earlier:
            baseline = dict(max(earlier, key=lambda pair: pair[0])[1])
        else:
            baseline = dict(trimmed[0])
    return trimmed, baseline


def _build_asset_summary(
    series_rows: Sequence[Mapping[str, Any]], baseline: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    """构造 5 行资产汇总表（最新值、基准值、变化额与环比/涨跌幅）。"""
    latest_row = series_rows[-1] if series_rows else None
    latest_date = str(latest_row.get("date") or "") if latest_row else ""
    effective_base = baseline
    if effective_base is not None and str(effective_base.get("date") or "") == latest_date:
        effective_base = None

    summary: list[dict[str, Any]] = []
    for key, label_pair, token in _ASSET_SERIES:
        latest = _safe_finite_float(latest_row.get(key)) if latest_row is not None else None
        base = _safe_finite_float(effective_base.get(key)) if effective_base is not None else None
        if latest is None or base is None:
            delta: float | None = None
            delta_pct: float | None = None
            delta_text = "—"
            delta_pos = True
        else:
            delta = round(latest - base, 2)
            delta_pct = round(delta / base * 100.0, 2) if base else None
            delta_text = f"{delta:+,.2f} ({delta_pct:+.1f}%)" if delta_pct is not None else f"{delta:+,.2f}"
            delta_pos = delta >= 0
        summary.append(
            {
                "key": key,
                "label": text(*label_pair),
                "color_token": token,
                "latest": latest,
                "value_text": "" if latest is None else f"{latest:,.2f}",
                "base": base,
                "delta": delta,
                "delta_pct": delta_pct,
                "delta_text": delta_text,
                "delta_pos": delta_pos,
            }
        )
    return summary


def _char_status_meta(per_line: Mapping[str, tuple[int, int]]) -> tuple[str, str]:
    """返回角色总体产线状态 ``(文案, token)``。"""
    active_total = sum(per_line.get(line, (0, 0))[0] for line in LINE_TYPES)
    max_total = sum(per_line.get(line, (0, 0))[1] for line in LINE_TYPES)
    if active_total > max_total:
        return text(f"超员 +{active_total - max_total}", f"Over capacity +{active_total - max_total}"), "ACCENT_RED"
    if active_total == 0:
        return text("空闲", "Idle"), "ACCENT_GREEN"
    return text("生产中", "In production"), "PRIMARY"


def _ready_counts_by_char_line(plans: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str], int]:
    """统计 ``(char_name, line_type)`` 下 ``status == 'ready'`` 的待下线线数（按 ``parallels`` 累加）。"""
    counts: dict[tuple[str, str], int] = {}
    for plan in plans:
        if str(plan.get("status") or "").lower() != "ready":
            continue
        char = str(plan.get("char_name") or "").strip()
        line = capacity_line_for_category(str(plan.get("category") or ""))
        par = max(1, int(plan.get("parallels") or 1))
        counts[(char, line)] = counts.get((char, line), 0) + par
    return counts


def _build_line_slots(active: int, maximum: int, cap: int, ready_n: int) -> list[dict[str, Any]]:
    """生成槽位色块数组，状态取值为 ``ready`` / ``active`` / ``free`` / ``overflow``。"""
    slot_count = max(int(cap), int(maximum), int(active), 1)
    ready_slots = min(max(int(ready_n), 0), max(int(active), 0))
    running_slots = max(int(active) - ready_slots, 0)
    slots: list[dict[str, Any]] = []
    for idx in range(slot_count):
        if idx >= max(int(maximum), 0):
            state = "overflow" if idx < active else "unusable"
        elif idx < ready_slots:
            state = "ready"
        elif idx < ready_slots + running_slots:
            state = "active"
        else:
            state = "free"
        slots.append({"index": idx, "state": state})
    return slots


def _compute_occupancy_payload(plans: list[dict[str, Any]]) -> dict[str, Any]:
    """构造查询页产线占用快照（按 ESI 实盘修正角色与三类分拆汇总，兼容旧 ``rows``）。"""
    try:
        from services.industry import esi_job_dedup

        chars = char_config_resolver.get_character_list()
        line_types = (CAPACITY_LINE_MANUFACTURING, CAPACITY_LINE_RESEARCH, CAPACITY_LINE_REACTION)
        snap = esi_job_dedup.compute_esi_corrected_char_line_usage(plans, include_pending=False)
        per_char = snap["per_char"]
        line_caps = snap["line_caps"]
        ready = snap["ready_counts"]
        by_line = snap["by_line"]
        usage, legacy_rows, _legacy_summary, slot_total = launcher_service.compute_occupancy_snapshot(
            plans, chars, line_types
        )
    except Exception:
        log.debug("计算查询页产线占用失败", exc_info=True)
        return {"summary": "", "slot_total": 0, "rows": [], "by_char": [], "by_line": {}, "usage": {}}

    mfg = by_line.get(CAPACITY_LINE_MANUFACTURING, {"active": 0, "max": 0, "ready": 0, "free": 0})
    res = by_line.get(CAPACITY_LINE_RESEARCH, {"active": 0, "max": 0, "ready": 0, "free": 0})
    rea = by_line.get(CAPACITY_LINE_REACTION, {"active": 0, "max": 0, "ready": 0, "free": 0})
    n_chars = len(per_char)
    characters = f"{n_chars} character" + ("" if n_chars == 1 else "s")
    summary = text(
        f"{n_chars} 人物 · 制造 {mfg['active']}/{mfg['max']} · 科研 {res['active']}/{res['max']} · 反应 {rea['active']}/{rea['max']}",
        f"{characters} · Mfg {mfg['active']}/{mfg['max']} · Res {res['active']}/{res['max']} · Rea {rea['active']}/{rea['max']}",
    )

    by_char: list[dict[str, Any]] = []
    row_by_name: dict[str, dict[str, Any]] = {}
    for char, per_line in per_char:
        status_text, status_token = _char_status_meta(per_line)
        lines_data: list[dict[str, Any]] = []
        for line in LINE_TYPES:
            active, maximum = per_line.get(line, (0, 0))
            cap = int(line_caps.get(line, maximum))
            ready_n = int(ready.get((char or "", line), 0))
            free_n = max(int(maximum) - int(active), 0)
            lines_data.append(
                {
                    "key": line,
                    "line": line,
                    "label": line_label(line),
                    "color_token": _LINE_COLORS.get(line, "PRIMARY"),
                    "active": int(active),
                    "max": int(maximum),
                    "cap": cap,
                    "readyN": ready_n,
                    "readyText": text(f"待下线 {ready_n}", f"Ready to deliver {ready_n}") if ready_n else "",
                    "freeN": free_n,
                    "detailText": text(
                        f"{line_label(line)} 已占 {int(active)} / 上限 {int(maximum)}"
                        + (f" · 待下线 {ready_n}" if ready_n else "")
                        + f" · 空闲 {free_n}",
                        f"{line_label(line)} {int(active)} / max {int(maximum)}"
                        + (f" · Ready to deliver {ready_n}" if ready_n else "")
                        + f" · {free_n} free",
                    ),
                    "slots": _build_line_slots(int(active), int(maximum), cap, ready_n),
                }
            )
        char_display = char or text("(未分配)", "(Unassigned)")
        block: dict[str, Any] = {
            "name": char_display,
            "statusText": status_text,
            "statusToken": status_token,
            "slotTotal": slot_total,
            "lines": lines_data,
        }
        by_char.append(block)
        row_by_name[char or "(未分配)"] = block

    merged_rows: list[dict[str, Any]] = []
    for row in legacy_rows:
        enriched = row_by_name.get(str(row.get("name") or ""))
        merged_rows.append(enriched if enriched is not None else row)

    return {
        "summary": summary,
        "slot_total": slot_total,
        "rows": merged_rows if merged_rows else by_char,
        "by_char": by_char,
        "by_line": by_line,
        "esi_corrected": bool(snap.get("esi_corrected")),
        "usage": usage,
    }
