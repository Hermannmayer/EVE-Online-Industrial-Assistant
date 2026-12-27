"""机库物品剪贴板导入与钱包买入记录导入路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from core.container import get_container
from services.infra import name_resolver
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, get_event_bus
from services.storage import inventory_clipboard_service, inventory_manager
from services.storage.inventory_import import (
    compute_import_diff,
    compute_missing_in_hangar,
    compute_row_delta,
    merge_same_type_rows,
)

from .._i18n_text import text
from .schemas import (
    _ensure_tables,
    _hub_region,
    _item_display_name,
    _load_hangars_enriched,
    _normalize_import_mode,
    _snapshot_hangar,
)

router = APIRouter()


@router.post("/import/preview")
@router.post("/items/import-preview")
def preview_inventory_import(payload: dict[str, Any]) -> dict[str, Any]:
    """正式剪贴板多列解析（过滤蓝图行、合并同名多堆、full 反向差集与跨库移动候选）。"""
    _ensure_tables()
    hangar_id = int(payload.get("hangar_id") or 0)
    text = str(payload.get("text") or "")
    raw_mode = str(payload.get("mode") or "full")
    mode = _normalize_import_mode(raw_mode, default="full")
    hub = str(payload.get("hub") or payload.get("region") or "Jita")
    region_id = _hub_region(hub)

    parsed, filtered_blueprints = inventory_clipboard_service.parse_clipboard(text)
    merged = merge_same_type_rows(parsed)
    merged_count = sum(1 for row in merged if row.get("merged"))

    existing_items = inventory_manager.get_items(hangar_id, include_derived=False) if hangar_id else []
    existing_qty = {int(it["type_id"]): int(it["quantity"]) for it in existing_items}
    existing_cost = {int(it["type_id"]): float(it.get("cost_price") or 0.0) for it in existing_items}
    lang = name_resolver.current_item_language()
    hangar_names = {int(it["type_id"]): _item_display_name(it, lang) for it in existing_items}

    type_ids = sorted({int(it["type_id"]) for it in merged if it.get("type_id")})
    all_price_ids = sorted(set(type_ids) | set(existing_qty.keys()))
    sell_prices = dict(get_container().market_repo.get_sell_prices(all_price_ids, region_id)) if all_price_ids else {}

    other_hangar_stock: dict[int, list[dict[str, Any]]] = {}
    if type_ids and hangar_id:
        hangars, h_names, _h_labels = _load_hangars_enriched()
        for h in hangars:
            other_hid = int(h["id"])
            if other_hid == hangar_id:
                continue
            stock = inventory_manager.get_hangar_stock(other_hid)
            for tid in type_ids:
                qty_in_other = int(stock.get(tid) or 0)
                if qty_in_other > 0:
                    other_hangar_stock.setdefault(tid, []).append(
                        {"hangar_id": other_hid, "hangar_name": h_names.get(other_hid, ""), "quantity": qty_in_other}
                    )

    preview_items: list[dict[str, Any]] = []
    unmatched: list[str] = []
    clipboard_ids: set[int] = set()
    for it in merged:
        tid_raw = it.get("type_id")
        if not tid_raw:
            unmatched.append(str(it.get("raw_name") or ""))
            preview_items.append(
                {
                    "type_id": None,
                    "name": str(it.get("raw_name") or ""),
                    "en_name": "",
                    "import_qty": int(it.get("qty") or 0),
                    "old_qty": 0,
                    "new_qty": 0,
                    "delta": 0,
                    "cost_price": 0.0,
                    "sell_price": 0.0,
                    "action": "unmatched",
                    "missing": False,
                    "merged": it.get("merged") or [],
                    "source_hangar_id": None,
                    "transfer_options": [],
                    "selected": False,
                    "checked": False,
                }
            )
            continue
        tid = int(tid_raw)
        clipboard_ids.add(tid)
        qty = int(it.get("qty") or 0)
        old_qty = existing_qty.get(tid, 0)
        old_cost = existing_cost.get(tid, 0.0)
        sell_p = float(sell_prices.get(tid) or 0.0)
        suggested_cost = old_cost if old_cost > 0 else sell_p
        delta, new_qty = compute_row_delta(mode, qty, old_qty)
        if old_qty == 0:
            action = "new"
        elif delta != 0:
            action = "update"
        else:
            action = "same"
        preview_items.append(
            {
                "type_id": tid,
                "name": name_resolver.pick_item_name(it.get("zh_name"), it.get("en_name"))
                or str(it.get("raw_name") or tid),
                "en_name": str(it.get("en_name") or ""),
                "import_qty": qty,
                "old_qty": old_qty,
                "new_qty": new_qty,
                "delta": delta,
                "cost_price": round(suggested_cost, 2),
                "sell_price": round(sell_p, 2),
                "action": action,
                "missing": False,
                "merged": it.get("merged") or [],
                "source_hangar_id": None,
                "transfer_options": other_hangar_stock.get(tid, []),
                "selected": True,
                "checked": True,
            }
        )

    missing_count = 0
    if mode == "full" and hangar_id:
        missing_map = compute_missing_in_hangar(existing_qty, clipboard_ids)
        for tid, qty in missing_map.items():
            missing_count += 1
            sell_p = float(sell_prices.get(tid) or 0.0)
            preview_items.append(
                {
                    "type_id": tid,
                    "name": hangar_names.get(tid, f"ID:{tid}"),
                    "en_name": "",
                    "import_qty": 0,
                    "old_qty": qty,
                    "new_qty": 0,
                    "delta": -qty,
                    "cost_price": round(existing_cost.get(tid, 0.0) or sell_p, 2),
                    "sell_price": round(sell_p, 2),
                    "action": "delete",
                    "missing": True,
                    "merged": [],
                    "source_hangar_id": None,
                    "transfer_options": [],
                    "selected": True,
                    "checked": True,
                }
            )

    return {
        "hangar_id": hangar_id,
        "mode": mode,
        "hub": hub,
        "items": preview_items,
        "unmatched": unmatched,
        "filtered_blueprints": filtered_blueprints,
        "merged_count": merged_count,
        "missing_count": missing_count,
    }


@router.post("/import/apply")
@router.post("/items/import-apply")
def apply_inventory_import(payload: dict[str, Any]) -> dict[str, Any]:
    """单事务应用物品剪贴板导入（含 full 反向清零、跨库移动与变动前后对比）。"""
    _ensure_tables()
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=text("请指定有效的 hangar_id", "Please specify a valid hangar_id")
        ) from exc
    mode = _normalize_import_mode(payload.get("mode"), default="full")
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list):
        raise HTTPException(status_code=400, detail=text("items 必须为数组", "items must be an array"))

    before, names_before = _snapshot_hangar(hangar_id)
    data: list[tuple[int, int, float, int | None]] = []
    targets: dict[int, int] = {}
    clear_missing: dict[int, int] = {}
    moved_items: list[dict[str, Any]] = []

    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        is_selected = entry.get("selected") if "selected" in entry else entry.get("checked", True)
        if not is_selected:
            continue
        tid_raw = entry.get("type_id")
        if not tid_raw:
            continue
        tid = int(tid_raw)
        cost = max(0.0, float(entry.get("cost_price", 0.0) or 0.0))
        src_raw = entry.get("source_hangar_id")
        src_hangar = int(src_raw) if src_raw is not None and int(src_raw) != hangar_id else None

        if entry.get("missing") and mode == "full" and src_hangar is None:
            clear_missing[tid] = int(entry.get("old_qty", 0) or 0)
            continue

        qty = int(entry.get("import_qty", entry.get("quantity", 0)) or 0)
        final_raw = entry.get("final_qty", entry.get("new_qty"))
        old_qty = before.get(tid, (0, 0.0))[0]
        if src_hangar is not None:
            data.append((tid, qty, cost, src_hangar))
            moved_items.append({"type_id": tid, "source_hangar_id": src_hangar, "target_hangar_id": hangar_id})
            continue
        if mode == "full":
            final_qty = max(0, int(final_raw) if final_raw is not None else qty)
            delta = final_qty - old_qty
            targets[tid] = final_qty
            data.append((tid, delta, cost, None))
        else:
            if qty > 0:
                data.append((tid, qty, cost, None))

    added, moved = inventory_manager.apply_inventory_import(
        hangar_id,
        data,
        mode,
        targets if mode == "full" else None,
        clear_missing=(clear_missing or None) if mode == "full" else None,
    )
    after, names_after = _snapshot_hangar(hangar_id)
    all_tids = list(dict.fromkeys([*before, *after]))
    names = {**names_before, **names_after}
    changes = compute_import_diff(before, after, names, all_tids)
    applied = added + moved
    if applied > 0 or changes:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "import_items", "hangar_id": hangar_id, "added": added, "moved": moved},
        )
    return {
        "ok": True,
        "hangar_id": hangar_id,
        "mode": mode,
        "added": added,
        "moved": moved,
        "applied": applied,
        "changes": changes,
        "moved_items": moved_items,
    }


@router.post("/import/wallet-preview")
def preview_wallet_import(payload: dict[str, Any]) -> dict[str, Any]:
    """解析 EVE 钱包交易记录负 ISK 买入行并返回入库预览。"""
    _ensure_tables()
    try:
        hangar_id = int(payload.get("hangar_id") or 0)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc
    text = str(payload.get("text") or "")
    rows, stats = inventory_clipboard_service.parse_purchase_clipboard(text)

    items: list[dict[str, Any]] = []
    unmatched: list[str] = []
    unmatched_count = 0
    total_cost = 0.0
    for r in rows:
        tid = r.get("type_id")
        qty = int(r.get("qty") or 0)
        unit_price = float(r.get("unit_price") or 0.0)
        line_total = round(qty * unit_price, 2)
        matched = tid is not None
        if not matched:
            unmatched_count += 1
            unmatched.append(str(r.get("raw_name") or r.get("zh_name") or ""))
        else:
            total_cost += line_total
        items.append(
            {
                "time": str(r.get("time") or ""),
                "type_id": int(tid) if tid is not None else None,
                "name": str(r.get("zh_name") or r.get("raw_name") or ""),
                "raw_name": str(r.get("raw_name") or ""),
                "qty": qty,
                "unit_price": round(unit_price, 2),
                "total_price": line_total,
                "seller": str(r.get("seller") or ""),
                "status": str(r.get("status") or ("matched" if matched else "unmatched")),
                "selected": matched,
                "checked": matched,
            }
        )
    return {
        "hangar_id": hangar_id,
        "items": items,
        "unmatched": unmatched,
        "unmatched_count": unmatched_count,
        "sales_skipped": int(stats.get("sales") or 0),
        "unparsed_lines": int(stats.get("unparsed") or 0),
        "total_cost": round(total_cost, 2),
        "stats": stats,
    }


@router.post("/import/wallet-apply")
def apply_wallet_import(payload: dict[str, Any]) -> dict[str, Any]:
    """将钱包交易记录买入行按真实成交单价加权入库，返回变动明细。"""
    _ensure_tables()
    try:
        hangar_id = int(payload["hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=text("请指定有效的 hangar_id", "Please specify a valid hangar_id")
        ) from exc

    stats: dict[str, Any] = {}
    unmatched_count = 0
    if isinstance(payload.get("items"), list):
        raw_items = payload["items"]
    elif payload.get("text"):
        parsed, stats = inventory_clipboard_service.parse_purchase_clipboard(str(payload["text"]))
        raw_items = [
            {
                "type_id": r.get("type_id"),
                "qty": r.get("qty"),
                "unit_price": r.get("unit_price"),
                "selected": r.get("type_id") is not None,
            }
            for r in parsed
        ]
        unmatched_count = sum(1 for r in parsed if r.get("type_id") is None)
    else:
        raise HTTPException(status_code=400, detail=text("请提供 items 或 text", "Please provide items or text"))

    before, names_before = _snapshot_hangar(hangar_id)
    data: list[tuple[int, int, float, int | None]] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        is_selected = entry.get("selected") if "selected" in entry else entry.get("checked", True)
        if not is_selected:
            continue
        tid_raw = entry.get("type_id")
        if not tid_raw:
            unmatched_count += 1
            continue
        qty = int(entry.get("qty", entry.get("quantity", 0)) or 0)
        unit_price = max(0.0, float(entry.get("unit_price", entry.get("cost_price", 0.0)) or 0.0))
        if qty <= 0:
            continue
        data.append((int(tid_raw), qty, unit_price, None))

    added, _moved = inventory_manager.apply_inventory_import(hangar_id, data, "incremental") if data else (0, 0)
    after, names_after = _snapshot_hangar(hangar_id)
    changes = compute_import_diff(
        before, after, {**names_before, **names_after}, list(dict.fromkeys([*before, *after]))
    )
    if added > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "import_wallet", "hangar_id": hangar_id, "added": added},
        )
    return {
        "ok": True,
        "hangar_id": hangar_id,
        "added": added,
        "unmatched_count": unmatched_count,
        "sales_skipped": int(stats.get("sales") or 0),
        "unparsed_lines": int(stats.get("unparsed") or 0),
        "changes": changes,
    }
