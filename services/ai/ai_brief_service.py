"""AI 市场研判服务：快照采集、标的校验、兜底规则、JSON 解析、交易画像与历史回测。"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any

from core.logger import log
from services.ai import ai_brief_repo, ai_settings
from services.storage import inventory_manager

_BRIEF_SNAPSHOT_CACHE: dict[tuple[str, int, int], tuple[float, dict[str, Any]]] = {}
_BRIEF_SNAPSHOT_LOCK = threading.Lock()
_BRIEF_SNAPSHOT_TTL_SEC = 60.0


def _collect_market_brief_snapshot(scope: str = "all") -> dict[str, Any]:
    """收集用于 AI 投资研判的有界只读本地快照（按 scope 差异化注入，绝不联网，60s TTL 缓存）。"""
    import copy
    import math

    from core.constants import TRADE_HUB_IDS

    sc = str(scope or "market").strip().lower() or "market"
    region_id = int(TRADE_HUB_IDS.get("Jita", 10000002))
    cache_gen = 0
    try:
        from services.esi import data_sync_service

        if hasattr(data_sync_service, "get_cache_generation"):
            cache_gen = int(data_sync_service.get_cache_generation() or 0)
    except Exception:
        cache_gen = 0

    cache_key = (sc, region_id, cache_gen)
    now_mono = time.monotonic()
    with _BRIEF_SNAPSHOT_LOCK:
        cached_entry = _BRIEF_SNAPSHOT_CACHE.get(cache_key)
        if cached_entry is not None and (now_mono - cached_entry[0]) < _BRIEF_SNAPSHOT_TTL_SEC:
            return copy.deepcopy(cached_entry[1])

    snap: dict[str, Any] = {
        "scope": sc,
        "region_id": region_id,
    }
    include_market = sc in ("market", "all")
    include_watchlist = sc in ("watchlist", "all")
    include_inventory = sc in ("inventory", "all")

    if include_market:
        snap["chains"] = []
        snap["barometer"] = {}
        snap["lp_top"] = []
        try:
            from services.market import market_chain_service

            if hasattr(market_chain_service, "get_dynamic_chains"):
                raw_chains = list(market_chain_service.get_dynamic_chains(region_id=region_id) or [])
                snap["chains"] = [
                    {
                        "key": str(c.get("key") or ""),
                        "name": str(c.get("name") or c.get("label") or ""),
                        "spread_7d": c.get("spread_7d") if "spread_7d" in c else c.get("spread7d"),
                        "spread_30d": c.get("spread_30d") if "spread_30d" in c else c.get("spread30d"),
                        "daily_isk_turnover": c.get("daily_isk_turnover")
                        if "daily_isk_turnover" in c
                        else c.get("turnover"),
                        "product_chg_7d": c.get("product_chg_7d") if "product_chg_7d" in c else c.get("output_chg7"),
                        "cost_chg_7d": c.get("cost_chg_7d") if "cost_chg_7d" in c else c.get("input_chg7"),
                        "top_movers": [
                            {
                                "typeId": int(m.get("typeId") or m.get("type_id") or 0),
                                "name": str(m.get("name") or ""),
                                "role": str(m.get("role") or "product"),
                                "chg_7d": m.get("chg_7d") if "chg_7d" in m else m.get("chg"),
                                "daily_isk": m.get("daily_isk")
                                if "daily_isk" in m
                                else (m.get("dailyIsk") if "dailyIsk" in m else m.get("turnover")),
                            }
                            for m in list(c.get("top_movers") or [])[:3]
                            if isinstance(m, dict)
                        ],
                    }
                    for c in raw_chains[:6]
                    if isinstance(c, dict)
                ]
            if hasattr(market_chain_service, "get_economic_barometer"):
                raw_baro = dict(market_chain_service.get_economic_barometer(region_id=region_id, days=180) or {})
                sp_table_raw = list(raw_baro.get("sp_cost_table") or raw_baro.get("spCostTable") or [])
                snap["barometer"] = {
                    "plex_price": raw_baro.get("plex_price") or raw_baro.get("plexPrice"),
                    "plex_chg_7d": raw_baro.get("plex_chg_7d")
                    if "plex_chg_7d" in raw_baro
                    else raw_baro.get("plex_chg7"),
                    "extractor_price": raw_baro.get("extractor_price")
                    if "extractor_price" in raw_baro
                    else raw_baro.get("extractorPrice"),
                    "injector_price": raw_baro.get("injector_price")
                    if "injector_price" in raw_baro
                    else raw_baro.get("injectorPrice"),
                    "breakeven_plex_isk": raw_baro.get("breakeven_plex_isk")
                    if "breakeven_plex_isk" in raw_baro
                    else raw_baro.get("breakevenPlexIsk"),
                    "brain_net_profit": raw_baro.get("brain_net_profit")
                    if "brain_net_profit" in raw_baro
                    else raw_baro.get("net_yield"),
                    "omega_monthly_isk": raw_baro.get("omega_monthly_isk")
                    if "omega_monthly_isk" in raw_baro
                    else raw_baro.get("omega_monthly_cost"),
                    "skill_farm_monthly_net": raw_baro.get("skill_farm_monthly_net")
                    if "skill_farm_monthly_net" in raw_baro
                    else raw_baro.get("skill_farm_net"),
                    "sp_cost_table": [
                        {
                            "method": str(r.get("method") or r.get("name") or ""),
                            "sp_gain": r.get("sp_gain") or r.get("spGain"),
                            "unit_price": r.get("unit_price") or r.get("unitPrice"),
                            "isk_per_100k_sp": r.get("isk_per_100k_sp"),
                            "cost_1m_sp": r.get("cost_1m_sp") if "cost_1m_sp" in r else r.get("cost1mSp"),
                        }
                        for r in sp_table_raw[:5]
                        if isinstance(r, dict)
                    ],
                }
        except Exception:
            log.debug("收集产业链/晴雨表快照失败", exc_info=True)

        try:
            from services.importers import getlpstore

            if hasattr(getlpstore, "get_lp_exchange_rates"):
                try:
                    raw_lp = dict(getlpstore.get_lp_exchange_rates(region_id=region_id, limit=0) or {})
                except TypeError:
                    raw_lp = dict(getlpstore.get_lp_exchange_rates(region_id=region_id) or {})
                lp_rows = [r for r in list(raw_lp.get("rows") or []) if isinstance(r, dict)]
                # 仅保留可靠报价（若字段存在）并按流动性加权排序
                reliable_rows = [r for r in lp_rows if r.get("reliable", True) is not False]
                if not reliable_rows:
                    reliable_rows = lp_rows

                def _lp_liq_score(row: dict[str, Any]) -> float:
                    rate = row.get("isk_per_lp") if "isk_per_lp" in row else row.get("iskPerLp")
                    daily = row.get("daily_isk_30d") if "daily_isk_30d" in row else row.get("daily_isk")
                    try:
                        rate_f = float(rate or 0.0)
                    except (TypeError, ValueError):
                        rate_f = 0.0
                    try:
                        daily_f = max(0.0, float(daily or 0.0))
                    except (TypeError, ValueError):
                        daily_f = 0.0
                    if rate_f <= 0:
                        return -1.0
                    return rate_f * math.log1p(daily_f / 1e6 + 1.0)

                reliable_rows.sort(key=_lp_liq_score, reverse=True)
                snap["lp_top"] = [
                    {
                        "corp_name": str(r.get("corp_name") or r.get("corpName") or ""),
                        "typeId": int(r.get("type_id") or r.get("typeId") or 0),
                        "name": str(r.get("name") or r.get("item_name") or r.get("itemName") or ""),
                        "isk_per_lp": r.get("isk_per_lp") if "isk_per_lp" in r else r.get("iskPerLp"),
                        "daily_isk_30d": r.get("daily_isk_30d")
                        if "daily_isk_30d" in r
                        else (r.get("daily_isk") if "daily_isk" in r else r.get("dailyIsk")),
                        "offer_type": str(r.get("offer_type") or ("bpc" if r.get("is_bpc") else "item")),
                    }
                    for r in reliable_rows[:8]
                ]
        except Exception:
            log.debug("收集 LP 快照失败", exc_info=True)

    if include_watchlist:
        snap["watchlist"] = []
        try:
            from services.market import watchlist_manager

            if hasattr(watchlist_manager, "get_watchlist"):
                raw_wl = list(watchlist_manager.get_watchlist() or [])
                wl_items: list[dict[str, Any]] = []
                for w in raw_wl[:20]:
                    if not isinstance(w, dict):
                        continue
                    buy_p = w.get("buy_price")
                    sell_p = w.get("sell_price")
                    buy_t = w.get("buy_threshold")
                    sell_t = w.get("sell_threshold")
                    dist_buy_pct: float | None = None
                    dist_sell_pct: float | None = None
                    try:
                        if buy_p and buy_t and float(buy_p) > 0 and float(buy_t) > 0:
                            dist_buy_pct = round((float(buy_t) - float(buy_p)) / float(buy_p) * 100.0, 2)
                    except (TypeError, ValueError):
                        pass
                    try:
                        if sell_p and sell_t and float(sell_p) > 0 and float(sell_t) > 0:
                            dist_sell_pct = round((float(sell_t) - float(sell_p)) / float(sell_p) * 100.0, 2)
                    except (TypeError, ValueError):
                        pass
                    wl_items.append(
                        {
                            "typeId": int(w.get("type_id") or w.get("typeId") or 0),
                            "name": str(
                                w.get("zh_name") or w.get("name") or w.get("item_name") or w.get("en_name") or ""
                            ),
                            "buy_price": buy_p,
                            "sell_price": sell_p,
                            "added_price": w.get("added_price"),
                            "buy_threshold": buy_t,
                            "sell_threshold": sell_t,
                            "dist_to_buy_pct": dist_buy_pct,
                            "dist_to_sell_pct": dist_sell_pct,
                            "note": str(w.get("note") or ""),
                        }
                    )
                snap["watchlist"] = wl_items
        except Exception:
            log.debug("收集关注列表快照失败", exc_info=True)

    if include_inventory:
        snap["holdings_top"] = []
        snap["blueprint_summary"] = {}
        snap["plan_cost_impacts"] = []
        try:
            hangars = list(inventory_manager.get_hangars() or [])
            aggregated: list[dict[str, Any]] = []
            for hg in hangars:
                if not isinstance(hg, dict):
                    continue
                hid = int(hg.get("id") or 0)
                if hid <= 0:
                    continue
                hname = str(hg.get("name") or f"机库#{hid}")
                for row in list(inventory_manager.get_inventory_rows(hid, region_id=region_id) or []):
                    if not isinstance(row, dict):
                        continue
                    qty = int(row.get("quantity") or 0)
                    unit_p = float(row.get("unit_price") or 0.0)
                    total_v = unit_p * qty
                    if qty <= 0:
                        continue
                    raw_cost = row.get("cost_price")
                    cost_f: float | None = None
                    pnl_pct: float | None = None
                    try:
                        if raw_cost not in (None, "") and float(raw_cost) > 0:
                            cost_f = float(raw_cost)
                            if unit_p > 0:
                                pnl_pct = round((unit_p - cost_f) / cost_f * 100.0, 2)
                    except (TypeError, ValueError):
                        cost_f = None
                    aggregated.append(
                        {
                            "typeId": int(row.get("type_id") or 0),
                            "name": str(row.get("name") or ""),
                            "quantity": qty,
                            "unit_price": unit_p if unit_p > 0 else None,
                            "total_value": round(total_v, 2) if total_v > 0 else 0.0,
                            "cost_price": cost_f,
                            "floating_pnl_pct": pnl_pct,
                            "hangar_name": hname,
                        }
                    )
            aggregated.sort(key=lambda x: float(x.get("total_value") or 0.0), reverse=True)
            snap["holdings_top"] = aggregated[:15]
        except Exception:
            log.debug("收集机库持仓快照失败", exc_info=True)

        try:
            bps = list(inventory_manager.get_blueprints() or [])
            bpo_cnt = sum(1 for b in bps if isinstance(b, dict) and b.get("is_bpo"))
            snap["blueprint_summary"] = {
                "total": len(bps),
                "bpo": bpo_cnt,
                "bpc": max(0, len(bps) - bpo_cnt),
            }
        except Exception:
            log.debug("收集蓝图摘要快照失败", exc_info=True)

        try:
            from services.market import market_chain_service

            if hasattr(market_chain_service, "get_plan_cost_impacts"):
                raw_impacts = list(market_chain_service.get_plan_cost_impacts(region_id=region_id) or [])
                snap["plan_cost_impacts"] = [
                    {
                        "plan_name": str(p.get("plan_name") or p.get("product_name") or p.get("name") or ""),
                        "product_type_id": int(p.get("product_type_id") or p.get("productTypeId") or 0),
                        "runs": p.get("runs"),
                        "bom_delta_isk": p.get("bom_delta_isk"),
                        "bom_delta_pct": p.get("bom_delta_pct"),
                        "net_impact_isk": p.get("net_impact_isk"),
                        "top_driver_name": str(p.get("top_driver_name") or ""),
                        "top_driver_chg": p.get("top_driver_chg_7d")
                        if "top_driver_chg_7d" in p
                        else p.get("top_driver_chg_pct"),
                    }
                    for p in raw_impacts[:10]
                    if isinstance(p, dict)
                ]
        except Exception:
            log.debug("收集活跃制造计划成本变动失败", exc_info=True)

    # 预警在 inventory / watchlist / all 中均有用；market 仅做宏观/LP/脑浆，不塞干扰
    if include_inventory or include_watchlist:
        snap["alerts"] = []
        try:
            from services.market import market_chain_service

            if hasattr(market_chain_service, "get_affected_plan_alerts"):
                raw_alerts = list(market_chain_service.get_affected_plan_alerts(region_id=region_id) or [])
                snap["alerts"] = [
                    {
                        "typeId": int(a.get("typeId") or a.get("type_id") or 0),
                        "name": str(a.get("name") or ""),
                        "source": str(a.get("source") or a.get("plan_name") or ""),
                        "chg_pct": a.get("chg_pct") if "chg_pct" in a else a.get("chg"),
                        "impact_isk": a.get("impact_isk") if "impact_isk" in a else a.get("impact"),
                    }
                    for a in raw_alerts[:8]
                    if isinstance(a, dict)
                ]
        except Exception:
            log.debug("收集预警快照失败", exc_info=True)

    # 构建确定性候选标的池（最多 18 个，供 LLM 严格引用 & 后置校验）
    candidates_map: dict[int, dict[str, Any]] = {}

    def _register_candidate(
        tid: int,
        name: str,
        *,
        sell_price: float | None = None,
        buy_price: float | None = None,
        chg_7d: float | None = None,
        daily_isk_30d: float | None = None,
        margin_pct: float | None = None,
        buy_threshold: float | None = None,
        sell_threshold: float | None = None,
    ) -> None:
        if tid <= 0:
            return
        if tid not in candidates_map:
            if len(candidates_map) >= 18:
                return
            candidates_map[tid] = {
                "typeId": tid,
                "name": str(name or tid),
                "sell_price": None,
                "buy_price": None,
                "spread_pct": None,
                "chg_7d": None,
                "daily_isk_30d": None,
                "margin_pct": None,
                "has_blueprint": False,
            }
        entry = candidates_map[tid]
        if name and not entry["name"]:
            entry["name"] = str(name)
        if sell_price is not None and float(sell_price) > 0 and entry["sell_price"] is None:
            entry["sell_price"] = round(float(sell_price), 2)
        if buy_price is not None and float(buy_price) > 0 and entry["buy_price"] is None:
            entry["buy_price"] = round(float(buy_price), 2)
        if chg_7d is not None and entry["chg_7d"] is None:
            try:
                entry["chg_7d"] = round(float(chg_7d), 2)
            except (TypeError, ValueError):
                pass
        if daily_isk_30d is not None and entry["daily_isk_30d"] is None:
            try:
                entry["daily_isk_30d"] = round(float(daily_isk_30d), 2)
            except (TypeError, ValueError):
                pass
        if margin_pct is not None and entry["margin_pct"] is None:
            try:
                entry["margin_pct"] = round(float(margin_pct), 2)
            except (TypeError, ValueError):
                pass
        if buy_threshold is not None and float(buy_threshold) > 0:
            entry["_buy_threshold"] = float(buy_threshold)
        if sell_threshold is not None and float(sell_threshold) > 0:
            entry["_sell_threshold"] = float(sell_threshold)

    for c in snap.get("chains") or []:
        if not isinstance(c, dict):
            continue
        sp7 = c.get("spread_7d")
        for m in c.get("top_movers") or []:
            if isinstance(m, dict):
                _register_candidate(
                    int(m.get("typeId") or 0),
                    str(m.get("name") or ""),
                    chg_7d=m.get("chg_7d"),
                    daily_isk_30d=m.get("daily_isk"),
                    margin_pct=sp7 if isinstance(sp7, (int, float)) else None,
                )

    for w in snap.get("watchlist") or []:
        if isinstance(w, dict):
            _register_candidate(
                int(w.get("typeId") or 0),
                str(w.get("name") or ""),
                sell_price=w.get("sell_price"),
                buy_price=w.get("buy_price"),
                buy_threshold=w.get("buy_threshold"),
                sell_threshold=w.get("sell_threshold"),
            )

    for h in snap.get("holdings_top") or []:
        if isinstance(h, dict):
            _register_candidate(
                int(h.get("typeId") or 0),
                str(h.get("name") or ""),
                sell_price=h.get("unit_price"),
                margin_pct=h.get("floating_pnl_pct"),
            )

    for lp in snap.get("lp_top") or []:
        if isinstance(lp, dict):
            _register_candidate(
                int(lp.get("typeId") or 0),
                str(lp.get("name") or ""),
                daily_isk_30d=lp.get("daily_isk_30d"),
            )

    cand_tids = list(candidates_map.keys())
    if cand_tids:
        # 补齐最新 sell_price / buy_price
        missing_price_tids = [t for t, e in candidates_map.items() if e["sell_price"] is None or e["buy_price"] is None]
        if missing_price_tids:
            price_map = ai_brief_repo.fetch_latest_market_prices(region_id, missing_price_tids)
            for tid_r, (sell_v, buy_v) in price_map.items():
                e = candidates_map.get(tid_r)
                if not e:
                    continue
                if e["sell_price"] is None and sell_v is not None:
                    e["sell_price"] = sell_v
                if e["buy_price"] is None and buy_v is not None:
                    e["buy_price"] = buy_v

        # 批量检查是否有制造蓝图
        try:
            from services.industry import bom_cost_engine
            from services.infra.database_manager import get_db

            with get_db().connect("bp", "ref") as conn:
                bp_map = bom_cost_engine.batch_load_blueprint_products(conn, cand_tids)
                for tid_k, entry in candidates_map.items():
                    if tid_k in bp_map:
                        entry["has_blueprint"] = True
        except Exception:
            log.debug("批量检查候选标的蓝图失败", exc_info=True)

        for entry in candidates_map.values():
            sp = entry.get("sell_price")
            bp = entry.get("buy_price")
            if isinstance(sp, (int, float)) and isinstance(bp, (int, float)) and sp > 0 and bp > 0:
                entry["spread_pct"] = round((sp - bp) / sp * 100.0, 2)

    snap["candidates"] = list(candidates_map.values())
    with _BRIEF_SNAPSHOT_LOCK:
        expired = [k for k, (ts, _) in _BRIEF_SNAPSHOT_CACHE.items() if (now_mono - ts) >= _BRIEF_SNAPSHOT_TTL_SEC]
        for k in expired:
            _BRIEF_SNAPSHOT_CACHE.pop(k, None)
        _BRIEF_SNAPSHOT_CACHE[cache_key] = (now_mono, copy.deepcopy(snap))
    return snap


_VALID_BRIEF_DIRECTIONS = frozenset({"long", "short", "neutral", "arb"})
_VALID_BRIEF_HORIZONS = frozenset({"1d", "7d", "30d"})
_VALID_BRIEF_RISK_LEVELS = frozenset({"low", "med", "high"})


def _safe_pos_float(val: Any) -> float:
    import math

    try:
        f = float(val or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return f if (math.isfinite(f) and f > 0.0) else 0.0


def _build_cand_lookup(snapshot: dict[str, Any] | None) -> dict[int, dict[str, Any]]:
    """从快照构建 typeId -> 元数据字典（候选池 + 关注 + 持仓 + 产业链 + LP）。"""
    out: dict[int, dict[str, Any]] = {}
    if not isinstance(snapshot, dict):
        return out

    def _merge(tid_raw: Any, src: dict[str, Any], name_keys: tuple[str, ...] = ("name", "itemName")) -> None:
        try:
            tid = int(tid_raw or 0)
        except (TypeError, ValueError):
            return
        if tid <= 0:
            return
        rec = out.setdefault(
            tid,
            {
                "typeId": tid,
                "name": "",
                "sell_price": 0.0,
                "buy_price": 0.0,
                "has_blueprint": False,
                "buy_threshold": 0.0,
                "sell_threshold": 0.0,
            },
        )
        if not rec["name"]:
            for nk in name_keys:
                nv = str(src.get(nk) or "").strip()
                if nv:
                    rec["name"] = nv
                    break
        sp = _safe_pos_float(src.get("sell_price") or src.get("unit_price"))
        if sp > 0 and rec["sell_price"] <= 0:
            rec["sell_price"] = sp
        bp = _safe_pos_float(src.get("buy_price"))
        if bp > 0 and rec["buy_price"] <= 0:
            rec["buy_price"] = bp
        if src.get("has_blueprint"):
            rec["has_blueprint"] = True
        bt = _safe_pos_float(src.get("buy_threshold") or src.get("_buy_threshold"))
        if bt > 0 and rec["buy_threshold"] <= 0:
            rec["buy_threshold"] = bt
        st = _safe_pos_float(src.get("sell_threshold") or src.get("_sell_threshold"))
        if st > 0 and rec["sell_threshold"] <= 0:
            rec["sell_threshold"] = st

    for item in snapshot.get("candidates") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for item in snapshot.get("watchlist") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for item in snapshot.get("holdings_top") or []:
        if isinstance(item, dict):
            _merge(item.get("typeId") or item.get("type_id"), item)
    for ch in snapshot.get("chains") or []:
        if isinstance(ch, dict):
            for mv in ch.get("top_movers") or []:
                if isinstance(mv, dict):
                    _merge(mv.get("typeId") or mv.get("type_id"), mv)
    for lp in snapshot.get("lp_top") or []:
        if isinstance(lp, dict):
            _merge(lp.get("typeId") or lp.get("type_id"), lp)
    return out


def _normalize_brief_direction(raw_dir: Any, category: str = "") -> str:
    d = str(raw_dir or "").strip().lower()
    if d in _VALID_BRIEF_DIRECTIONS:
        return d
    if "套利" in category or "arb" in d:
        return "arb"
    if _is_bearish_brief_category(category):
        return "short"
    if any(k in category for k in ("建仓", "囤货", "机会", "调仓", "做多", "买入")):
        return "long"
    return "neutral"


def _ground_brief_cards(
    cards: list[dict[str, Any]],
    snapshot: dict[str, Any] | None = None,
    prev_cards: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """对研判卡片执行严格后置校验、默认预警线填充与 diffBadge 计算。"""
    import math

    cand_by_id = _build_cand_lookup(snapshot)
    has_snap_cands = bool(cand_by_id)
    prev_by_tid: dict[int, str] = {}
    if isinstance(prev_cards, list):
        for pc in prev_cards:
            if not isinstance(pc, dict):
                continue
            try:
                ptid = int(pc.get("typeId") or 0)
            except (TypeError, ValueError):
                ptid = 0
            if ptid > 0 and ptid not in prev_by_tid:
                prev_by_tid[ptid] = _normalize_brief_direction(pc.get("direction"), str(pc.get("category") or ""))

    grounded: list[dict[str, Any]] = []
    for raw in cards:
        if not isinstance(raw, dict):
            continue
        card = dict(raw)
        category = str(card.get("category") or "研判")
        direction = _normalize_brief_direction(card.get("direction"), category)
        try:
            tid = int(card.get("typeId") or 0)
        except (TypeError, ValueError):
            tid = 0

        item_name = str(card.get("itemName") or "")
        has_bp = False
        cur_price = 0.0
        wl_buy_th = 0.0
        wl_sell_th = 0.0

        if tid > 0:
            if has_snap_cands and tid not in cand_by_id:
                tid = 0
            elif tid in cand_by_id:
                meta = cand_by_id[tid]
                if meta["name"]:
                    item_name = meta["name"]
                has_bp = bool(meta["has_blueprint"])
                cur_price = _safe_pos_float(meta["sell_price"]) or _safe_pos_float(meta["buy_price"])
                wl_buy_th = _safe_pos_float(meta["buy_threshold"])
                wl_sell_th = _safe_pos_float(meta["sell_threshold"])

        buy_line = _safe_pos_float(card.get("buyLine"))
        sell_line = _safe_pos_float(card.get("sellLine"))
        stop_loss = _safe_pos_float(card.get("stopLoss"))

        if buy_line > 0 and sell_line > 0 and buy_line >= sell_line:
            buy_line, sell_line = sell_line, buy_line

        if tid > 0 and cur_price > 0 and (buy_line <= 0 or sell_line <= 0):
            if buy_line <= 0:
                if wl_buy_th > 0:
                    buy_line = round(wl_buy_th, 2)
                elif direction == "short":
                    buy_line = round(cur_price * 0.90, 2)
                else:
                    buy_line = round(cur_price * 0.94, 2)
            if sell_line <= 0:
                if wl_sell_th > 0:
                    sell_line = round(wl_sell_th, 2)
                elif direction == "short":
                    sell_line = round(cur_price * 1.02, 2)
                else:
                    sell_line = round(cur_price * 1.09, 2)
            if buy_line >= sell_line:
                buy_line, sell_line = sell_line, buy_line

        try:
            roi = float(card.get("expectedRoiPct") or 0.0)
            if not math.isfinite(roi):
                roi = 0.0
        except (TypeError, ValueError):
            roi = 0.0

        horizon = str(card.get("horizon") or "7d").strip().lower()
        if horizon not in _VALID_BRIEF_HORIZONS:
            horizon = "7d"

        try:
            raw_conf = card.get("confidence")
            conf = int(float(raw_conf if raw_conf not in (None, "") else 50))
        except (TypeError, ValueError):
            conf = 50
        conf = max(0, min(100, conf))

        risk = str(card.get("riskLevel") or "med").strip().lower()
        if risk not in _VALID_BRIEF_RISK_LEVELS:
            risk = "med"

        diff_badge = ""
        if prev_cards is not None and tid > 0:
            prev_dir = prev_by_tid.get(tid)
            if prev_dir is None:
                diff_badge = "新增"
            elif prev_dir == direction:
                diff_badge = "维持"
            else:
                diff_badge = "方向反转"

        grounded.append(
            {
                "category": category,
                "categoryToken": str(card.get("categoryToken") or "ACCENT_CYAN"),
                "direction": direction,
                "typeId": tid,
                "itemName": item_name,
                "title": str(card.get("title") or ""),
                "reason": str(card.get("reason") or ""),
                "evidence": str(card.get("evidence") or ""),
                "actionHint": str(card.get("actionHint") or ""),
                "buyLine": round(buy_line, 2) if buy_line > 0 else 0.0,
                "sellLine": round(sell_line, 2) if sell_line > 0 else 0.0,
                "stopLoss": round(stop_loss, 2) if stop_loss > 0 else 0.0,
                "expectedRoiPct": round(roi, 2),
                "horizon": horizon,
                "confidence": conf,
                "riskLevel": risk,
                "hasBlueprint": has_bp,
                "currentPrice": round(cur_price, 2) if cur_price > 0 else 0.0,
                "currentPriceText": _fmt_brief_price(cur_price if cur_price > 0 else None),
                "diffBadge": diff_badge,
            }
        )
    return grounded


def _build_fallback_market_brief(
    snap: dict[str, Any],
    prev_cards: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    """未配置 AI 密钥或调用失败时的确定性本地研判（只使用快照里的真实数据）。"""
    summary: list[str] = []
    cards: list[dict[str, Any]] = []

    chains = [c for c in (snap.get("chains") or []) if isinstance(c, dict)]
    scored_chains = []
    for c in chains:
        sp = c.get("spread_7d")
        if isinstance(sp, (int, float)):
            scored_chains.append((float(sp), c))
    scored_chains.sort(key=lambda x: x[0], reverse=True)

    if scored_chains:
        best_sp, best_c = scored_chains[0]
        summary.append(f"近 7 日毛利剪刀差最强产业链：{best_c.get('name') or best_c.get('key')}（{best_sp:+.1f}pp）")
        if best_sp >= 0.5:
            mv = (best_c.get("top_movers") or [{}])[0]
            cards.append(
                {
                    "category": "制造机会",
                    "categoryToken": "ACCENT_GREEN",
                    "direction": "long",
                    "title": f"{best_c.get('name') or best_c.get('key')} 毛利扩张",
                    "reason": f"7日剪刀差 {best_sp:+.1f}pp，成品端相对原料走强。",
                    "evidence": f"成品 {best_c.get('product_chg_7d', '—')} / 原料 {best_c.get('cost_chg_7d', '—')}",
                    "typeId": int(mv.get("typeId") or 0),
                    "itemName": str(mv.get("name") or ""),
                    "actionHint": "查看产业链与代表物品",
                    "expectedRoiPct": round(max(0.0, best_sp), 2),
                    "horizon": "7d",
                    "confidence": 65,
                    "riskLevel": "med",
                }
            )
        worst_sp, worst_c = scored_chains[-1]
        if worst_sp <= -0.5:
            mv = (worst_c.get("top_movers") or [{}])[0]
            cards.append(
                {
                    "category": "成本风险",
                    "categoryToken": "ACCENT_RED",
                    "direction": "short",
                    "title": f"{worst_c.get('name') or worst_c.get('key')} 成本承压",
                    "reason": f"7日剪刀差 {worst_sp:+.1f}pp，原料涨速快于成品或成品走弱。",
                    "evidence": f"成品 {worst_c.get('product_chg_7d', '—')} / 原料 {worst_c.get('cost_chg_7d', '—')}",
                    "typeId": int(mv.get("typeId") or 0),
                    "itemName": str(mv.get("name") or ""),
                    "actionHint": "复核排产利润",
                    "expectedRoiPct": round(abs(worst_sp), 2),
                    "horizon": "7d",
                    "confidence": 60,
                    "riskLevel": "high" if worst_sp <= -3.0 else "med",
                }
            )

    alerts = [a for a in (snap.get("alerts") or []) if isinstance(a, dict)]
    if alerts:
        top_alert = alerts[0]
        chg_v = top_alert.get("chg_pct")
        chg_txt = f"{float(chg_v):+.1f}%" if isinstance(chg_v, (int, float)) else "—"
        summary.append(f"受影响制造计划/机库物料共 {len(alerts)} 项，首位：{top_alert.get('name') or '—'}（{chg_txt}）")
        cards.append(
            {
                "category": "库存/计划预警",
                "categoryToken": "ACCENT_YELLOW",
                "direction": "short" if isinstance(chg_v, (int, float)) and chg_v >= 5.0 else "neutral",
                "title": f"{top_alert.get('name') or '物料异动'} 波动提醒",
                "reason": f"近期价格变化 {chg_txt}，涉及来源：{top_alert.get('source') or '产线/机库'}。",
                "evidence": f"估算影响 {top_alert.get('impact_isk') or '—'}",
                "typeId": int(top_alert.get("typeId") or 0),
                "itemName": str(top_alert.get("name") or ""),
                "actionHint": "打开物品详情核对挂单",
                "horizon": "7d",
                "confidence": 60,
                "riskLevel": "med",
            }
        )

    baro = snap.get("barometer") or {}
    farm_net = baro.get("skill_farm_monthly_net")
    if isinstance(farm_net, (int, float)):
        summary.append(f"技能农场月净盈亏约 {farm_net / 1e6:+.1f}M ISK（参考 500 PLEX 月卡口径）")
        cards.append(
            {
                "category": "PLEX / 脑浆",
                "categoryToken": "ACCENT_CYAN" if farm_net >= 0 else "ACCENT_ORANGE",
                "direction": "arb" if farm_net >= 0 else "neutral",
                "title": "技能农场收益监控",
                "reason": "按当前 PLEX 与注入器/提取器价格估算。",
                "evidence": f"月净盈亏 {farm_net / 1e6:+.1f}M ISK",
                "typeId": 0,
                "itemName": "",
                "actionHint": "前往 PLEX / 脑浆页查看明细",
                "horizon": "30d",
                "confidence": 70,
                "riskLevel": "low" if farm_net >= 0 else "med",
            }
        )

    lp_top = [r for r in (snap.get("lp_top") or []) if isinstance(r, dict)]
    if lp_top:
        best_lp = lp_top[0]
        rate_v = best_lp.get("isk_per_lp")
        rate_txt = f"{float(rate_v):,.0f} ISK/LP" if isinstance(rate_v, (int, float)) else "—"
        summary.append(f"LP 兑换榜首：{best_lp.get('corp_name') or '—'} · {best_lp.get('name') or '—'}（{rate_txt}）")
        cards.append(
            {
                "category": "LP 兑换",
                "categoryToken": "ACCENT_PURPLE",
                "direction": "arb",
                "title": f"{best_lp.get('name') or '高汇率物品'} 兑换机会",
                "reason": f"{best_lp.get('corp_name') or ''} 汇率领先。",
                "evidence": rate_txt,
                "typeId": int(best_lp.get("typeId") or 0),
                "itemName": str(best_lp.get("name") or ""),
                "actionHint": "前往 LP 商店核实流动性",
                "horizon": "7d",
                "confidence": 65,
                "riskLevel": "low",
            }
        )

    if not summary:
        summary.append("当前本地市场快照数据较少，请先同步价格与产业链后再生成研判。")
    return summary[:5], _ground_brief_cards(cards[:6], snapshot=snap, prev_cards=prev_cards)


def _try_decode_json_dict(candidate: str) -> dict[str, Any] | None:
    """尝试将候选文本解析为 JSON dict（兼容尾逗号等常见 LLM 轻微格式偏差）。"""
    s = candidate.strip()
    if not s:
        return None
    for attempt in (s, re.sub(r",\s*([}\]])", r"\1", s)):
        try:
            obj = json.loads(attempt)
            if isinstance(obj, dict):
                return obj
        except Exception:
            log.debug("services/ai_brief_service.py:842 suppressed exception", exc_info=True)
            continue
    return None


def _extract_brief_dict(text: str) -> dict[str, Any] | None:
    """从可能包含思考标签、Markdown 代码块或前后说明的回复中提取目标 JSON 对象。"""
    # 1. 剥离推理模型的 <think> / <reasoning> / <thought> 思考过程
    cleaned = re.sub(
        r"<(?:think|thinking|reasoning|thought)>[\s\S]*?</(?:think|thinking|reasoning|thought)>",
        "",
        text,
        flags=re.IGNORECASE,
    ).strip()
    if not cleaned:
        cleaned = text

    def _unwrap(obj: dict[str, Any]) -> dict[str, Any] | None:
        if "summary" in obj or "cards" in obj:
            return obj
        for wrap_key in ("data", "brief", "result", "output"):
            inner = obj.get(wrap_key)
            if isinstance(inner, dict) and ("summary" in inner or "cards" in inner):
                return inner
        return None

    # 2. 优先解析 Markdown 代码块（从后往前，防止前面的示例块干扰）
    fenced = re.findall(r"```(?:json|JSON)?\s*([\s\S]*?)```", cleaned)
    for block in reversed(fenced):
        obj = _try_decode_json_dict(block)
        if obj is not None:
            unwrapped = _unwrap(obj)
            if unwrapped is not None:
                return unwrapped

    # 3. 整体直接解析
    direct = _try_decode_json_dict(cleaned)
    if direct is not None:
        unwrapped = _unwrap(direct)
        if unwrapped is not None:
            return unwrapped

    # 4. 使用 JSONDecoder.raw_decode 扫描所有 `{` 起点，避免前后说明文本里的花括号干扰
    decoder = json.JSONDecoder()
    fallback_dict: dict[str, Any] | None = None
    pos = 0
    while True:
        idx = cleaned.find("{", pos)
        if idx < 0:
            break
        try:
            obj, end_idx = decoder.raw_decode(cleaned, idx)
            if isinstance(obj, dict):
                unwrapped = _unwrap(obj)
                if unwrapped is not None:
                    return unwrapped
                if fallback_dict is None:
                    fallback_dict = obj
            pos = max(idx + 1, end_idx)
            continue
        except Exception:
            log.debug("services/ai_brief_service.py:902 suppressed exception", exc_info=True)
        pos = idx + 1

    # 5. 兜底：截取首 `{` 到尾 `}` 并清理尾逗号再试
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        obj = _try_decode_json_dict(cleaned[start : end + 1])
        if obj is not None:
            unwrapped = _unwrap(obj)
            if unwrapped is not None:
                return unwrapped
            if fallback_dict is None:
                fallback_dict = obj

    # 6. 截断 JSON 自动补全修复（应对推理模型触及 max_tokens 导致尾部未闭合）
    if start >= 0:
        repaired = _repair_truncated_json(cleaned[start:])
        if repaired is not None:
            unwrapped = _unwrap(repaired)
            if unwrapped is not None:
                return unwrapped
            if fallback_dict is None:
                fallback_dict = repaired

    return fallback_dict


def _repair_truncated_json(raw: str) -> dict[str, Any] | None:
    """尝试修复因 max_tokens 截断而未闭合的 JSON 对象，保留已完整生成的 summary / cards。"""
    s = str(raw or "").strip()
    if not s.startswith("{"):
        return None

    # 逐步回退到最后一个可能合法的分隔点（`,` / `}` / `]` / `"`），补齐未闭合的引号和括号栈
    def _close_prefix(prefix: str) -> dict[str, Any] | None:
        in_str = False
        escaped = False
        stack: list[str] = []
        for ch in prefix:
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    stack.append("}")
                elif ch == "[":
                    stack.append("]")
                elif ch in ("}", "]") and stack and stack[-1] == ch:
                    stack.pop()
        candidate = prefix
        if in_str:
            if escaped:
                candidate = candidate[:-1]
            candidate += '"'
        # 去掉末尾悬挂逗号或冒号
        candidate = re.sub(r"[,:\s]+$", "", candidate)
        candidate += "".join(reversed(stack))
        return _try_decode_json_dict(candidate)

    direct = _close_prefix(s)
    if direct is not None:
        return direct
    # 若末尾停在半个 key/value 上，向前退到上一个完整元素边界（`}` 或 `]` 或 `,`）
    for cut_char in ("}", "]", ","):
        idx = s.rfind(cut_char)
        while idx > 1:
            part = s[: idx + (0 if cut_char == "," else 1)]
            repaired = _close_prefix(part)
            if repaired is not None:
                return repaired
            idx = s.rfind(cut_char, 0, idx)
    return None


def _parse_llm_brief_json(
    raw_text: str,
    snapshot: dict[str, Any] | None = None,
    prev_cards: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[dict[str, Any]]] | None:
    """从 LLM 回复中提取严格 JSON `{summary: [...], cards: [...]}` 并执行后置校验。"""
    text = str(raw_text or "").strip()
    if not text:
        return None
    parsed = _extract_brief_dict(text)
    if not isinstance(parsed, dict):
        log.warning("AI 研判 JSON 解析失败（长度=%d），片段=%r", len(text), text[:240])
        return None
    raw_summary = parsed.get("summary")
    raw_cards = parsed.get("cards")
    if isinstance(raw_summary, str):
        summary = [line.strip(" -•*\t") for line in raw_summary.splitlines() if line.strip(" -•*\t")]
    elif isinstance(raw_summary, list):
        summary = [str(s).strip() for s in raw_summary if str(s).strip()]
    else:
        summary = []
    raw_card_list = [c for c in raw_cards[:8] if isinstance(c, dict)] if isinstance(raw_cards, list) else []
    cards = _ground_brief_cards(raw_card_list, snapshot=snapshot, prev_cards=prev_cards)
    if not summary and not cards:
        log.warning("AI 研判 JSON 缺少有效 summary/cards，keys=%s", list(parsed.keys()))
        return None
    return summary[:6], cards


def _is_ai_brief_ready(config: Any) -> bool:
    """判断 AI 研判配置是否就绪（本地免密服务有 base_url，或云端服务有 api_key）。"""
    requires_key = bool(getattr(config, "requires_api_key", True))
    base_url = str(getattr(config, "base_url", "") or "").strip()
    api_key = str(getattr(config, "api_key", "") or "").strip()
    return (not requires_key and bool(base_url)) or (requires_key and bool(api_key))


def _detect_ai_brief_mode_label() -> str:
    """实时检测当前 AI 研判模式标签。"""
    try:
        config = ai_settings.load_ai_config()
        if _is_ai_brief_ready(config):
            label = str(getattr(config, "model", "") or getattr(config, "provider", "") or "").strip()
            return f"AI 深度研判就绪（{label}）" if label else "AI 深度研判就绪"
    except Exception:
        log.debug("检测 AI 研判配置失败", exc_info=True)
    return "本地数据研判（未配置 AI 密钥）"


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


def _fmt_brief_price(val: float | None) -> str:
    if val is None or val <= 0:
        return "—"
    abs_v = abs(val)
    if abs_v >= 1e9:
        return f"{val / 1e9:.2f}B"
    if abs_v >= 1e6:
        return f"{val / 1e6:.2f}M"
    if abs_v >= 1e3:
        return f"{val / 1e3:.1f}K"
    return f"{val:,.2f}"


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


def _is_bearish_brief_category(category: str) -> bool:
    cat = str(category or "")
    return any(k in cat for k in ("止盈", "清仓", "风险", "减仓", "做空", "卖出"))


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
