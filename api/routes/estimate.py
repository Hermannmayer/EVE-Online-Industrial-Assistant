"""估价域 API：批量剪贴板解析估价（含人物技能精炼估值）、保留行内修改重算与批量入库。"""
# ruff: noqa: E402

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from core.container import get_container
from core.logger import log
from services.industry import industry_dialog_queries, plan_service
from services.infra import name_resolver, user_settings
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus
from services.infra.ui_data_service import search_item_by_name
from services.storage import inventory_manager

router = APIRouter()


def _load_source_prices_map(
    raw_source_id: str,
    matched_tids: list[int],
    db: Any,
) -> tuple[str, dict[int, dict[str, object]], dict[int, tuple[float, float]]]:
    """若传入非五大内置星域的 source_id，批量读取聚合价格与兜底元数据。"""
    if not raw_source_id:
        return "", {}, {}
    from repositories.market_repository import MarketRepository
    from services.market.market_source_registry import is_builtin_region_source, resolve_source_id

    resolved_sid = resolve_source_id(raw_source_id)
    is_builtin_src, _ = is_builtin_region_source(resolved_sid)
    if is_builtin_src:
        return resolved_sid, {}, {}
    meta_map = MarketRepository(db).get_batch_source_snapshot(
        list(dict.fromkeys(matched_tids)), resolved_sid, allow_fallback=True
    )
    pc: dict[int, tuple[float, float]] = {
        t: (float(s.get("sp") or 0.0), float(s.get("bp") or 0.0))  # type: ignore[arg-type]
        for t, s in meta_map.items()
    }
    return resolved_sid, meta_map, pc


@router.post("/parse")
def parse_and_estimate(payload: dict[str, Any]) -> dict[str, Any]:
    """解析剪贴板物品清单并按 QML 口径返回全部行（含未匹配行）、精炼估值、蓝图利润与汇总。"""
    text = str(payload.get("text") or "")
    hub, region_id = _resolve_hub_and_region(payload)
    discount = _resolve_discount(payload)
    char_name, characters, skills = _resolve_char_skills(payload.get("char_name"))
    refine_params = _resolve_refine_params(payload)

    parsed, source_format = _parse_clipboard(text)
    if not parsed:
        return _empty_response(
            hub=hub,
            region_id=region_id,
            discount=discount,
            char_name=char_name,
            characters=characters,
            refine_params=refine_params,
            source_format=source_format,
        )

    db = get_container().db
    merged_buckets: dict[tuple[Any, ...], dict[str, Any]] = {}
    matched_tids: list[int] = []
    for entry in parsed:
        raw_name = str(entry["name"])
        entry_qty = max(1, int(entry["qty"]))
        raw_unsplit = str(entry.get("raw_unsplit") or "")
        item = None
        if raw_unsplit:
            full_hit = search_item_by_name(raw_unsplit, db=db)
            if full_hit is not None and full_hit.get("type_id"):
                item = full_hit
                raw_name = raw_unsplit
                entry_qty = 1
        if item is None:
            item = search_item_by_name(raw_name, db=db)
        tid = int(item["type_id"]) if (item is not None and item.get("type_id")) else None
        if tid is not None:
            matched_tids.append(tid)
        is_bpc = bool(entry.get("is_bpc"))
        is_bp = bool(entry.get("is_blueprint")) or is_bpc
        me = int(entry.get("me") or 0)
        te = int(entry.get("te") or 0)
        runs = int(entry.get("runs") or 0)
        entry_unit_vol = (float(entry.get("clip_vol") or 0.0) / entry_qty) if entry.get("clip_vol") else 0.0
        dedupe_key: tuple[Any, ...] = (
            ("id", tid, is_bp, is_bpc, me, te, runs)
            if tid is not None
            else ("raw", raw_name.strip().lower(), is_bp, is_bpc, me, te, runs)
        )
        bucket = merged_buckets.get(dedupe_key)
        if bucket is None:
            merged_buckets[dedupe_key] = {
                "item": item,
                "raw_name": raw_name,
                "qty": entry_qty,
                "unit_clip_vol": entry_unit_vol,
                "is_blueprint": is_bp,
                "is_bpc": is_bpc,
                "me": me,
                "te": te,
                "runs": runs,
                "merged_count": 1,
                "source_format": str(entry.get("source_format") or source_format),
            }
        else:
            bucket["qty"] += entry_qty
            bucket["merged_count"] += 1
            if not bucket["unit_clip_vol"] and entry_unit_vol:
                bucket["unit_clip_vol"] = entry_unit_vol

    merged_list = list(merged_buckets.values())
    merged_groups = sum(1 for b in merged_list if b["merged_count"] > 1)

    portion_map = _fetch_portion_sizes(matched_tids)
    ship_pvol_map = _fetch_ship_packaged_volumes(matched_tids)
    resolved_sid, source_meta_map, price_cache = _load_source_prices_map(
        str(payload.get("source_id") or "").strip(), matched_tids, db
    )
    if not price_cache:
        for tid in dict.fromkeys(matched_tids):
            price_cache[tid] = _lookup_prices(tid, hub, region_id)

    rows: list[dict[str, Any]] = []
    unmatched: list[str] = []
    refine_failed = 0

    for idx, bucket in enumerate(merged_list):
        item = bucket["item"]
        raw_name = bucket["raw_name"]
        qty = int(bucket["qty"])
        unit_clip_vol = float(bucket["unit_clip_vol"])
        is_bp = bool(bucket["is_blueprint"])
        is_bpc = bool(bucket["is_bpc"])
        me = int(bucket["me"])
        te = int(bucket["te"])
        runs = int(bucket["runs"])
        merged_count = int(bucket["merged_count"])
        row_fmt = str(bucket["source_format"])

        if item is None or not item.get("type_id"):
            unmatched.append(raw_name)
            row, _ = _compute_row_metrics(
                row_index=idx,
                type_id=None,
                name=raw_name,
                raw_name=raw_name,
                en_name="",
                qty=qty,
                unit_volume=unit_clip_vol,
                portion_size=1,
                sell_price=0.0,
                buy_price=0.0,
                discount=discount,
                custom_price=None,
                me=me,
                te=te,
                selected=False,
                hub=hub,
                skills=skills,
                refine_params=refine_params,
                char_name=char_name,
                is_blueprint=is_bp,
                is_bpc=is_bpc,
                runs=runs,
                merged_count=merged_count,
                source_format=row_fmt,
            )
            rows.append(row)
            continue

        tid = int(item["type_id"])
        sell_p, buy_p = price_cache.get(tid, (0.0, 0.0))
        display_name = name_resolver.pick_item_name(item.get("zh_name"), item.get("en_name")) or raw_name
        en_name = str(item.get("en_name") or "")
        unit_vol = ship_pvol_map.get(tid, float(item.get("volume") or 0.0))
        portion_size = portion_map.get(tid, 1)
        if not is_bp and ("蓝图" in display_name or "blueprint" in en_name.lower()):
            is_bp = True

        row, failed = _compute_row_metrics(
            row_index=idx,
            type_id=tid,
            name=display_name,
            raw_name=raw_name,
            en_name=en_name,
            qty=qty,
            unit_volume=unit_vol,
            portion_size=portion_size,
            sell_price=sell_p,
            buy_price=buy_p,
            discount=discount,
            custom_price=None,
            me=me,
            te=te,
            selected=True,
            hub=hub,
            skills=skills,
            refine_params=refine_params,
            char_name=char_name,
            is_blueprint=is_bp,
            is_bpc=is_bpc,
            runs=runs,
            merged_count=merged_count,
            source_format=row_fmt,
        )
        if failed:
            refine_failed += 1
        snap_meta = source_meta_map.get(tid)
        if snap_meta is not None:
            row["is_fallback"] = bool(snap_meta.get("is_fallback"))
            row["fallback_source"] = snap_meta.get("fallback_source")
        else:
            row["is_fallback"] = False
            row["fallback_source"] = None
        rows.append(row)

    return {
        "hub": hub,
        "region": hub,
        "region_id": region_id,
        "source_id": resolved_sid or f"region:{region_id}",
        "discount": discount,
        "char_name": char_name,
        "characters": characters,
        "refine_mode": refine_params["refine_mode"],
        "is_player_facility": refine_params["is_player_facility"],
        "refine_failed": refine_failed,
        "source_format": source_format,
        "merged_groups": merged_groups,
        "items": rows,
        "unmatched": unmatched,
        "totals": _build_totals(rows),
        "selected_totals": _build_totals(rows, only_selected=True),
    }


@router.post("/recalc")
def recalc_estimate(payload: dict[str, Any]) -> dict[str, Any]:
    """保留当前表格行内修改（qty/me/te/custom_price/selected 等，按 row_index 定位）并重算全部估值与合计。"""
    raw_rows = payload.get("items")
    if raw_rows is None:
        raw_rows = payload.get("rows")
    if not isinstance(raw_rows, list):
        raise HTTPException(status_code=400, detail="items 必须为数组")

    hub, region_id = _resolve_hub_and_region(payload)
    discount = _resolve_discount(payload)
    char_name, characters, skills = _resolve_char_skills(payload.get("char_name"))
    refine_params = _resolve_refine_params(payload)
    refresh_prices = bool(payload.get("refresh_prices", True))

    if not raw_rows:
        return _empty_response(
            hub=hub,
            region_id=region_id,
            discount=discount,
            char_name=char_name,
            characters=characters,
            refine_params=refine_params,
        )

    matched_tids: list[int] = []
    for entry in raw_rows:
        if isinstance(entry, dict):
            entry_tid = _parse_int(entry.get("type_id"), 0)
            if entry_tid > 0 and entry.get("matched", True) is not False:
                matched_tids.append(entry_tid)

    portion_map = _fetch_portion_sizes(matched_tids)
    resolved_sid, source_meta_map, price_cache = (
        _load_source_prices_map(str(payload.get("source_id") or "").strip(), matched_tids, get_container().db)
        if refresh_prices
        else ("", {}, {})
    )
    if refresh_prices and not price_cache:
        for m_tid in dict.fromkeys(matched_tids):
            price_cache[m_tid] = _lookup_prices(m_tid, hub, region_id)

    rows: list[dict[str, Any]] = []
    unmatched: list[str] = []
    used_indices: set[int] = set()
    next_auto_idx = 0
    refine_failed = 0

    for entry in raw_rows:
        if not isinstance(entry, dict):
            continue
        raw_idx = entry.get("row_index")
        if raw_idx is not None and raw_idx != "":
            cand_idx = _parse_int(raw_idx, -1)
            if cand_idx >= 0 and cand_idx not in used_indices:
                row_index = cand_idx
            else:
                while next_auto_idx in used_indices:
                    next_auto_idx += 1
                row_index = next_auto_idx
        else:
            while next_auto_idx in used_indices:
                next_auto_idx += 1
            row_index = next_auto_idx
        used_indices.add(row_index)

        raw_name = str(entry.get("raw_name") or entry.get("name") or "")
        name = str(entry.get("name") or raw_name)
        en_name = str(entry.get("en_name") or "")
        qty = max(1, _parse_int(entry.get("qty", entry.get("quantity", 1)), 1))
        me = _parse_int(entry.get("me", entry.get("bp_me", 0)), 0)
        te = _parse_int(entry.get("te", entry.get("bp_te", 0)), 0)
        custom_price = _parse_opt_nonneg_float(entry.get("custom_price"))

        raw_tid = _parse_int(entry.get("type_id"), 0)
        is_matched = raw_tid > 0 and entry.get("matched", True) is not False
        opt_tid: int | None = raw_tid if is_matched else None

        if "unit_volume" in entry and entry["unit_volume"] is not None:
            unit_vol = max(0.0, _parse_float(entry["unit_volume"], 0.0))
        elif "_volume" in entry and entry["_volume"] is not None:
            unit_vol = max(0.0, _parse_float(entry["_volume"], 0.0))
        else:
            old_qty = max(1, _parse_int(entry.get("qty", 1), 1))
            unit_vol = max(0.0, _parse_float(entry.get("volume"), 0.0) / old_qty)

        if not is_matched or opt_tid is None:
            unmatched.append(raw_name)
            row, _ = _compute_row_metrics(
                row_index=row_index,
                type_id=None,
                name=name,
                raw_name=raw_name,
                en_name=en_name,
                qty=qty,
                unit_volume=unit_vol,
                portion_size=1,
                sell_price=0.0,
                buy_price=0.0,
                discount=discount,
                custom_price=custom_price,
                me=me,
                te=te,
                selected=False,
                hub=hub,
                skills=skills,
                refine_params=refine_params,
                char_name=char_name,
                is_blueprint=bool(entry.get("is_blueprint")),
                is_bpc=bool(entry.get("is_bpc")),
                runs=max(0, _parse_int(entry.get("runs"), 0)),
                merged_count=max(1, _parse_int(entry.get("merged_count"), 1)),
                source_format=str(entry.get("source_format") or "hangar"),
            )
            rows.append(row)
            continue

        if refresh_prices:
            sell_p, buy_p = price_cache.get(opt_tid, (0.0, 0.0))
        else:
            sell_p = max(0.0, _parse_float(entry.get("sell_price"), 0.0))
            buy_p = max(0.0, _parse_float(entry.get("buy_price"), 0.0))
            if sell_p == 0.0 and buy_p == 0.0:
                sell_p, buy_p = _lookup_prices(opt_tid, hub, region_id)

        portion_size = portion_map.get(opt_tid, max(1, _parse_int(entry.get("portion_size"), 1)))
        selected = bool(entry.get("selected", True))

        row, failed = _compute_row_metrics(
            row_index=row_index,
            type_id=opt_tid,
            name=name,
            raw_name=raw_name,
            en_name=en_name,
            qty=qty,
            unit_volume=unit_vol,
            portion_size=portion_size,
            sell_price=sell_p,
            buy_price=buy_p,
            discount=discount,
            custom_price=custom_price,
            me=me,
            te=te,
            selected=selected,
            hub=hub,
            skills=skills,
            refine_params=refine_params,
            char_name=char_name,
            is_blueprint=bool(entry.get("is_blueprint")),
            is_bpc=bool(entry.get("is_bpc")),
            runs=max(0, _parse_int(entry.get("runs"), 0)),
            merged_count=max(1, _parse_int(entry.get("merged_count"), 1)),
            source_format=str(entry.get("source_format") or "hangar"),
        )
        if failed:
            refine_failed += 1
        snap_meta = source_meta_map.get(opt_tid)
        if snap_meta is not None:
            row["is_fallback"] = bool(snap_meta.get("is_fallback"))
            row["fallback_source"] = snap_meta.get("fallback_source")
        else:
            row["is_fallback"] = bool(entry.get("is_fallback")) if not refresh_prices else False
            row["fallback_source"] = entry.get("fallback_source") if not refresh_prices else None
        rows.append(row)

    return {
        "hub": hub,
        "region": hub,
        "region_id": region_id,
        "source_id": resolved_sid or f"region:{region_id}",
        "discount": discount,
        "char_name": char_name,
        "characters": characters,
        "refine_mode": refine_params["refine_mode"],
        "is_player_facility": refine_params["is_player_facility"],
        "refine_failed": refine_failed,
        "items": rows,
        "unmatched": unmatched,
        "totals": _build_totals(rows),
        "selected_totals": _build_totals(rows, only_selected=True),
    }


@router.post("/add-to-hangar")
def add_estimate_to_hangar(payload: dict[str, Any]) -> dict[str, Any]:
    """将勾选且已匹配的估价行写入指定机库 `inventory_items`（对齐 QML 默认按买价入库）。"""
    inventory_manager.init_db()
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc

    price_basis = str(payload.get("price_basis") or "buy").strip().lower()
    if price_basis not in ("buy", "sell", "avg"):
        price_basis = "buy"
    discount = _resolve_discount(payload)

    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(status_code=400, detail="items 不能为空")

    added = 0
    skipped = 0
    for entry in raw_items:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        if entry.get("selected") is False or entry.get("matched") is False:
            skipped += 1
            continue
        tid = _parse_int(entry.get("type_id"), 0)
        qty = _parse_int(entry.get("qty", entry.get("quantity", 0)), 0)
        if tid <= 0 or qty <= 0:
            skipped += 1
            continue
        cost = _resolve_entry_cost(entry, price_basis, discount)
        item_id = inventory_manager.add_item(hangar_id, tid, qty, cost)
        if item_id > 0:
            added += 1
        else:
            skipped += 1

    if added > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"source": "estimate", "hangar_id": hangar_id, "added": added},
        )
    return {
        "ok": True,
        "hangar_id": hangar_id,
        "price_basis": price_basis,
        "added": added,
        "skipped": skipped,
    }


@router.post("/to-plan")
def estimate_to_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """将选中的估价蓝图/成品行一键创建为工业排产计划，复用 `plan_service.insert_plan`。"""
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list) or not raw_items:
        raise HTTPException(status_code=400, detail="items 不能为空")

    hub, _region_id = _resolve_hub_and_region(payload)
    char_name = str(payload.get("char_name") or "").strip()
    facility = str(payload.get("facility") or "玩家设施").strip() or "玩家设施"
    mat_hangar_id = payload.get("mat_hangar_id")
    deposit_hangar_id = payload.get("deposit_hangar_id")
    solar_system_id = payload.get("solar_system_id")
    ps = user_settings.get_price_settings()
    db = get_container().db

    created: list[dict[str, Any]] = []
    skipped = 0
    errors: list[str] = []

    for entry in raw_items:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        if entry.get("selected") is False or entry.get("matched") is False:
            skipped += 1
            continue
        tid = _parse_int(entry.get("type_id"), 0)
        if tid <= 0:
            skipped += 1
            continue

        is_bp = bool(entry.get("is_blueprint")) or bool(entry.get("is_bpc"))
        resolved_pid = tid
        if is_bp:
            try:
                bp_prod = db.query_one(
                    "bp",
                    "SELECT product_type_id FROM blueprint_products WHERE blueprint_type_id = ? AND activity = 'manufacturing' LIMIT 1",
                    (tid,),
                )
                if bp_prod and bp_prod[0]:
                    resolved_pid = int(bp_prod[0])
                else:
                    skipped += 1
                    errors.append(f"蓝图 {entry.get('name') or tid} 未找到制造产物")
                    continue
            except Exception as exc:
                skipped += 1
                errors.append(f"解析蓝图产物失败 {tid}: {exc}")
                continue

        runs = max(1, _parse_int(entry.get("runs") or entry.get("qty", 1), 1))
        me = max(0, min(10, _parse_int(entry.get("me", entry.get("bp_me", 0)), 0)))
        te = max(0, min(20, _parse_int(entry.get("te", entry.get("bp_te", 0)), 0)))
        product_name = industry_dialog_queries.get_item_name(db, resolved_pid) or str(entry.get("name") or resolved_pid)

        metrics: dict[str, Any] = {}
        try:
            metrics = plan_service.calculate_plan_metrics(
                {
                    "product_type_id": resolved_pid,
                    "runs": runs,
                    "parallels": 1,
                    "me": me,
                    "te": te,
                    "mat_hub": hub or ps.get("mat_hub") or "Jita",
                    "sell_hub": hub or ps.get("prod_hub") or "Jita",
                    "facility": facility,
                    "char_name": char_name,
                    "solar_system_id": solar_system_id,
                },
                char_name=char_name,
                mat_price_type=str(ps.get("mat_price_type") or "tiered"),
                prod_price_type=str(ps.get("prod_price_type") or "sell"),
                mat_mult=float(ps.get("mat_mult") or 1.0),
                prod_mult=float(ps.get("prod_mult") or 1.0),
            )
        except Exception:
            log.debug("估价转排产预计算失败 product_type_id=%s", resolved_pid, exc_info=True)

        try:
            plan_id = plan_service.insert_plan(
                resolved_pid,
                product_name,
                {"runs": runs, "parallels": 1, "me": me, "te": te, "char": char_name},
                mat_hub=hub,
                sell_hub=hub,
                facility=facility,
                solar_system_id=solar_system_id,
                mat_hangar_id=_parse_int(mat_hangar_id, -1)
                if mat_hangar_id not in (None, "") and _parse_int(mat_hangar_id, -1) >= 0
                else None,
                deposit_hangar_id=_parse_int(deposit_hangar_id, -1)
                if deposit_hangar_id not in (None, "") and _parse_int(deposit_hangar_id, -1) >= 0
                else None,
                metrics=metrics,
            )
            if plan_id > 0:
                created.append(
                    {
                        "plan_id": plan_id,
                        "product_type_id": resolved_pid,
                        "product_name": product_name,
                        "runs": runs,
                    }
                )
            else:
                skipped += 1
                errors.append(f"创建计划失败：{product_name}")
        except Exception as exc:
            skipped += 1
            errors.append(f"创建计划异常 {product_name}: {exc}")

    if created:
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "batch_create", "source": "estimate", "count": len(created)},
        )

    return {
        "ok": True,
        "created": len(created),
        "plans": created,
        "skipped": skipped,
        "errors": errors,
    }


# 显式 re-export 原有公开与半公开符号，保持 Facade 与 monkeypatch 兼容
from .estimate_calc import (  # noqa: E402
    _PLAYER_FACILITY_TOKENS as _PLAYER_FACILITY_TOKENS,
)
from .estimate_calc import (
    _PORTION_COL_CACHE as _PORTION_COL_CACHE,
)
from .estimate_calc import (
    _REFINE_MODES as _REFINE_MODES,
)
from .estimate_calc import (
    _SHIP_PACKAGED_VOLUMES as _SHIP_PACKAGED_VOLUMES,
)
from .estimate_calc import (
    _STRUCTURE_TYPES as _STRUCTURE_TYPES,
)
from .estimate_calc import (
    _build_totals as _build_totals,
)
from .estimate_calc import (
    _compute_row_metrics as _compute_row_metrics,
)
from .estimate_calc import (
    _empty_response as _empty_response,
)
from .estimate_calc import (
    _fetch_portion_sizes as _fetch_portion_sizes,
)
from .estimate_calc import (
    _fetch_ship_packaged_volumes as _fetch_ship_packaged_volumes,
)
from .estimate_calc import (
    _has_portion_size_column as _has_portion_size_column,
)
from .estimate_calc import (
    _lookup_prices as _lookup_prices,
)
from .estimate_calc import (
    _lookup_region_price_strict as _lookup_region_price_strict,
)
from .estimate_calc import (
    _resolve_char_skills as _resolve_char_skills,
)
from .estimate_calc import (
    _resolve_discount as _resolve_discount,
)
from .estimate_calc import (
    _resolve_entry_cost as _resolve_entry_cost,
)
from .estimate_calc import (
    _resolve_hub_and_region as _resolve_hub_and_region,
)
from .estimate_calc import (
    _resolve_refine_params as _resolve_refine_params,
)
from .estimate_metrics import (
    _calc_blueprint_mfg_metrics as _calc_blueprint_mfg_metrics,
)
from .estimate_metrics import (
    _calc_row_refine as _calc_row_refine,
)
from .estimate_parser import (
    _BP_NAME_RE as _BP_NAME_RE,
)
from .estimate_parser import (  # noqa: E402
    _BPC_RE as _BPC_RE,
)
from .estimate_parser import (
    _BPO_RE as _BPO_RE,
)
from .estimate_parser import (
    _EFT_HEADER_RE as _EFT_HEADER_RE,
)
from .estimate_parser import (
    _EFT_LOW_EMPTY_RE as _EFT_LOW_EMPTY_RE,
)
from .estimate_parser import (
    _HANGAR_HEADER_TOKENS as _HANGAR_HEADER_TOKENS,
)
from .estimate_parser import (
    _ME_RE as _ME_RE,
)
from .estimate_parser import (
    _MULTI_SPACE_RE as _MULTI_SPACE_RE,
)
from .estimate_parser import (
    _NAME_QTY_TAIL_RE as _NAME_QTY_TAIL_RE,
)
from .estimate_parser import (
    _QTY_FIRST_RE as _QTY_FIRST_RE,
)
from .estimate_parser import (
    _QTY_LAST_CROSS_RE as _QTY_LAST_CROSS_RE,
)
from .estimate_parser import (
    _RUNS_RE as _RUNS_RE,
)
from .estimate_parser import (
    _TE_RE as _TE_RE,
)
from .estimate_parser import (
    _VOLUME_KEYWORDS as _VOLUME_KEYWORDS,
)
from .estimate_parser import (
    _WALLET_DATE_RE as _WALLET_DATE_RE,
)
from .estimate_parser import (
    _clean_number_token as _clean_number_token,
)
from .estimate_parser import (
    _extract_bp_attrs as _extract_bp_attrs,
)
from .estimate_parser import (
    _is_header_row as _is_header_row,
)
from .estimate_parser import (
    _parse_clipboard as _parse_clipboard,
)
from .estimate_parser import (
    _parse_float as _parse_float,
)
from .estimate_parser import (
    _parse_int as _parse_int,
)
from .estimate_parser import (
    _parse_opt_nonneg_float as _parse_opt_nonneg_float,
)
from .estimate_parser import (
    _parse_single_name_qty as _parse_single_name_qty,
)
from .estimate_parser import (
    _strip_bp_suffix as _strip_bp_suffix,
)
