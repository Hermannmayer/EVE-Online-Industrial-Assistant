"""宏观矩阵、经典 MER 指标与 AI 投资简报路由。"""

from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.logger import log
from services.infra.database_manager import get_db

from .._i18n_text import language, text
from ._mer_helpers import (
    _mer_diagnosis,
    _range_stats_from_points,
)
from .schemas import (
    _DEFAULT_REGION_ID,
    _DIVERGENCE_CHG_PCT,
    _DIVERGENCE_TURNOVER_PCT,
    _HUB_MIN_DAYS,
    _MER_MEMBER_CAP,
    _MOVER_CAP,
    _PULSE_ALERTS_CACHE,
    _PULSE_MER_CACHE,
    _SERIES_COLORS,
    _compute_ma,
    _pulse_cache_gen,
    _resolve_type_names,
    _table_exists,
)

router = APIRouter()


@router.get("/macro")
def pulse_macro(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    include_components: bool = Query(default=False),
    sort_by: str = Query(default="chg_7d"),
    sort_desc: bool = Query(default=True),
) -> dict[str, Any]:
    """汇总 6 大宏观板块收益矩阵（支持 `include_components=true` 全成分展开与排序）。"""
    rid = int(region_id)
    matrix: dict[str, Any] | None = None
    try:
        from services.market.market_chain_service import get_macro_sector_matrix

        raw = get_macro_sector_matrix(region_id=rid)
        if isinstance(raw, dict) and raw.get("sectors"):
            matrix = dict(raw)
    except Exception:
        log.warning("调用 get_macro_sector_matrix 失败，将回退 market_index_daily", exc_info=True)

    sectors: list[dict[str, Any]] = []
    updated_date: str | None = None
    if matrix is not None:
        updated_date = matrix.get("updated_date")
        for sec in list(matrix.get("sectors") or []):
            if not isinstance(sec, dict):
                continue
            item = dict(sec)
            if not include_components:
                item.pop("all_items", None)
            sectors.append(item)
    elif _table_exists("mkt", "market_index_daily"):
        rows = [
            dict(r)
            for r in get_db().query_all(
                "mkt",
                "SELECT type_id, date, price, volume FROM market_index_daily "
                "WHERE region_id = ? ORDER BY type_id ASC, date ASC",
                (rid,),
            )
        ]
        grouped: dict[int, list[dict[str, Any]]] = {}
        for r in rows:
            grouped.setdefault(int(r["type_id"]), []).append(r)
        names = _resolve_type_names(list(grouped.keys()))

        def _pct(pts: list[dict[str, Any]], offset: int) -> float | None:
            if len(pts) <= offset:
                return None
            base = float(pts[-1 - offset].get("price") or 0.0)
            cur = float(pts[-1].get("price") or 0.0)
            if base <= 0:
                return None
            return round((cur - base) / base * 100.0, 2)

        for tid, pts in grouped.items():
            latest = pts[-1]
            updated_date = updated_date or str(latest.get("date") or "")
            sectors.append(
                {
                    "key": f"idx_{tid}",
                    "name": names.get(tid, text(f"指数 #{tid}", f"Index #{tid}")),
                    "item_count": 1,
                    "daily_isk_30d": float(latest.get("price") or 0.0) * float(latest.get("volume") or 0.0),
                    "chg_1d": _pct(pts, 1),
                    "chg_7d": _pct(pts, 7),
                    "chg_30d": _pct(pts, 30),
                    "chg_90d": _pct(pts, 90),
                    "benchmarks": [],
                }
            )

    sk = (sort_by or "chg_7d").strip()
    if sk == "name":
        sectors.sort(key=lambda s: str(s.get("name") or ""), reverse=bool(sort_desc))
    elif sk in ("chg_1d", "chg_7d", "chg_30d", "chg_90d", "daily_isk_30d", "item_count"):
        sectors.sort(
            key=lambda s: (
                s.get(sk) is None,
                -(float(s.get(sk) or 0.0)) if sort_desc else float(s.get(sk) or 0.0),
            )
        )

    return {
        "region_id": rid,
        "updated_date": updated_date,
        "include_components": bool(include_components),
        "sectors": sectors,
    }


@router.get("/mer")
def pulse_mer(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    days: int = Query(default=180, ge=7, le=365),
    key: str = Query(default="cpi"),
    show_ma7: bool = Query(default=False),
    light: bool = Query(default=False),
) -> dict[str, Any]:
    """经典 MER 5 指数视图：支持 `light=true` 跳过异动榜与枢纽状态供 Macro 顶条快读。"""
    rid = int(region_id)
    mer_key = (
        f"{rid}|{int(days)}|{(key or 'cpi').strip()}|{bool(show_ma7)}|{bool(light)}|{_pulse_cache_gen()}|{language()}"
    )
    cached_mer = _PULSE_MER_CACHE.get(mer_key)
    if isinstance(cached_mer, dict):
        return cached_mer
    dashboard: dict[str, Any] = {"cards": [], "series": []}
    try:
        from services.market.market_index_service import get_dashboard

        res = get_dashboard(region_id=rid)
        if isinstance(res, dict):
            dashboard = res
    except Exception:
        log.warning("调用 market_index_service.get_dashboard 失败", exc_info=True)

    breadth: dict[str, Any] = {"date": None, "advancers": None, "decliners": None, "unchanged": None, "turnover": None}
    try:
        from services.market.market_index_service import get_breadth

        res_b = get_breadth(region_id=rid)
        if isinstance(res_b, dict):
            breadth = res_b
    except Exception:
        log.debug("调用 get_breadth 失败", exc_info=True)

    turnover_series: list[dict[str, Any]] = []
    hub_status: list[dict[str, Any]] = []
    if not light:
        try:
            from services.market.market_pulse_service import get_hub_snapshot_rows, get_turnover_series

            turnover_series = list(get_turnover_series(rid, days=30) or [])
            hub_status = list(get_hub_snapshot_rows(hub_min_days=_HUB_MIN_DAYS) or [])
        except Exception:
            log.debug("调用 market_pulse_service 失败", exc_info=True)

    cards = list(dashboard.get("cards") or [])
    raw_series = list(dashboard.get("series") or [])
    normalized_series: list[dict[str, Any]] = []
    selected_members: list[dict[str, Any]] = []
    target_key = (key or "cpi").strip().lower()
    active_chg: float | None = None

    for idx, s in enumerate(raw_series):
        s_key = str(s.get("key") or "")
        pts = list(s.get("points") or [])[-int(days) :]
        base_val = float(pts[0].get("value") or 0.0) if pts else 0.0
        norm_pts: list[dict[str, Any]] = []
        values: list[float] = []
        for p in pts:
            val = float(p.get("value") or 0.0)
            norm_v = round(val / base_val * 100.0, 2) if base_val > 0 else val
            values.append(norm_v)
            norm_pts.append({"date": str(p.get("date") or ""), "raw_value": round(val, 2), "value": norm_v})
        ma7 = _compute_ma(values, 7) if show_ma7 else None
        if ma7 is not None:
            for i, mv in enumerate(ma7):
                norm_pts[i]["ma7"] = mv
        entry = {
            "key": s_key,
            "label": str(s.get("label") or s_key),
            "color": _SERIES_COLORS[idx % len(_SERIES_COLORS)],
            "points": norm_pts,
            "stats": _range_stats_from_points(norm_pts),
        }
        normalized_series.append(entry)
        if s_key.lower() == target_key or (not selected_members and idx == 0):
            selected_members = list(s.get("members") or [])[:_MER_MEMBER_CAP]
            if len(norm_pts) >= 2 and norm_pts[-2]["value"] > 0:
                active_chg = round((norm_pts[-1]["value"] / norm_pts[-2]["value"] - 1.0) * 100.0, 2)

    divergence_msg = ""
    divergence_flag = False
    turnover_chg_pct: float | None = None
    if len(turnover_series) >= 2:
        last_t = float(turnover_series[-1].get("isk") or 0.0)
        prev_t = float(turnover_series[-2].get("isk") or 0.0)
        if prev_t > 0:
            turnover_chg_pct = round((last_t - prev_t) / prev_t * 100.0, 2)
            if (
                active_chg is not None
                and active_chg > _DIVERGENCE_CHG_PCT
                and turnover_chg_pct < _DIVERGENCE_TURNOVER_PCT
            ):
                divergence_flag = True
                divergence_msg = text(
                    f"量价背离：指数 {active_chg:+.2f}% 而成交额日环比 {turnover_chg_pct:+.1f}%",
                    f"Price-volume divergence: index {active_chg:+.2f}% while turnover is {turnover_chg_pct:+.1f}% DoD",
                )

    qualified_movers: list[dict[str, Any]] = []
    market_movers: list[dict[str, Any]] = []
    if not light:
        try:
            from services.market.market_movers_service import get_movers

            qualified_movers = list(get_movers(days=3, limit=_MOVER_CAP, region_id=rid, qualified_only=True) or [])
            market_movers = list(get_movers(days=3, limit=_MOVER_CAP, region_id=rid, qualified_only=False) or [])
        except Exception:
            log.debug("调用 get_movers 失败", exc_info=True)

    mer_payload = {
        "region_id": rid,
        "days": int(days),
        "selected_key": target_key,
        "show_ma7": bool(show_ma7),
        "cards": cards,
        "series": normalized_series,
        "diagnosis": _mer_diagnosis(cards, breadth),
        "breadth": {
            **breadth,
            "turnover_series": turnover_series,
            "turnover_chg_pct": turnover_chg_pct,
            "divergence": divergence_flag,
            "divergence_message": divergence_msg,
        },
        "tables": {
            "members": selected_members,
            "qualified_movers": qualified_movers,
            "market_movers": market_movers,
        },
        "hubs": hub_status,
    }
    _PULSE_MER_CACHE.set(mer_key, mer_payload)
    return mer_payload


@router.get("/ai-brief/alerts")
def ai_brief_alerts(
    region_id: int = Query(default=_DEFAULT_REGION_ID),
    hangar_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """0-token 事件驱动告警检测（复用 `market_chain_service.compute_ai_alert_triggers` 并做 60s 缓存）。"""
    rid = int(region_id)
    cache_key = f"{rid}|{hangar_id if hangar_id is not None else ''}|{language()}|{_pulse_cache_gen()}"
    cached = _PULSE_ALERTS_CACHE.get(cache_key)
    if isinstance(cached, dict):
        return cached
    try:
        from services.market.market_chain_service import compute_ai_alert_triggers

        res = compute_ai_alert_triggers(region_id=rid, hangar_id=hangar_id)
        if isinstance(res, dict):
            _PULSE_ALERTS_CACHE.set(cache_key, res)
            return res
    except Exception:
        log.debug("调用 compute_ai_alert_triggers 失败", exc_info=True)
    return {"count": 0, "triggers": [], "summary": ""}


@router.get("/ai-brief/preview")
def ai_brief_preview(
    scope: str = Query(default="market"),
    region_id: int = Query(default=_DEFAULT_REGION_ID),
) -> dict[str, Any]:
    """返回 3 个作用域（market / watchlist / inventory）的 0-token 实时预览统计。"""
    sc = (scope or "market").strip().lower()
    if sc not in ("market", "watchlist", "inventory", "all"):
        sc = "market"
    rid = int(region_id)

    try:
        from services.ai.ai_brief_service import _collect_market_brief_snapshot

        snap = _collect_market_brief_snapshot(sc)
    except Exception:
        log.debug("采集 AI 简报预览快照失败 scope=%s", sc, exc_info=True)
        snap = {}

    if sc == "watchlist":
        items = list(snap.get("watchlist") or [])
        return {
            "scope": sc,
            "label": text("我的关注", "My watchlist"),
            "watchlist_count": len(items),
            "summary": text(f"范围：我的关注（{len(items)} 项）", f"Scope: my watchlist ({len(items)} items)"),
            "region_id": rid,
        }
    if sc == "inventory":
        alerts = list(snap.get("alerts") or [])
        plans = list(snap.get("plan_impacts") or snap.get("plans") or [])
        return {
            "scope": sc,
            "label": text("我的机库与产线", "My hangars and production lines"),
            "alert_count": len(alerts),
            "plan_count": len(plans),
            "summary": text(
                f"范围：我的机库与产线（预警 {len(alerts)} 条 · 制造计划 {len(plans)} 条）",
                f"Scope: my hangars and production lines ({len(alerts)} alerts · {len(plans)} manufacturing plans)",
            ),
            "region_id": rid,
        }
    chains = list(snap.get("chains") or [])
    sectors = list(snap.get("macro_sectors") or [])
    return {
        "scope": sc,
        "label": text("综合大盘", "Overall market"),
        "chain_count": len(chains),
        "sector_count": len(sectors),
        "summary": text(
            f"范围：综合大盘（{len(sectors)} 板块 · {len(chains)} 产业链 · PLEX/SP · LP）",
            f"Scope: overall market ({len(sectors)} sectors · {len(chains)} chains · PLEX/SP · LP)",
        ),
        "region_id": rid,
    }


@router.get("/ai-brief/profile")
def get_ai_brief_profile() -> dict[str, Any]:
    """读取用户 AI 交易画像（资金规模 / 主攻方向 / 风险偏好）。"""
    try:
        from services.ai.ai_brief_service import _load_ai_trading_profile

        return dict(_load_ai_trading_profile())
    except Exception:
        log.debug("读取 AI 交易画像失败", exc_info=True)
        return {"capital": "10-50b", "focus": "manufacturing", "risk": "balanced"}


@router.patch("/ai-brief/profile")
def update_ai_brief_profile(payload: dict[str, Any]) -> dict[str, Any]:
    """更新并持久化用户 AI 交易画像。"""
    try:
        from services.ai.ai_brief_service import (
            _load_ai_trading_profile,
            _normalize_profile_capital,
            _normalize_profile_focus,
            _normalize_profile_risk,
            _save_ai_trading_profile,
        )

        cur = _load_ai_trading_profile()
        cap = _normalize_profile_capital(str(payload.get("capital") or cur.get("capital") or "10-50b"))
        foc = _normalize_profile_focus(str(payload.get("focus") or cur.get("focus") or "manufacturing"))
        rsk = _normalize_profile_risk(str(payload.get("risk") or cur.get("risk") or "balanced"))
        _save_ai_trading_profile(cap, foc, rsk)
        return {"ok": True, "profile": {"capital": cap, "focus": foc, "risk": rsk}}
    except Exception as exc:
        log.warning("保存 AI 交易画像失败", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=text(f"保存交易画像失败：{exc}", f"Failed to save trading profile: {exc}"),
        ) from exc


@router.post("/ai-brief/generate")
def generate_ai_brief(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """生成结构化 AI 市场简报与机会/风险卡片；无 AI key 或调用失败时优雅降级本地规则简报。"""
    body = payload or {}
    sc = str(body.get("scope") or "market").strip().lower() or "market"
    if sc not in ("market", "watchlist", "inventory", "all"):
        sc = "market"

    from services.ai.ai_brief_service import (
        _build_fallback_market_brief,
        _collect_market_brief_snapshot,
        _detect_ai_brief_mode_label,
        _is_ai_brief_ready,
        _load_ai_trading_profile,
        _load_persisted_ai_briefs,
        _parse_llm_brief_json,
        _record_ai_brief_history,
        _save_persisted_ai_brief,
    )

    try:
        snap = _collect_market_brief_snapshot(sc)
    except Exception:
        log.warning("采集 AI 简报快照失败 scope=%s", sc, exc_info=True)
        snap = {"scope": sc}

    persisted = _load_persisted_ai_briefs()
    prev_cards = list((persisted.get(sc) or {}).get("cards") or [])
    profile = _load_ai_trading_profile()
    mode_label = _detect_ai_brief_mode_label()
    degraded = True
    error_msg = ""
    summary: list[str] = []
    cards: list[dict[str, Any]] = []

    try:
        from services.ai import ai_settings

        config = ai_settings.load_ai_config()
        if _is_ai_brief_ready(config):
            from services.ai import ai_chat_store
            from services.ai.ai_client import AiClient
            from services.ai.tools import build_system_prompt

            compact_snap: dict[str, Any] = {}
            for k, v in (snap or {}).items():
                if isinstance(v, list):
                    compact_snap[k] = v[:20]
                else:
                    compact_snap[k] = v
            system_prompt = build_system_prompt("brief")
            user_prompt = (
                f"用户画像：{json.dumps(profile, ensure_ascii=False)}\n"
                f"本地市场快照：{json.dumps(compact_snap, ensure_ascii=False)}"
            )
            resp = AiClient(config).chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                timeout=60.0,
            )
            if resp.usage.total > 0:
                try:
                    cost = resp.usage.cost_cny(config.price_in, config.price_out)
                    ai_chat_store.record_usage(
                        prompt_tokens=resp.usage.prompt_tokens,
                        completion_tokens=resp.usage.completion_tokens,
                        cost_cny=cost,
                        cached_tokens=resp.usage.cached_tokens,
                        reasoning_tokens=resp.usage.reasoning_tokens,
                    )
                except Exception:
                    log.debug("AI 简报记账失败", exc_info=True)
            raw_reply = str(resp.content or "")
            parsed = _parse_llm_brief_json(raw_reply, snapshot=snap, prev_cards=prev_cards) if raw_reply else None
            if parsed is not None:
                summary, cards = parsed
                degraded = False
            else:
                error_msg = text(
                    "AI 响应未返回有效 JSON，已自动降级为本地规则研判。",
                    "The AI response did not contain valid JSON; fell back to local rule-based analysis.",
                )
    except Exception as exc:
        log.warning("调用 AI 模型生成简报失败，已降级为本地规则研判", exc_info=True)
        error_msg = text(
            f"AI 调用失败（{exc}），已降级为本地规则研判。",
            f"AI call failed ({exc}); fell back to local rule-based analysis.",
        )

    if not summary and not cards:
        summary, cards = _build_fallback_market_brief(snap, prev_cards=prev_cards)
        if not degraded:
            degraded = True

    updated_at = time.strftime("%Y-%m-%d %H:%M", time.localtime())
    entry = {
        "scope": sc,
        "summary": summary,
        "cards": cards,
        "mode_label": text("本地规则研判（降级）", "Local rule-based analysis (fallback)") if degraded else mode_label,
        "degraded": degraded,
        "updated_at": updated_at,
        "profile": profile,
        "error": error_msg,
    }
    try:
        _save_persisted_ai_brief(sc, entry)
        _record_ai_brief_history(sc, cards)
    except Exception:
        log.debug("持久化 AI 简报历史失败", exc_info=True)
    return entry


@router.get("/ai-brief/history")
def get_ai_brief_history(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
    """返回最近 AI 研判卡片的 7 日历史复盘列表与 KPI 胜率统计。"""
    try:
        from services.ai.ai_brief_service import _compute_ai_brief_history_stats, _load_ai_brief_history

        rows = _load_ai_brief_history(limit=int(limit))
        stats = _compute_ai_brief_history_stats(rows)
        return {"items": rows, "stats": stats, "total": len(rows)}
    except Exception:
        log.debug("读取 AI 简报历史复盘失败", exc_info=True)
        return {
            "items": [],
            "stats": {
                "total": 0,
                "judged": 0,
                "hits": 0,
                "misses": 0,
                "observing": 0,
                "winRateText": "—",
                "avgChgText": "—",
            },
            "total": 0,
        }
