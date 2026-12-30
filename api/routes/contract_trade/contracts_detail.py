"""公共合同明细、拍卖实盘出价、个人合同及游戏内打开路由。"""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi import APIRouter, Query

from core.logger import log
from domain import contract_analysis as ca
from services.esi import character_trade_profile, esi_oauth_service
from services.importers import getcontracts
from services.infra import name_resolver
from services.market import contract_service, trade_math

from .._i18n_text import text as t

router = APIRouter()

_BIDS_CACHE_TTL_S = 30.0
_BIDS_CACHE_MAX = 256
_BIDS_CACHE_LOCK = threading.RLock()
_BIDS_CACHE: dict[int, tuple[float, dict[str, Any]]] = {}


def _put_bounded_cache(cache: dict[Any, tuple[float, Any]], key: Any, val: Any, max_size: int) -> None:
    """向有界 TTL 缓存写入条目，超出上限时淘汰最旧时间戳条目。"""
    if len(cache) >= max_size:
        oldest_key = min(cache.items(), key=lambda kv: kv[1][0])[0]
        cache.pop(oldest_key, None)
    cache[key] = (time.monotonic(), val)


def _resolve_tax_profile(region_id: int | None, char_name: str) -> dict[str, Any]:
    """解析角色真实交易税率与中介费率（直接读取 char_config.json）；未绑定时返回 7.5% / 3.0%。"""
    rid = int(region_id) if region_id is not None and region_id > 0 else contract_service.FALLBACK_REGION_ID
    name = char_name.strip()
    if not name:
        return {
            "char_name": "",
            "sales_tax_rate": 0.075,
            "broker_fee_rate": 0.03,
            "source": "default",
        }
    try:
        cfg_name, cfg_entry = character_trade_profile._resolve_char_config_entry(char_name=name)
        if not cfg_entry:
            return {
                "char_name": name,
                "sales_tax_rate": 0.075,
                "broker_fee_rate": 0.03,
                "source": "default",
            }
        acc, br, _abr = character_trade_profile._skills_from_char_config(cfg_entry)
        fac, corp, has_st = character_trade_profile._standings_from_char_config(cfg_entry, rid)
        return {
            "char_name": cfg_name or name,
            "sales_tax_rate": trade_math.sales_tax_rate(acc),
            "broker_fee_rate": trade_math.npc_broker_rate(br, fac, corp),
            "standings_source": "char_config" if has_st else "default",
            "source": "char_config",
        }
    except Exception:
        log.warning("读取角色交易税率失败: char=%s", name, exc_info=True)
        return {
            "char_name": name,
            "sales_tax_rate": 0.075,
            "broker_fee_rate": 0.03,
            "source": "default",
        }


def _resolve_token_char_id_by_name(char_name: str) -> int | None:
    """按显示名或角色配置映射解析 ESI character_id。"""
    name = char_name.strip()
    if not name:
        return None
    tokens = esi_oauth_service.list_token_rows()
    hit = next((r for r in tokens if str(r.get("character_name") or "").strip() == name), None)
    if hit and hit.get("character_id"):
        return int(hit["character_id"])
    try:
        _cfg_name, cfg_entry = character_trade_profile._resolve_char_config_entry(char_name=name)
        if cfg_entry:
            esi_cid = int(cfg_entry.get("esi_character_id") or 0)
            if esi_cid > 0:
                return esi_cid
            esi_ename = str(cfg_entry.get("esi_name") or "").strip()
            if esi_ename:
                hit2 = next((r for r in tokens if str(r.get("character_name") or "").strip() == esi_ename), None)
                if hit2 and hit2.get("character_id"):
                    return int(hit2["character_id"])
    except Exception:
        log.debug("通过 char_name 解析角色 ID 失败: %s", name, exc_info=True)
    return None


@router.get("/contracts/personal")
def get_personal_contracts(
    character_id: int | None = Query(default=None),
    char_name: str | None = Query(default=None),
) -> dict[str, Any]:
    """拉取角色个人合同列表并补齐地点名称、剩余时间、金额摘要与收发方向字段。"""
    from datetime import UTC, datetime

    target_cid = character_id
    if target_cid is None and char_name:
        target_cid = _resolve_token_char_id_by_name(char_name)

    res = esi_oauth_service.fetch_character_contracts(target_cid)
    if not res.get("ok"):
        return {
            "ok": False,
            "items": [],
            "character_id": res.get("character_id") or target_cid,
            "error": str(res.get("error") or "拉取个人合同失败"),
            "error_code": res.get("error_code"),
        }

    resolved_cid = int(res.get("character_id") or target_cid or 0)

    raw_items: list[dict[str, Any]] = list(res.get("items") or [])
    loc_ids: set[int] = set()
    for it in raw_items:
        for k in ("start_location_id", "end_location_id"):
            lid = int(it.get(k) or 0)
            if 0 < lid < 1_000_000_000_000:
                loc_ids.add(lid)
    station_map: dict[int, tuple[str, str]] = {}
    if loc_ids:
        try:
            station_map = name_resolver.resolve_stations_by_ids(loc_ids)
        except Exception:
            log.debug("个人合同补齐空间站名失败", exc_info=True)

    now_dt = datetime.now(UTC)
    items: list[dict[str, Any]] = []
    for it in raw_items:
        s_lid = int(it.get("start_location_id") or 0)
        e_lid = int(it.get("end_location_id") or 0)
        s_name = station_map[s_lid][0] if s_lid in station_map else (f"建筑 #{s_lid}" if s_lid > 0 else "")
        e_name = station_map[e_lid][0] if e_lid in station_map else (f"建筑 #{e_lid}" if e_lid > 0 else "")

        exp_raw = str(it.get("date_expired") or "").strip()
        remaining_text = ""
        remaining_seconds = 0
        if exp_raw:
            try:
                exp_iso = exp_raw[:-1] + "+00:00" if exp_raw.endswith("Z") else exp_raw
                exp_dt = datetime.fromisoformat(exp_iso)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=UTC)
                rem_s = int((exp_dt - now_dt).total_seconds())
                remaining_seconds = max(0, rem_s)
                if rem_s <= 0:
                    remaining_text = "已过期"
                else:
                    days, rem = divmod(rem_s, 86400)
                    hours = rem // 3600
                    remaining_text = f"{days}天{hours}小时" if days > 0 else f"{max(1, hours)}小时"
            except ValueError:
                remaining_text = ""

        c_type = str(it.get("type") or "")
        price = float(it.get("price") or 0.0)
        reward = float(it.get("reward") or 0.0)
        collateral = float(it.get("collateral") or 0.0)
        amount = reward if c_type == "courier" and reward > 0 else price

        issuer_id = int(it.get("issuer_id") or 0)
        is_issuer = (issuer_id == resolved_cid) if resolved_cid > 0 else False
        items.append(
            {
                "contract_id": int(it.get("contract_id") or 0),
                "type": c_type,
                "status": str(it.get("status") or ""),
                "availability": str(it.get("availability") or ""),
                "title": str(it.get("title") or "").strip() or f"合同 #{it.get('contract_id')}",
                "issuer_id": issuer_id,
                "assignee_id": int(it.get("assignee_id") or 0),
                "is_issuer": is_issuer,
                "direction": "outgoing" if is_issuer else "incoming",
                "start_location_id": s_lid,
                "start_location_name": s_name,
                "end_location_id": e_lid,
                "end_location_name": e_name,
                "location_name": s_name or e_name,
                "volume": float(it.get("volume") or 0.0),
                "price": price,
                "reward": reward,
                "collateral": collateral,
                "amount": amount,
                "date_issued": it.get("date_issued"),
                "date_expired": exp_raw or None,
                "remaining_seconds": remaining_seconds,
                "remaining_text": remaining_text,
            }
        )

    return {
        "ok": True,
        "character_id": res.get("character_id"),
        "character_name": res.get("character_name"),
        "items": items,
    }


@router.get("/contracts/{contract_id}/bids")
def get_contract_bids(contract_id: int) -> dict[str, Any]:
    """实时核验拍卖合同最新实盘出价（带 30 秒内存缓存）。"""
    cid = int(contract_id)
    now = time.monotonic()
    with _BIDS_CACHE_LOCK:
        hit = _BIDS_CACHE.get(cid)
        if hit and now - hit[0] < _BIDS_CACHE_TTL_S:
            return {**hit[1], "cached": True}
    res = getcontracts.fetch_auction_bids(cid)
    if res.get("ok"):
        with _BIDS_CACHE_LOCK:
            _put_bounded_cache(_BIDS_CACHE, cid, res, _BIDS_CACHE_MAX)
    return {**res, "cached": False}


@router.post("/contracts/{contract_id}/open-in-game")
def open_contract_in_game_route(contract_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """通过 ESI `POST /ui/openwindow/contract/` 在游戏客户端打开指定合同窗口。"""
    body = payload or {}
    char_name = str(body.get("char_name") or "").strip()
    tokens = esi_oauth_service.list_token_rows()
    if not tokens:
        return {
            "ok": False,
            "code": "not_authorized",
            "message": t("尚未绑定任何 ESI 角色，请先在人物设置中完成授权", "No ESI character authorized yet"),
        }

    target_row: dict[str, Any] | None = None
    if char_name:
        target_row = next((r for r in tokens if str(r.get("character_name") or "") == char_name), None)
        if target_row is None:
            try:
                _cfg_name, cfg_entry = character_trade_profile._resolve_char_config_entry(char_name=char_name)
                if cfg_entry:
                    esi_cid = int(cfg_entry.get("esi_character_id") or 0)
                    esi_ename = str(cfg_entry.get("esi_name") or "").strip()
                    if esi_cid > 0:
                        target_row = next((r for r in tokens if int(r.get("character_id") or 0) == esi_cid), None)
                    if target_row is None and esi_ename:
                        target_row = next(
                            (r for r in tokens if str(r.get("character_name") or "").strip() == esi_ename),
                            None,
                        )
            except Exception:
                target_row = None
    if target_row is None:
        if char_name:
            return {
                "ok": False,
                "code": "character_not_found",
                "message": t(f"未找到已授权角色：{char_name}", f"Authorized character not found: {char_name}"),
            }
        target_row = tokens[0]

    char_id = int(target_row.get("character_id") or 0)
    return esi_oauth_service.open_contract_in_game(char_id, int(contract_id))


@router.get("/contracts/{contract_id}/items")
def get_contract_items(
    contract_id: int,
    region_id: int | None = None,
    region: str = "",
    price_type: str = "sell",
    char_name: str = "",
) -> dict[str, Any]:
    """查询单份公共合同物品明细（含双口径估值、蓝图套利拆解与风险高亮）。"""
    import api.routes.contract_trade.contract_queries as _cq
    import api.routes.contract_trade.schemas as _schemas
    from services.infra import name_resolver
    from services.infra.database_manager import get_db

    norm_price_type = _schemas._validate_side(price_type, "price_type")
    if not _schemas._table_exists("mkt", "contract_items"):
        return {
            "contract_id": contract_id,
            "region_id": region_id,
            "price_type": norm_price_type,
            "contract": None,
            "items": [],
        }

    contract_row: dict[str, Any] | None = None
    if _schemas._table_exists("mkt", "public_contracts"):
        found = get_db().query_one("mkt", "SELECT * FROM public_contracts WHERE contract_id = ?", (contract_id,))
        if found is not None:
            contract_row = dict(found)

    if region_id is not None and region_id > 0:
        target_region_id = int(region_id)
    elif contract_row and contract_row.get("region_id"):
        target_region_id = int(contract_row["region_id"])
    elif region.strip():
        target_region_id = _schemas._resolve_hub_region_id(region)
    else:
        target_region_id = contract_service.FALLBACK_REGION_ID

    rows = contract_service.load_contract_items(contract_id)
    if (
        not rows
        and contract_row is not None
        and str(contract_row.get("type") or "") in ("item_exchange", "auction")
        and hasattr(getcontracts, "fetch_single_contract_items")
    ):
        try:
            getcontracts.fetch_single_contract_items(int(contract_id))
            rows = contract_service.load_contract_items(contract_id)
        except Exception:
            log.warning("实时补拉单份合同物品失败: contract_id=%s", contract_id, exc_info=True)
    if not rows:
        return {
            "contract_id": contract_id,
            "region_id": target_region_id,
            "price_type": norm_price_type,
            "contract": contract_row,
            "items": [],
        }

    item_type_ids = {int(r["type_id"]) for r in rows if r.get("type_id")}
    blueprint_ids = _cq._blueprint_type_ids(item_type_ids)
    recipes = _cq._recipes_for(blueprint_ids) if blueprint_ids else {}
    abyssal_ids = _cq._abyssal_type_ids(item_type_ids)
    needed_price_ids = set(item_type_ids)
    product_type_ids: set[int] = set()
    for recipe in recipes.values():
        pid = int(recipe["product_type_id"])
        needed_price_ids.add(pid)
        product_type_ids.add(pid)
        needed_price_ids.update(int(mid) for mid, _ in recipe["materials"])

    price_map = contract_service.price_map_for(needed_price_ids, target_region_id, norm_price_type)
    buy_price_map = contract_service.price_map_for(needed_price_ids, target_region_id, "buy")
    sell_price_map = contract_service.price_map_for(needed_price_ids, target_region_id, "sell")
    history_stats = _cq._history_stats_for(item_type_ids, target_region_id)
    tax_profile = _resolve_tax_profile(target_region_id, char_name)

    meta: dict[int, dict[str, Any]] = {}
    meta_ids = sorted(item_type_ids | product_type_ids)
    if meta_ids:
        meta_rows = get_db().query_by_ids(
            "ref",
            "SELECT type_id, zh_name, en_name, volume FROM item WHERE type_id IN ({placeholders})",
            meta_ids,
        )
        meta = {int(m["type_id"]): dict(m) for m in meta_rows}

    bid_info: tuple[float, int] | None = None
    if contract_row is not None and str(contract_row.get("type") or "") == "auction":
        bid_info = _cq._latest_bids_for([int(contract_row["contract_id"])]).get(int(contract_row["contract_id"]))
    current_bid_override = bid_info[0] if bid_info else None

    contract_summary: dict[str, Any] = {}
    if contract_row is not None:
        ctype = str(contract_row.get("type") or "")
        if ctype == "auction":
            contract_summary = ca.auction_metrics(contract_row, rows, price_map)
        else:
            has_bp = any(int(it.get("type_id") or 0) in blueprint_ids for it in rows)
            contract_summary = (
                ca.blueprint_exchange_metrics(
                    contract_row,
                    rows,
                    price_map,
                    recipes,
                    blueprint_ids,
                    sales_tax_rate=float(tax_profile["sales_tax_rate"]),
                    broker_fee_rate=float(tax_profile["broker_fee_rate"]),
                )
                if has_bp
                else ca.exchange_metrics(contract_row, rows, price_map)
            )
            contract_summary["has_blueprint"] = has_bp
        from domain.contract_arbitrage import evaluate_contract_arbitrage

        arb = evaluate_contract_arbitrage(
            contract_row,
            rows,
            buy_price_map,
            sell_price_map,
            recipes=recipes,
            blueprint_type_ids=blueprint_ids,
            history_stats_map=history_stats,
            abyssal_type_ids=abyssal_ids,
            sales_tax_rate=float(tax_profile["sales_tax_rate"]),
            broker_fee_rate=float(tax_profile["broker_fee_rate"]),
            current_bid_override=current_bid_override,
        )
        contract_summary.update(arb)
        if ctype == "auction":
            contract_summary["bid_count"] = bid_info[1] if bid_info else 0
        contract_summary["contract_id"] = int(contract_row["contract_id"])
        contract_summary["region_id"] = target_region_id
        contract_summary["type"] = ctype
        contract_summary["title"] = contract_row.get("title") or ""
    else:
        mv, priced, missing = ca.market_value(rows, price_map)
        status = ca.STATUS_NO_PRICE if priced == 0 else (ca.STATUS_PARTIAL_PRICE if missing else ca.STATUS_OK)
        contract_summary = {
            "contract_id": contract_id,
            "region_id": target_region_id,
            "entry_cost": None,
            "market_value": mv,
            "price_diff": None,
            "status": status,
            "inflated_type_ids": [],
        }

    inflated_set = {int(x) for x in (contract_summary.get("inflated_type_ids") or ())}
    entry_cost = contract_summary.get("entry_cost")
    market_value = contract_summary.get("market_value")
    price_diff = contract_summary.get("price_diff")
    item_status = str(contract_summary.get("status") or "")

    lang = name_resolver.current_item_language()
    for r in rows:
        tid = int(r.get("type_id") or 0)
        info = meta.get(tid, {})
        zh = str(r.get("zh_name") or info.get("zh_name") or "")
        en = str(r.get("en_name") or info.get("en_name") or "")
        qty = int(r.get("quantity") or 0)
        raw_unit_price = price_map.get(tid)
        is_bp = tid in blueprint_ids or tid in recipes
        is_bpc = bool(r.get("is_blueprint_copy")) and is_bp
        is_included = r.get("is_included", True) not in (0, False)
        unit_price = float(raw_unit_price) if raw_unit_price is not None and raw_unit_price > 0 and not is_bpc else None
        subtotal = unit_price * qty if unit_price is not None and is_included else None
        b_price = float(buy_price_map.get(tid) or 0.0) if not is_bpc else 0.0
        s_price = float(sell_price_map.get(tid) or 0.0) if not is_bpc else 0.0
        st = history_stats.get(tid) or {}
        bpc_mfg_p: float | None = None
        bp_breakdown: dict[str, Any] | None = None
        if is_bp and tid in recipes:
            bp_breakdown = ca.blueprint_item_mfg_breakdown(
                r,
                recipes[tid],
                buy_price_map,
                sell_price_map,
                sales_tax_rate=float(tax_profile["sales_tax_rate"]),
                broker_fee_rate=float(tax_profile["broker_fee_rate"]),
            )
        if is_bpc and bp_breakdown is not None:
            bpc_mfg_p = round(float(bp_breakdown["mfg_profit_sell"]) * qty, 2)
        elif is_bpc and tid in recipes:
            bpc_mfg_p = round(
                ca.manufacturing_profit(
                    r,
                    recipes[tid],
                    sell_price_map,
                    market_tax_rate=float(tax_profile["sales_tax_rate"]) + float(tax_profile["broker_fee_rate"]),
                )
                * qty,
                2,
            )

        display = name_resolver.pick_item_name(zh, en, lang) or str(tid)
        r["name"] = display
        r["zh_name"] = display if lang == "en-US" else zh
        r["en_name"] = en
        r["icon_url"] = _schemas._icon_url(tid)
        r["volume"] = float(info.get("volume") or 0.0)
        r["is_blueprint"] = 1 if is_bp else 0
        r["is_blueprint_copy"] = 1 if is_bpc else 0
        r["is_included"] = 1 if is_included else 0
        r["is_buyer_ask"] = 0 if is_included else 1
        r["is_inflated"] = 1 if tid in inflated_set else 0
        r["is_abyssal"] = 1 if tid in abyssal_ids else 0
        r["material_efficiency"] = int(r.get("material_efficiency") or 0)
        r["time_efficiency"] = int(r.get("time_efficiency") or 0)
        r["runs"] = int(r.get("runs") or 1) if is_bpc else None
        r["unit_price"] = unit_price
        r["buy_unit_price"] = b_price if b_price > 0 else None
        r["sell_unit_price"] = s_price if s_price > 0 else None
        r["daily_isk"] = float(st.get("daily_isk") or 0.0) if st else None
        r["bpc_mfg_profit"] = bpc_mfg_p
        if bp_breakdown is not None:
            pid = int(bp_breakdown["product_type_id"])
            pmeta = meta.get(pid, {})
            pname = name_resolver.pick_item_name(pmeta.get("zh_name"), pmeta.get("en_name"), lang) or str(pid)
            mfg_p_sell = float(bp_breakdown["mfg_profit_sell"]) * qty
            mfg_p_buy = float(bp_breakdown["mfg_profit_buy"]) * qty
            r["product_type_id"] = pid
            r["product_name"] = pname
            r["product_total_qty"] = int(bp_breakdown["total_output_qty"]) * qty
            r["product_sell_total"] = round(float(bp_breakdown["product_sell_total"]) * qty, 2)
            r["product_buy_total"] = round(float(bp_breakdown["product_buy_total"]) * qty, 2)
            r["mfg_material_cost"] = round(float(bp_breakdown["material_cost"]) * qty, 2)
            r["mfg_profit_sell"] = round(mfg_p_sell, 2)
            r["mfg_profit_buy"] = round(mfg_p_buy, 2)
            r["bp_mfg_loss"] = bool(bp_breakdown["has_complete_price"] and mfg_p_sell < 0)
        else:
            r["product_type_id"] = None
            r["product_name"] = ""
            r["product_total_qty"] = None
            r["product_sell_total"] = None
            r["product_buy_total"] = None
            r["mfg_material_cost"] = None
            r["mfg_profit_sell"] = None
            r["mfg_profit_buy"] = None
            r["bp_mfg_loss"] = False
        r["total_value"] = round(subtotal, 2) if subtotal is not None else None
        r["subtotal"] = round(subtotal, 2) if subtotal is not None else None
        r["entry_cost"] = entry_cost
        r["market_value"] = market_value
        r["price_diff"] = price_diff
        r["status"] = item_status

    return {
        "contract_id": contract_id,
        "region_id": target_region_id,
        "price_type": norm_price_type,
        "contract": contract_summary,
        "items": rows,
        "tax_profile": tax_profile,
    }
