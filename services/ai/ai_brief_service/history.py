"""AI 研判历史归档、价格回测、胜率统计与持久化存取。"""

from __future__ import annotations

import time
from typing import Any

from services.ai import ai_brief_repo

from .grounding import (
    _VALID_BRIEF_DIRECTIONS,
    _fmt_brief_price,
    _is_bearish_brief_category,
    _normalize_brief_direction,
)


def _lookup_current_sell_prices(type_ids: list[int]) -> dict[int, float]:
    """从 mkt.market_prices 查询最新 Jita 卖价（用于历史研判回测，0 LLM token）。"""
    return ai_brief_repo.fetch_latest_sell_prices(type_ids)


def _record_ai_brief_history(scope: str, cards: list[dict[str, Any]]) -> None:
    """把本次研判卡片归档到 user.db ai_brief_history（best-effort）。"""
    if not cards:
        return
    now = time.strftime("%Y-%m-%d %H:%M", time.localtime())
    tids = [int(c.get("typeId") or 0) for c in cards if isinstance(c, dict)]
    current_prices = ai_brief_repo.fetch_latest_sell_prices(tids)
    rows: list[tuple[Any, ...]] = []
    for c in cards[:8]:
        if not isinstance(c, dict):
            continue
        tid = int(c.get("typeId") or 0)
        base_p = current_prices.get(tid) if tid > 0 else None
        cat_str = str(c.get("category") or "研判")
        direction = _normalize_brief_direction(c.get("direction"), cat_str)
        rows.append(
            (
                now,
                str(scope or "all"),
                cat_str,
                direction,
                str(c.get("title") or ""),
                tid,
                str(c.get("itemName") or ""),
                base_p,
            )
        )
    ai_brief_repo.insert_brief_history_rows(rows)


def _parse_created_at_epoch(raw: str) -> float | None:
    """解析研判历史时间戳（支持 YYYY-MM-DD HH:MM / HH:MM:SS / ISO）。"""
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return time.mktime(time.strptime(text[:19], fmt))
        except ValueError:
            continue
    return None


def _compute_ai_brief_history_stats(history: list[dict[str, Any]]) -> dict[str, Any]:
    """统计历史研判回测胜率与平均涨跌幅。"""
    total = len(history)
    hits = 0
    misses = 0
    observing = 0
    chg_values: list[float] = []
    for row in history:
        if not isinstance(row, dict):
            continue
        outcome = str(row.get("outcomeText") or row.get("verdictText") or "")
        if outcome == "命中":
            hits += 1
        elif outcome == "未命中":
            misses += 1
        elif outcome == "观察中":
            observing += 1
        chg_raw = row.get("chgValue")
        if isinstance(chg_raw, (int, float)):
            chg_values.append(float(chg_raw))
    judged = hits + misses
    win_rate_text = f"{(hits / judged * 100.0):.1f}%" if judged > 0 else "—"
    avg_chg_text = f"{(sum(chg_values) / len(chg_values)):+.2f}%" if chg_values else "—"
    return {
        "total": total,
        "judged": judged,
        "hits": hits,
        "misses": misses,
        "observing": observing,
        "winRateText": win_rate_text,
        "avgChgText": avg_chg_text,
    }


def _load_ai_brief_history(limit: int = 30) -> list[dict[str, Any]]:
    """读取最近研判卡片并与当前 market_prices.sell_price 对比回测（0 LLM token）。"""
    rows = ai_brief_repo.fetch_brief_history_rows(limit)
    if not rows:
        return []
    tids = [int(r[5] or 0) for r in rows]
    now_prices = ai_brief_repo.fetch_latest_sell_prices(tids)
    now_ts = time.time()
    out: list[dict[str, Any]] = []
    for created_at, scope_raw, category, direction_raw, title, type_id, item_name, base_price in rows:
        tid = int(type_id or 0)
        created_str = str(created_at or "")
        scope_str = str(scope_raw or "")
        cat_str = str(category or "")
        dir_str = str(direction_raw or "").strip().lower()
        base_f = float(base_price) if (base_price is not None and float(base_price) > 0) else None
        now_f = now_prices.get(tid) if tid > 0 else None
        created_epoch = _parse_created_at_epoch(created_str)
        age_hours = (now_ts - created_epoch) / 3600.0 if created_epoch is not None else None
        chg_value: float | None = None

        if dir_str not in _VALID_BRIEF_DIRECTIONS:
            dir_str = "short" if _is_bearish_brief_category(cat_str) else "long"

        if base_f is not None and now_f is not None and base_f > 0:
            chg = (now_f - base_f) / base_f * 100.0
            chg_value = round(chg, 2)
            chg_text = f"{chg:+.2f}%"
            if age_hours is not None and age_hours < 24.0:
                outcome = "观察中"
                outcome_token = "TEXT_SECONDARY"
            elif dir_str in ("neutral", "arb"):
                outcome = "参考"
                outcome_token = "TEXT_SECONDARY"
            elif dir_str == "short":
                if chg < 0:
                    outcome = "命中"
                    outcome_token = "ACCENT_GREEN"
                elif chg > 0:
                    outcome = "未命中"
                    outcome_token = "ACCENT_RED"
                else:
                    outcome = "持平"
                    outcome_token = "TEXT_SECONDARY"
            else:
                if chg > 0:
                    outcome = "命中"
                    outcome_token = "ACCENT_GREEN"
                elif chg < 0:
                    outcome = "未命中"
                    outcome_token = "ACCENT_RED"
                else:
                    outcome = "持平"
                    outcome_token = "TEXT_SECONDARY"
            chg_token = outcome_token
        else:
            chg_text = "—"
            chg_token = "TEXT_SECONDARY"
            outcome = "观察中" if (age_hours is not None and age_hours < 24.0) else "待对比"
            outcome_token = "TEXT_SECONDARY"

        base_txt = _fmt_brief_price(base_f)
        now_txt = _fmt_brief_price(now_f)
        out.append(
            {
                "createdAt": created_str,
                "createdAtText": created_str,
                "scope": scope_str,
                "category": cat_str,
                "direction": dir_str,
                "directionText": cat_str,
                "title": str(title or ""),
                "itemName": str(item_name or ""),
                "typeId": tid,
                "basePriceText": base_txt,
                "recPriceText": base_txt,
                "nowPriceText": now_txt,
                "curPriceText": now_txt,
                "chgText": chg_text,
                "chgValue": chg_value,
                "actualChangeText": chg_text,
                "chgToken": chg_token,
                "outcomeToken": outcome_token,
                "verdictText": outcome,
                "outcomeText": outcome,
            }
        )
    return out


def _load_persisted_ai_briefs() -> dict[str, dict[str, Any]]:
    """从 market.db 的 ai_brief_cache 读取各范围最近一次 AI 投资研判。"""
    return ai_brief_repo.load_persisted_ai_briefs()


def _save_persisted_ai_brief(scope: str, entry: dict[str, Any]) -> None:
    """将最新一次 AI 投资研判按 scope 持久化到 market.db。"""
    ai_brief_repo.save_persisted_ai_brief(scope, entry)
