"""机库库存与蓝图库全量读写、经济指标、批量操作与导入路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from domain.blueprint_sync import group_key
from services.esi import char_config_resolver
from services.industry import plan_execution, plan_service, research_plans
from services.infra import name_resolver, ui_data_service, user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus
from services.storage import blueprint_inventory_service, inventory_clipboard_service, inventory_manager
from services.storage.inventory_import import (
    compute_import_diff,
    compute_missing_in_hangar,
    compute_row_delta,
    merge_same_type_rows,
)

router = APIRouter()

_PRICE_UNRELIABLE_TIP = (
    "该物品的市场深度立不住价：卖侧挂单量极小（或根本没有买盘），"
    "「最低卖单价」不代表能卖到的价；本行按卖单价的估值已不计入总额。"
)
_DEFAULT_HANGAR_NAME = "默认机库"


def _ensure_tables() -> None:
    inventory_manager.init_db()


def _hub_region(hub: object) -> int:
    return TRADE_HUB_IDS.get(str(hub or ""), TRADE_HUB_IDS["Jita"])


def _positive_mult(raw: object, default: float = 1.0) -> float:
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _normalize_import_mode(raw: object, default: str = "full") -> str:
    mode = str(raw or default).strip().lower()
    if mode in ("full", "overwrite", "sync"):
        return "full"
    return "incremental"


def _extract_ids(payload: dict[str, Any], *keys: str) -> list[int]:
    raw: Any = None
    for key in keys:
        if payload.get(key) is not None:
            raw = payload[key]
            break
    if not isinstance(raw, list):
        return []
    out: list[int] = []
    for item in raw:
        try:
            if item is not None:
                out.append(int(item))
        except (TypeError, ValueError):
            continue
    return list(dict.fromkeys(out))


def _format_mfg_time(secs: int | float | None) -> str:
    total = int(secs or 0)
    if total <= 0:
        return "-"
    h, m = divmod(total // 60, 60)
    d, h = divmod(h, 24)
    if d:
        return f"{d}d {h}h {m}m"
    return f"{h}h {m}m"


def _tech_label(level_num: int) -> str:
    if level_num == 3:
        return "T3"
    if level_num == 2:
        return "T2"
    return "T1"


def _parse_tech_filter(raw: str | None) -> int | None:
    text = str(raw or "all").strip().upper()
    if text in ("", "ALL", "全部"):
        return None
    if text in ("T1", "1"):
        return 1
    if text in ("T2", "2"):
        return 2
    if text in ("T3", "3"):
        return 3
    return None


def _item_display_name(item: dict[str, Any]) -> str:
    return str(item.get("display_name") or item.get("zh_name") or item.get("en_name") or item.get("type_id", ""))


def _load_hangars_enriched() -> tuple[list[dict[str, Any]], dict[int, str], dict[int, str]]:
    """读取全部机库并补全星系名与展示标签；空库时自动创建默认机库。"""
    _ensure_tables()
    raw_hangars = inventory_manager.get_hangars()
    if not raw_hangars:
        created_id = inventory_manager.create_hangar(_DEFAULT_HANGAR_NAME)
        if created_id > 0:
            raw_hangars = inventory_manager.get_hangars()
    system_ids = [int(h["solar_system_id"]) for h in raw_hangars if h.get("solar_system_id")]
    system_map: dict[int, str] = {}
    if system_ids:
        try:
            system_map = name_resolver.resolve_system_display_names_batch(system_ids)
        except Exception:
            log.warning("解析机库星系显示名失败，降级使用纯机库名", exc_info=True)
            system_map = {}

    enriched: list[dict[str, Any]] = []
    name_map: dict[int, str] = {}
    label_map: dict[int, str] = {}
    for h in raw_hangars:
        hid = int(h["id"])
        name = str(h.get("name") or "")
        sid = h.get("solar_system_id")
        sys_name = system_map.get(int(sid), "") if sid is not None else ""
        display_label = f"{name} ({sys_name})" if sys_name else name
        row = {
            **h,
            "system_name": sys_name,
            "display_label": display_label,
            "label": display_label,
        }
        enriched.append(row)
        name_map[hid] = name
        label_map[hid] = display_label
    return enriched, name_map, label_map


def _fetch_item_volumes(type_ids: list[int]) -> dict[int, float]:
    if not type_ids:
        return {}
    db = get_db()
    rows = db.query_by_ids(
        "ref",
        "SELECT type_id, volume FROM item WHERE type_id IN ({placeholders})",
        list(dict.fromkeys(type_ids)),
    )
    return {int(r["type_id"]): float(r["volume"] or 0.0) for r in rows}


def _snapshot_hangar(hangar_id: int) -> tuple[dict[int, tuple[int, float]], dict[int, str]]:
    items = inventory_manager.get_items(hangar_id, include_derived=False)
    qty_cost = {int(it["type_id"]): (int(it["quantity"]), float(it.get("cost_price") or 0.0)) for it in items}
    names = {int(it["type_id"]): _item_display_name(it) for it in items}
    return qty_cost, names


def _snapshot_blueprints(hangar_id: int) -> tuple[dict[tuple[Any, ...], tuple[int, tuple[int, ...]]], dict[int, str]]:
    acc: dict[tuple[Any, ...], list[int]] = {}
    names: dict[int, str] = {}
    for bp in inventory_manager.get_blueprints(hangar_id):
        bpid = int(bp["blueprint_type_id"])
        key = group_key(bpid, bool(bp["is_bpo"]), int(bp.get("me_level") or 0), int(bp.get("te_level") or 0))
        qty = max(int(bp.get("quantity") or 1), 0)
        acc.setdefault(key, []).extend([int(bp.get("runs") or 0)] * qty)
        if bp.get("zh_name") or bp.get("en_name"):
            names.setdefault(bpid, str(bp.get("zh_name") or bp.get("en_name")))
    return {k: (len(v), tuple(sorted(v))) for k, v in acc.items()}, names


def _build_blueprint_changes(
    before: dict[tuple[Any, ...], tuple[int, tuple[int, ...]]],
    after: dict[tuple[Any, ...], tuple[int, tuple[int, ...]]],
    names: dict[int, str],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for key in sorted(set(before) | set(after)):
        b = before.get(key)
        a = after.get(key)
        if b == a:
            continue
        b_cnt, b_runs = b or (0, ())
        a_cnt, a_runs = a or (0, ())
        kind = "原图" if key[1] else "拷贝"
        attr = f"{kind}  ME{key[2]}  TE{key[3]}"
        values = sorted(set(a_runs or b_runs))
        if not key[1] and values:
            attr += f"  流程{values[0]}" if len(values) == 1 else f"  流程{values[0]}~{values[-1]}"
        result.append(
            {
                "blueprint_type_id": int(key[0]),
                "is_bpo": bool(key[1]),
                "me_level": int(key[2]),
                "te_level": int(key[3]),
                "name": name_resolver.normalize_blueprint_zh_name(names.get(int(key[0]), f"ID:{key[0]}")),
                "attr": attr,
                "qty_before": b_cnt,
                "qty_after": a_cnt,
                "qty_delta": a_cnt - b_cnt,
                "runs_before": list(b_runs),
                "runs_after": list(a_runs),
            }
        )
    return result


def _bp_runs_differ(existing_rows: list[dict[str, Any]], clip_runs: list[int]) -> bool:
    old = sorted(int(r.get("runs") or 0) for r in existing_rows for _ in range(max(int(r.get("quantity") or 1), 0)))
    return old != sorted(int(u) for u in clip_runs)


def _bp_default_checked(existing_rows: list[dict[str, Any]], clip_runs: list[int], delta: int) -> bool:
    if delta < 0:
        return False
    if delta > 0:
        return True
    return _bp_runs_differ(existing_rows, clip_runs)


def _get_occupied_bp_ids() -> set[int]:
    try:
        return plan_execution.get_occupied_blueprint_ids(get_container().db)
    except Exception:
        log.warning("读取已占用蓝图集合失败，按空集合降级", exc_info=True)
        return set()


def _get_running_occupied_bp_ids() -> set[int]:
    try:
        return plan_execution.get_running_occupied_blueprint_ids(get_container().db)
    except Exception:
        log.warning("读取运行中产线占用蓝图集合失败，按空集合降级", exc_info=True)
        return set()


def _load_market_categories() -> list[dict[str, Any]]:
    categories: list[dict[str, Any]] = [{"id": None, "name": "全部"}]
    try:
        for mgid, name in get_container().item_repo.get_root_market_categories():
            if name:
                categories.append({"id": int(mgid), "name": str(name)})
    except Exception:
        log.warning("加载市场分类根列表失败", exc_info=True)
    return categories


def _enrich_blueprints(
    blueprints: list[dict[str, Any]],
    hangar_names: dict[int, str],
) -> list[dict[str, Any]]:
    """为蓝图行批量补全产物信息、科技等级、状态与经济指标（14 列）。"""
    if not blueprints:
        return []
    tech_levels = inventory_manager.get_blueprint_tech_levels()
    reaction_ids = inventory_manager.get_blueprint_reaction_ids()
    occupied = _get_occupied_bp_ids()
    bp_type_ids = list(dict.fromkeys(int(bp["blueprint_type_id"]) for bp in blueprints))
    product_info = inventory_manager.get_blueprint_product_info_batch(bp_type_ids)

    product_ids = list(
        dict.fromkeys(int(info["product_type_id"]) for info in product_info.values() if info.get("product_type_id"))
    )
    market_groups: dict[int, int] = {}
    if product_ids:
        try:
            market_groups = get_container().blueprint_repo.get_product_market_groups(product_ids)
        except Exception:
            log.warning("读取蓝图产物市场分类失败", exc_info=True)
            market_groups = {}

    rows: list[dict[str, Any]] = []
    for bp in blueprints:
        bpid = int(bp["blueprint_type_id"])
        hid = int(bp["hangar_id"])
        is_bpo = bool(bp.get("is_bpo"))
        info = product_info.get(bpid)
        prod_id = int(info["product_type_id"]) if info and info.get("product_type_id") else None
        prod_name = str(info["product_name"]) if info and info.get("product_name") else "-"
        prod_qty = int(info.get("product_quantity") or 1) if info else 1
        base_time = int(info.get("base_time") or 0) if info else 0

        zh_name = name_resolver.normalize_blueprint_zh_name(str(bp.get("zh_name") or ""))
        en_name = str(bp.get("en_name") or "")
        display_name = zh_name or en_name
        if not display_name and prod_name and prod_name != "-":
            display_name = name_resolver.normalize_blueprint_zh_name(
                prod_name.replace(" II", "蓝图 II").replace(" I", "蓝图 I")
            )
        if not display_name:
            display_name = f"ID:{bpid}"

        level_num = int(tech_levels.get(bpid, 1))
        runs_val = int(bp.get("runs") or 0)
        cost_per_run = float(bp.get("cost_per_run") or 0.0)
        if level_num not in (2, 3) or is_bpo:
            cost_per_run_text = "—"
        elif cost_per_run > 0:
            cost_per_run_text = f"{cost_per_run:,.0f} ISK"
        else:
            cost_per_run_text = "—"

        rows.append(
            {
                "id": int(bp["id"]),
                "blueprint_type_id": bpid,
                "type_id": bpid,
                "name": display_name,
                "display_name": display_name,
                "zh_name": zh_name,
                "en_name": en_name,
                "hangar_id": hid,
                "hangar_name": hangar_names.get(hid, ""),
                "product_type_id": prod_id,
                "product_name": prod_name,
                "product_quantity": prod_qty,
                "is_bpo": is_bpo,
                "is_copy": not is_bpo,
                "occupied": int(bp["id"]) in occupied,
                "me_level": int(bp.get("me_level") or 0),
                "te_level": int(bp.get("te_level") or 0),
                "me": int(bp.get("me_level") or 0),
                "te": int(bp.get("te_level") or 0),
                "runs": runs_val,
                "runs_text": "无限" if is_bpo else str(runs_val),
                "quantity": int(bp.get("quantity") or 1),
                "notes": str(bp.get("notes") or ""),
                "tech_level": _tech_label(level_num),
                "tech_level_num": level_num,
                "is_reaction": bpid in reaction_ids,
                "market_group_id": market_groups.get(prod_id) if prod_id is not None else None,
                "base_time": base_time,
                "mfg_time_text": _format_mfg_time(base_time),
                "cost_per_run": cost_per_run,
                "cost_per_run_text": cost_per_run_text,
            }
        )

    status_map = inventory_manager.get_blueprint_status_map(rows)
    settings = user_settings.get_price_settings()
    mat_region = _hub_region(settings.get("mat_hub"))
    prod_region = _hub_region(settings.get("prod_hub"))
    mat_price_type = str(settings.get("mat_price_type") or "sell")
    prod_price_type = str(settings.get("prod_price_type") or "sell")
    mat_mult = _positive_mult(settings.get("mat_mult"))
    prod_mult = _positive_mult(settings.get("prod_mult"))

    bp_materials = inventory_manager.get_blueprint_materials_batch(bp_type_ids)
    material_ids = sorted({int(mid) for mats in bp_materials.values() for mid, _qty in mats})
    c = get_container()
    repo = c.market_repo
    if mat_price_type == "tiered" and material_ids:
        from services.market import tiered_pricing

        tmap = tiered_pricing.get_tiered_prices(
            c.db,
            c.pricing_service,
            material_ids,
            hub=str(settings.get("mat_hub") or "Jita"),
            global_mode="tiered",
            overrides=user_settings.get_material_price_overrides(),
            mat_mult=mat_mult,
        )
        mat_prices = {tid: float(info["unit_price"]) for tid, info in tmap.items()}
        eff_mat_mult = 1.0
    else:
        mat_prices = dict(repo.get_prices_by_region(material_ids, mat_region, mat_price_type)) if material_ids else {}
        eff_mat_mult = mat_mult
    prod_prices = dict(repo.get_prices_by_region(product_ids, prod_region, prod_price_type)) if product_ids else {}

    for row in rows:
        status_text = status_map.get(row["id"], "-")
        row["status_text"] = status_text
        row["status"] = status_text

        materials = bp_materials.get(row["blueprint_type_id"], [])
        total_cost = sum(qty * mat_prices[mid] * eff_mat_mult for mid, qty in materials if mat_prices.get(mid))
        pid = row["product_type_id"]
        prod_price = prod_prices.get(pid) if pid is not None else None

        mat_cost: float | None = round(total_cost, 2) if total_cost > 0 else None
        revenue: float | None = (
            round(prod_price * prod_mult * row["product_quantity"], 2) if prod_price is not None else None
        )
        profit_per_run: float | None = (
            round(revenue - mat_cost, 2) if (revenue is not None and mat_cost is not None) else None
        )
        margin_pct: float | None = (
            round((revenue - mat_cost) / mat_cost * 100.0, 2) if (mat_cost and revenue is not None) else None
        )
        row["material_cost"] = mat_cost
        row["revenue"] = revenue
        row["profit_per_run"] = profit_per_run
        row["margin_pct"] = margin_pct
        row["margin"] = margin_pct
    return rows


# ═══════════════════════════════════════════════════════════
#  机库
# ═══════════════════════════════════════════════════════════


@router.get("/hangars")
def list_hangars() -> dict[str, Any]:
    """列出所有已配置机库（附带星系名与展示标签；空库时自动创建默认机库）。"""
    hangars, _names, _labels = _load_hangars_enriched()
    return {"items": hangars, "count": len(hangars)}


@router.get("/hangars/{hangar_id}/stock")
def get_hangar_stock(hangar_id: int, limit: int = Query(default=200, ge=1, le=2000)) -> dict[str, Any]:
    """查询指定机库库存（按数量降序截断）。"""
    _ensure_tables()
    stock = inventory_manager.get_hangar_stock(hangar_id)
    pairs = sorted(stock.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return {
        "hangar_id": hangar_id,
        "total_types": len(stock),
        "items": [{"type_id": int(tid), "quantity": int(qty)} for tid, qty in pairs],
    }


# ═══════════════════════════════════════════════════════════
#  机库物品（10 列，无 500 行截断）
# ═══════════════════════════════════════════════════════════


@router.get("/items")
def list_inventory_items(
    hangar_id: int | None = None,
    q: str | None = None,
    limit: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    """查询机库物品库存列表（复用 inventory_manager，默认全量不截断，含 10 列派生与估值汇总）。"""
    hangars, hangar_names, _labels = _load_hangars_enriched()
    target_ids = [int(hangar_id)] if hangar_id is not None else [int(h["id"]) for h in hangars]

    all_rows: list[dict[str, Any]] = []
    sell_total_value = 0.0
    unreliable_count = 0
    unreliable_value = 0.0

    for hid in target_ids:
        raw_items = inventory_manager.get_items(hid, include_derived=True)
        total_info = inventory_manager.get_total_value(hid, "sell")
        sell_total_value += float(total_info.get("market_total") or 0.0)
        unreliable_count += int(total_info.get("unreliable_count") or 0)
        unreliable_value += float(total_info.get("unreliable_total") or 0.0)
        h_name = hangar_names.get(hid, "")
        for it in raw_items:
            row = dict(it)
            row["hangar_id"] = hid
            row["hangar_name"] = h_name
            all_rows.append(row)

    volumes = _fetch_item_volumes([int(r["type_id"]) for r in all_rows])
    enriched: list[dict[str, Any]] = []
    book_total_cost = 0.0
    for r in all_rows:
        tid = int(r["type_id"])
        qty = int(r.get("quantity") or 0)
        cost_price = float(r.get("cost_price") or 0.0)
        plan_usage = int(r.get("plan_usage") or 0)
        plan_remain = int(r["plan_remain"]) if r.get("plan_remain") is not None else max(0, qty - plan_usage)
        shortage = max(0, plan_usage - qty)
        tied_capital = round(cost_price * qty, 2)
        sell_price = float(r["sell_price"]) if r.get("sell_price") is not None else None
        sell_total = round(sell_price * qty, 2) if sell_price is not None else None
        credible = r.get("price_credible")
        display_name = _item_display_name(r)
        book_total_cost += cost_price * qty

        enriched.append(
            {
                "id": int(r["id"]),
                "type_id": tid,
                "hangar_id": int(r["hangar_id"]),
                "hangar_name": str(r.get("hangar_name") or ""),
                "display_name": display_name,
                "name": display_name,
                "zh_name": str(r.get("zh_name") or ""),
                "en_name": str(r.get("en_name") or ""),
                "quantity": qty,
                "cost_price": cost_price,
                "plan_usage": plan_usage,
                "plan_active": int(r.get("plan_active") or 0),
                "plan_remain": plan_remain,
                "shortage": shortage,
                "tied_capital": tied_capital,
                "sell_price": sell_price,
                "sell_total": sell_total,
                "buy_price": float(r["buy_price"]) if r.get("buy_price") is not None else None,
                "buy_volume": float(r["buy_volume"]) if r.get("buy_volume") is not None else None,
                "sell_volume": float(r["sell_volume"]) if r.get("sell_volume") is not None else None,
                "price_credible": credible,
                "price_tip": _PRICE_UNRELIABLE_TIP if credible is False else "",
                "volume": float(volumes.get(tid, 0.0)),
            }
        )

    keyword = (q or "").strip().lower()
    if keyword:
        enriched = [
            it
            for it in enriched
            if keyword in it["display_name"].lower()
            or keyword in it["zh_name"].lower()
            or keyword in it["en_name"].lower()
            or keyword in str(it["type_id"])
        ]

    total_item_count = len(enriched)
    if limit is not None:
        enriched = enriched[:limit]

    return {
        "items": enriched,
        "count": len(enriched),
        "item_count": total_item_count,
        "sell_total_value": round(sell_total_value, 2),
        "unreliable_count": unreliable_count,
        "unreliable_value": round(unreliable_value, 2),
        "book_total_cost": round(book_total_cost, 2),
    }


@router.post("/items")
def upsert_inventory_item(payload: dict[str, Any]) -> dict[str, Any]:
    """新增或更新机库物品数量与成本（mode: add 加权合并 | set 全量覆盖）。"""
    _ensure_tables()
    try:
        hangar_id = int(payload["hangar_id"])
        type_id = int(payload["type_id"])
        quantity = int(payload.get("quantity", 0))
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"参数无效: {exc}") from exc
    cost_price = float(payload.get("cost_price", 0.0) or 0.0)
    mode = str(payload.get("mode") or "add").lower()
    if mode == "set":
        item_id = inventory_manager.set_item_quantity(
            hangar_id, type_id, quantity, cost_price if "cost_price" in payload else None
        )
    else:
        if quantity <= 0:
            raise HTTPException(status_code=400, detail="数量必须大于 0")
        item_id = inventory_manager.add_item(hangar_id, type_id, quantity, cost_price)
    get_event_bus().publish(
        EVENT_INVENTORY_CHANGED,
        {"action": "upsert_item", "hangar_id": hangar_id, "type_id": type_id},
    )
    return {"ok": True, "id": item_id, "hangar_id": hangar_id, "type_id": type_id, "quantity": quantity}


@router.patch("/items/{item_id}")
def patch_inventory_item(item_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """修改指定库存条目的数量、成本价或移动至其他机库。"""
    _ensure_tables()
    db = get_db()
    existing = db.query_one("user", "SELECT * FROM inventory_items WHERE id = ?", (item_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="库存条目不存在")
    updated = False
    if "quantity" in payload and payload["quantity"] is not None:
        qty = int(payload["quantity"])
        if qty < 0:
            raise HTTPException(status_code=400, detail="数量不能为负数")
        updated = inventory_manager.update_quantity(item_id, qty) or updated
    if "cost_price" in payload and payload["cost_price"] is not None:
        cost = float(payload["cost_price"])
        updated = inventory_manager.update_cost_price(item_id, cost) or updated
    if "hangar_id" in payload and payload["hangar_id"] is not None:
        target_hangar = int(payload["hangar_id"])
        if target_hangar != int(existing["hangar_id"]):
            inventory_manager.move_items([item_id], target_hangar)
            updated = True
    row = db.query_one("user", "SELECT * FROM inventory_items WHERE id = ?", (item_id,))
    if updated:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "patch_item", "item_id": item_id})
    return {"ok": True, "updated": updated, "item": dict(row) if row else None}


@router.delete("/items/{item_id}")
def delete_inventory_item(item_id: int) -> dict[str, Any]:
    """删除单条库存记录。"""
    _ensure_tables()
    ok = inventory_manager.remove_item(item_id)
    if not ok:
        raise HTTPException(status_code=404, detail="库存条目不存在")
    get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "delete_item", "item_id": item_id})
    return {"ok": True, "deleted_id": item_id}


@router.post("/items/batch-delete")
def batch_delete_inventory_items(payload: dict[str, Any]) -> dict[str, Any]:
    """批量删除库存条目。"""
    _ensure_tables()
    ids = _extract_ids(payload, "item_ids", "ids")
    if not ids:
        raise HTTPException(status_code=400, detail="item_ids 不能为空")
    deleted = 0
    for item_id in ids:
        if inventory_manager.remove_item(item_id):
            deleted += 1
    if deleted > 0:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "batch_delete_items", "deleted": deleted})
    return {"ok": True, "deleted": deleted}


@router.post("/items/batch-move")
def batch_move_inventory_items(payload: dict[str, Any]) -> dict[str, Any]:
    """批量将选中的库存条目移动到目标机库。"""
    _ensure_tables()
    ids = _extract_ids(payload, "item_ids", "ids")
    try:
        target_hangar = int(payload["target_hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 target_hangar_id") from exc
    if not ids:
        raise HTTPException(status_code=400, detail="item_ids 不能为空")
    db = get_db()
    rows = db.query_by_ids(
        "user",
        "SELECT id, hangar_id FROM inventory_items WHERE id IN ({placeholders})",
        ids,
    )
    movable_ids = [int(r["id"]) for r in rows if int(r["hangar_id"]) != target_hangar]
    if movable_ids:
        inventory_manager.move_items(movable_ids, target_hangar)
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "batch_move", "target_hangar_id": target_hangar, "moved": len(movable_ids)},
        )
    return {"ok": True, "moved": len(movable_ids), "target_hangar_id": target_hangar}


@router.post("/items/batch-cost")
def batch_update_cost_price(payload: dict[str, Any]) -> dict[str, Any]:
    """批量修改库存条目成本价（mode=market 按贸易中心市价×倍率 | mode=manual 手动定价）。"""
    _ensure_tables()
    mode = str(payload.get("mode") or "").strip().lower()
    if not mode:
        mode = "market" if payload.get("price_type") in ("sell", "buy", "avg") else "manual"

    if mode == "market":
        ids = _extract_ids(payload, "item_ids", "ids")
        if not ids:
            raise HTTPException(status_code=400, detail="请提供 item_ids")
        price_type = str(payload.get("price_type") or "sell").strip().lower()
        if price_type not in ("sell", "buy", "avg"):
            raise HTTPException(status_code=400, detail="price_type 仅支持 sell/buy/avg")
        ps = user_settings.get_price_settings()
        hub = str(payload.get("hub") or ps.get("mat_hub") or "Jita")
        region_id = _hub_region(hub)
        mult = _positive_mult(payload.get("multiplier", payload.get("discount", ps.get("mat_mult", 1.0))))
        user_settings.set_material_price_mult(mult)

        db = get_db()
        rows = db.query_by_ids(
            "user",
            "SELECT id, type_id FROM inventory_items WHERE id IN ({placeholders})",
            ids,
        )
        type_ids = list(dict.fromkeys(int(r["type_id"]) for r in rows))
        prices = (
            dict(get_container().market_repo.get_prices_by_region(type_ids, region_id, price_type)) if type_ids else {}
        )
        name_rows = (
            db.query_by_ids(
                "ref",
                "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                type_ids,
            )
            if type_ids
            else []
        )
        name_map = {int(nr["type_id"]): str(nr["zh_name"] or nr["en_name"] or nr["type_id"]) for nr in name_rows}
        updated = 0
        skipped_names: list[str] = []
        for r in rows:
            item_id = int(r["id"])
            tid = int(r["type_id"])
            base_price = prices.get(tid)
            if base_price is None or base_price <= 0:
                skipped_names.append(name_map.get(tid, str(tid)))
                continue
            if inventory_manager.update_cost_price(item_id, round(float(base_price) * mult, 2)):
                updated += 1
        if updated > 0:
            get_event_bus().publish(
                EVENT_INVENTORY_CHANGED,
                {"action": "batch_cost_market", "updated": updated, "hub": hub, "price_type": price_type},
            )
        return {
            "ok": True,
            "mode": "market",
            "hub": hub,
            "price_type": price_type,
            "multiplier": mult,
            "updated": updated,
            "skipped": len(skipped_names),
            "skipped_names": skipped_names,
        }

    updated = 0
    if isinstance(payload.get("items"), list):
        for entry in payload["items"]:
            if not isinstance(entry, dict) or entry.get("id") is None:
                continue
            cost = max(0.0, float(entry.get("cost_price", 0.0) or 0.0))
            if inventory_manager.update_cost_price(int(entry["id"]), cost):
                updated += 1
    else:
        ids = _extract_ids(payload, "item_ids", "ids")
        if not ids:
            raise HTTPException(status_code=400, detail="请提供 item_ids 或 items")
        cost = max(0.0, float(payload.get("cost_price", 0.0) or 0.0))
        for item_id in ids:
            if inventory_manager.update_cost_price(item_id, cost):
                updated += 1
    if updated > 0:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "batch_cost", "updated": updated})
    return {"ok": True, "mode": "manual", "updated": updated, "skipped": 0}


# ═══════════════════════════════════════════════════════════
#  物品剪贴板导入与钱包买入记录导入
# ═══════════════════════════════════════════════════════════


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
    hangar_names = {int(it["type_id"]): _item_display_name(it) for it in existing_items}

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
                "name": str(it.get("zh_name") or it.get("raw_name") or tid),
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
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc
    mode = _normalize_import_mode(payload.get("mode"), default="full")
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list):
        raise HTTPException(status_code=400, detail="items 必须为数组")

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
    hangar_id = int(payload.get("hangar_id") or 0)
    text = str(payload.get("text") or "")
    rows, stats = inventory_clipboard_service.parse_purchase_clipboard(text)

    items: list[dict[str, Any]] = []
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
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id") from exc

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
        raise HTTPException(status_code=400, detail="请提供 items 或 text")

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


# ═══════════════════════════════════════════════════════════
#  蓝图库（14 列经济指标、筛选、批量操作与正式导入）
# ═══════════════════════════════════════════════════════════


@router.get("/blueprints/categories")
def list_blueprint_categories() -> dict[str, Any]:
    """返回蓝图产物市场分类根列表。"""
    items = _load_market_categories()
    return {"items": items, "count": len(items)}


@router.get("/blueprints")
def list_inventory_blueprints(
    hangar_id: int | None = None,
    type_filter: str = Query(default="all"),
    tech_level: str = Query(default="all"),
    market_group_id: int | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int | None = Query(default=None, ge=1),
) -> dict[str, Any]:
    """查询蓝图库列表（无 500 行截断，补齐 14 列经济字段与组合统计）。"""
    _hangars, hangar_names, _labels = _load_hangars_enriched()
    raw_bps = inventory_manager.get_blueprints(hangar_id)
    all_rows = _enrich_blueprints(raw_bps, hangar_names)

    summary = {
        "total": len(all_rows),
        "bpo": sum(1 for r in all_rows if r["is_bpo"] and not r["is_reaction"]),
        "bpc": sum(1 for r in all_rows if not r["is_bpo"] and not r["is_reaction"]),
        "unused": sum(1 for r in all_rows if not r["occupied"]),
    }

    rows = all_rows
    tf = str(type_filter or "all").strip().lower()
    if tf in ("bpo", "原图", "蓝图原图"):
        rows = [r for r in rows if r["is_bpo"] and not r["is_reaction"]]
    elif tf in ("bpc", "拷贝", "蓝图拷贝"):
        rows = [r for r in rows if not r["is_bpo"] and not r["is_reaction"]]
    elif tf in ("reaction", "反应", "反应公式"):
        rows = [r for r in rows if r["is_reaction"]]

    target_tech = _parse_tech_filter(tech_level)
    if target_tech is not None:
        rows = [r for r in rows if r["tech_level_num"] == target_tech]

    if market_group_id is not None:
        try:
            matching_ids = get_container().item_repo.get_market_descendants(int(market_group_id))
        except Exception:
            log.warning("查询市场分类子树失败 market_group_id=%s", market_group_id, exc_info=True)
            matching_ids = set()
        rows = [r for r in rows if r["product_type_id"] in matching_ids]

    keyword = (q or "").strip().lower()
    if keyword:
        rows = [
            r
            for r in rows
            if keyword in r["zh_name"].lower()
            or keyword in r["en_name"].lower()
            or keyword in r["name"].lower()
            or keyword in r["product_name"].lower()
            or keyword in str(r["blueprint_type_id"])
        ]

    total_filtered = len(rows)
    if limit is not None:
        rows = rows[:limit]

    return {
        "items": rows,
        "count": len(rows),
        "total_count": total_filtered,
        "summary": summary,
        "categories": _load_market_categories(),
        "price_settings": user_settings.get_price_settings(),
    }


@router.post("/blueprints")
def create_inventory_blueprint(payload: dict[str, Any]) -> dict[str, Any]:
    """新增单条蓝图记录（可用于手动入库或 T2 发明结果结算入库）。"""
    _ensure_tables()
    try:
        hangar_id = int(payload.get("hangar_id") or 1)
        bp_type_id = int(payload["blueprint_type_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请提供有效的 hangar_id 与 blueprint_type_id") from exc

    is_bpo = bool(payload.get("is_bpo", False))
    me_level = max(0, min(10, int(payload.get("me_level", 0) or 0)))
    te_level = max(0, min(20, int(payload.get("te_level", 0) or 0)))
    runs = 0 if is_bpo else max(1, int(payload.get("runs", 1) or 1))
    quantity = max(1, int(payload.get("quantity", 1) or 1))
    cost_per_run = max(0.0, float(payload.get("cost_per_run", 0.0) or 0.0))
    notes = str(payload.get("notes", "") or "").strip()

    bp_id = blueprint_inventory_service.add_blueprint(
        hangar_id=hangar_id,
        blueprint_type_id=bp_type_id,
        is_bpo=is_bpo,
        me_level=me_level,
        te_level=te_level,
        runs=runs,
        quantity=quantity,
        notes=notes,
        cost_per_run=cost_per_run,
    )
    get_event_bus().publish(
        EVENT_INVENTORY_CHANGED,
        {"action": "create_blueprint", "blueprint_id": bp_id, "hangar_id": hangar_id},
    )
    return {"ok": True, "id": bp_id}


@router.patch("/blueprints/{bp_id}")
def patch_inventory_blueprint(bp_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """修改蓝图所在机库、ME/TE、流程数或每流程成本（BPO 禁止负 runs，BPC 要求 runs >= 1）。"""
    _ensure_tables()
    db = get_db()
    existing = db.query_one("user", "SELECT * FROM user_blueprints WHERE id = ?", (bp_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="蓝图记录不存在")
    is_bpo = bool(existing["is_bpo"])

    updates: dict[str, Any] = {}
    field_map = {
        "hangar_id": int,
        "me_level": int,
        "te_level": int,
        "runs": int,
        "cost_per_run": float,
        "notes": str,
        "quantity": int,
    }
    for key, caster in field_map.items():
        if key not in payload or payload[key] is None:
            continue
        try:
            val: Any = caster(payload[key])
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"字段 {key} 格式无效") from exc
        if key == "me_level":
            val = max(0, min(10, int(val)))
        elif key == "te_level":
            val = max(0, min(20, int(val)))
        elif key == "runs":
            runs_val = int(val)
            if is_bpo and runs_val < 0:
                raise HTTPException(status_code=400, detail="原图(BPO)不允许将流程数设为负数")
            if not is_bpo and runs_val < 1:
                raise HTTPException(status_code=400, detail="拷贝图(BPC)流程数必须 >= 1")
            val = runs_val
        elif key == "quantity":
            val = max(1, int(val))
        elif key == "cost_per_run":
            val = max(0.0, float(val))
        updates[key] = val

    if updates:
        base_fields = {k: v for k, v in updates.items() if k != "cost_per_run"}
        if base_fields:
            inventory_manager.update_blueprint(bp_id, **base_fields)
        if "cost_per_run" in updates:
            inventory_manager.update_blueprints_batch([bp_id], cost_per_run=updates["cost_per_run"])
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "patch_blueprint", "blueprint_id": bp_id})
    row = db.query_one("user", "SELECT * FROM user_blueprints WHERE id = ?", (bp_id,))
    return {"ok": True, "blueprint": dict(row) if row else None}


@router.delete("/blueprints/{bp_id}")
def delete_inventory_blueprint(bp_id: int) -> dict[str, Any]:
    """删除单条蓝图记录。"""
    _ensure_tables()
    ok = inventory_manager.delete_blueprint(bp_id)
    if not ok:
        raise HTTPException(status_code=404, detail="蓝图记录不存在")
    get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "delete_blueprint", "blueprint_id": bp_id})
    return {"ok": True, "deleted_id": bp_id}


@router.post("/blueprints/batch-delete")
def batch_delete_blueprints(payload: dict[str, Any]) -> dict[str, Any]:
    """批量删除蓝图记录。"""
    _ensure_tables()
    ids = _extract_ids(payload, "blueprint_ids", "ids")
    if not ids:
        raise HTTPException(status_code=400, detail="blueprint_ids 不能为空")
    deleted = inventory_manager.delete_blueprints_batch(ids)
    if deleted > 0:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "batch_delete_blueprints", "deleted": deleted})
    return {"ok": True, "deleted": deleted}


@router.post("/blueprints/batch-move")
def batch_move_blueprints(payload: dict[str, Any]) -> dict[str, Any]:
    """批量将蓝图移动到目标机库。"""
    _ensure_tables()
    ids = _extract_ids(payload, "blueprint_ids", "ids")
    try:
        target_hangar_id = int(payload["target_hangar_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="请指定有效的 target_hangar_id") from exc
    if not ids:
        raise HTTPException(status_code=400, detail="blueprint_ids 不能为空")
    moved = inventory_manager.move_blueprints_to_hangar(ids, target_hangar_id)
    if moved > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "batch_move_blueprints", "target_hangar_id": target_hangar_id, "moved": moved},
        )
    return {"ok": True, "moved": moved, "target_hangar_id": target_hangar_id}


@router.post("/blueprints/batch-update")
def batch_update_blueprints(payload: dict[str, Any]) -> dict[str, Any]:
    """批量修改蓝图 ME/TE/runs/cost_per_run。"""
    _ensure_tables()
    ids = _extract_ids(payload, "blueprint_ids", "ids")
    if not ids:
        raise HTTPException(status_code=400, detail="blueprint_ids 不能为空")
    updates: dict[str, Any] = {}
    if "me_level" in payload and payload["me_level"] is not None:
        updates["me_level"] = max(0, min(10, int(payload["me_level"])))
    if "te_level" in payload and payload["te_level"] is not None:
        updates["te_level"] = max(0, min(20, int(payload["te_level"])))
    if "runs" in payload and payload["runs"] is not None:
        runs_val = int(payload["runs"])
        if runs_val < 0:
            raise HTTPException(status_code=400, detail="流程数不能为负数")
        updates["runs"] = runs_val
    if "cost_per_run" in payload and payload["cost_per_run"] is not None:
        updates["cost_per_run"] = max(0.0, float(payload["cost_per_run"]))
    if not updates:
        raise HTTPException(status_code=400, detail="请至少提供一个可更新字段")

    updated = inventory_manager.update_blueprints_batch(ids, **updates)
    if updated > 0:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "batch_update_blueprints", "updated": updated, "fields": list(updates.keys())},
        )
    return {"ok": True, "updated": updated, "fields": updates}


@router.post("/blueprints/auto-fill-cost")
def auto_fill_blueprint_cost(payload: dict[str, Any]) -> dict[str, Any]:
    """对选中 T2/T3 BPC 批量计算发明期望成本并写入 cost_per_run（跳过非 T2/T3 或无公式项）。"""
    _ensure_tables()
    ids = _extract_ids(payload, "blueprint_ids", "ids")
    if not ids:
        raise HTTPException(status_code=400, detail="blueprint_ids 不能为空")

    db = get_db()
    rows = [
        dict(r)
        for r in db.query_by_ids(
            "user",
            "SELECT id, hangar_id, blueprint_type_id, is_bpo FROM user_blueprints WHERE id IN ({placeholders})",
            ids,
        )
    ]
    tech_levels = inventory_manager.get_blueprint_tech_levels()
    targets = [
        r for r in rows if not bool(r.get("is_bpo")) and int(tech_levels.get(int(r["blueprint_type_id"]), 1)) in (2, 3)
    ]

    value_by_bpid: dict[int, float] = {}
    for bpid in sorted({int(r["blueprint_type_id"]) for r in targets}):
        try:
            info = research_plans.research_cost_per_run(get_container().db, bpid)
        except Exception:
            log.warning("计算发明期望成本失败 bp=%s", bpid, exc_info=True)
            continue
        if not info or info.get("kind") != "invention":
            continue
        outcomes = info.get("outcomes") or []
        matched = next((o for o in outcomes if int(o.get("blueprint_type_id") or 0) == bpid), None)
        value = float((matched or {}).get("cost_per_run") or 0.0)
        if value <= 0:
            value = float(info.get("cost_per_run") or 0.0)
        if value > 0:
            value_by_bpid[bpid] = round(value, 2)

    grouped: dict[float, list[int]] = {}
    for r in targets:
        bpid = int(r["blueprint_type_id"])
        cost = value_by_bpid.get(bpid)
        if cost is not None and cost > 0:
            grouped.setdefault(cost, []).append(int(r["id"]))

    updated = 0
    details: list[dict[str, Any]] = []
    for cost, group_ids in grouped.items():
        updated += inventory_manager.update_blueprints_batch(group_ids, cost_per_run=cost)
        details.append({"cost_per_run": cost, "blueprint_ids": group_ids})

    skipped = len(ids) - updated
    if updated > 0:
        get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "auto_fill_cost", "updated": updated})
    return {"ok": True, "updated": updated, "skipped": skipped, "details": details}


def _normalize_bpc_runs_and_copies(bp: dict[str, Any], max_limit: int) -> tuple[int, int]:
    """将蓝图库存行归一化为 (单张流程数, 份数)。

    契约语义：
    - 原图 (is_bpo=True) 无单张流程概念，返回 (0, max(1, quantity))；
    - 拷贝 (is_bpo=False) 若 copies>1 且 raw_runs 远超单张上限 (max_limit + 9) 并能被 copies 整除，
      视为历史把总流程写入 runs 的堆叠数据，按 raw_runs // copies 还原单张流程。
    """
    copies = max(1, int(bp.get("quantity") or 1))
    if bool(bp.get("is_bpo")):
        return 0, copies
    raw_runs = max(1, int(bp.get("runs") or 1))
    if copies > 1 and max_limit > 0 and raw_runs > max_limit + 9 and raw_runs % copies == 0:
        return raw_runs // copies, copies
    return raw_runs, copies


@router.post("/blueprints/add-to-plan")
def add_blueprints_to_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """多选蓝图按 (blueprint_type_id, is_bpo, me_level, te_level, per_runs) 分组合并并行数批量入制造规划。"""
    _ensure_tables()
    ids = _extract_ids(payload, "blueprint_ids", "ids")
    if not ids:
        raise HTTPException(status_code=400, detail="blueprint_ids 不能为空")

    db = get_db()
    rows = [
        dict(r)
        for r in db.query_by_ids(
            "user",
            "SELECT id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, COALESCE(quantity, 1) AS quantity "
            "FROM user_blueprints WHERE id IN ({placeholders})",
            ids,
        )
    ]
    if not rows:
        raise HTTPException(status_code=404, detail="未找到指定蓝图记录")

    unique_bp_ids = list(dict.fromkeys(int(r["blueprint_type_id"]) for r in rows))
    product_info = inventory_manager.get_blueprint_product_info_batch(unique_bp_ids)
    max_limit_map: dict[int, int] = {}
    if unique_bp_ids:
        ph = ",".join("?" for _ in unique_bp_ids)
        with db.connect("bp") as bp_conn:
            for bpid_r, limit_r in bp_conn.execute(
                f"SELECT blueprint_type_id, max_production_limit FROM blueprint_activities "
                f"WHERE activity = 'manufacturing' AND blueprint_type_id IN ({ph})",
                unique_bp_ids,
            ).fetchall():
                max_limit_map[int(bpid_r)] = int(limit_r or 0)

    valid: list[dict[str, Any]] = []
    skipped = 0
    for r in rows:
        bpid = int(r["blueprint_type_id"])
        info = product_info.get(bpid)
        if not info or not info.get("product_type_id"):
            skipped += 1
            continue
        per_runs, copies = _normalize_bpc_runs_and_copies(r, max_limit_map.get(bpid, 0))
        valid.append(
            {
                **r,
                "product_type_id": int(info["product_type_id"]),
                "product_name": str(info["product_name"]),
                "_per_runs": per_runs,
                "_copies": copies,
            }
        )

    if not valid:
        raise HTTPException(status_code=400, detail="所选蓝图无产物信息，无法加入制造规划")

    groups: dict[tuple[int, bool, int, int, int], list[dict[str, Any]]] = {}
    for bp in valid:
        is_bpo = bool(bp.get("is_bpo"))
        key = (
            int(bp["blueprint_type_id"]),
            is_bpo,
            int(bp.get("me_level") or 0),
            int(bp.get("te_level") or 0),
            0 if is_bpo else int(bp["_per_runs"]),
        )
        groups.setdefault(key, []).append(bp)

    char_name = str(payload.get("char_name") or "").strip()
    if not char_name:
        try:
            chars = char_config_resolver.get_character_list()
            if chars:
                char_name = chars[0]
        except Exception:
            log.warning("读取角色列表失败，按空角色名计算计划指标", exc_info=True)
            char_name = ""

    settings = user_settings.load_settings()
    price_settings = settings.get("price_settings") or {}
    mat_hub = str(price_settings.get("mat_hub") or "Jita")
    sell_hub = str(price_settings.get("prod_hub") or "Jita")
    mat_price_type = str(price_settings.get("mat_price_type") or "buy")
    prod_price_type = str(price_settings.get("prod_price_type") or "sell")
    mat_mult = _positive_mult(price_settings.get("mat_mult"))
    prod_mult = _positive_mult(price_settings.get("prod_mult"))
    deposit_hangar_id = settings.get("default_deposit_hangar_id")
    mat_hangar_id, solar_system_id = inventory_manager.get_default_mat_hangar_and_system()
    hangar_name = inventory_manager.get_hangar_name(mat_hangar_id)

    plan_rows: list[dict[str, Any]] = []
    for bps in groups.values():
        is_bpo = bool(bps[0].get("is_bpo"))
        parallels = sum(int(item["_copies"]) for item in bps)
        prod_type_id = int(bps[0]["product_type_id"])
        product_name = str(bps[0]["product_name"])
        runs = 1 if is_bpo else max(1, int(bps[0]["_per_runs"]))
        me = int(bps[0].get("me_level") or 0)
        te = int(bps[0].get("te_level") or 0)
        d = {
            "parallels": parallels,
            "me": me,
            "te": te,
            "char": char_name,
            "fac": hangar_name,
            "runs": runs,
        }
        metrics = plan_service.calculate_plan_metrics(
            {
                "product_type_id": prod_type_id,
                "product_name": product_name,
                "runs": runs,
                "parallels": parallels,
                "me_level": me,
                "te_level": te,
                "mat_hub": mat_hub,
                "sell_hub": sell_hub,
                "char_name": char_name,
                "facility": hangar_name,
                "mat_hangar_id": mat_hangar_id,
                "solar_system_id": solar_system_id,
            },
            char_name=char_name,
            mat_price_type=mat_price_type,
            prod_price_type=prod_price_type,
            mat_mult=mat_mult,
            prod_mult=prod_mult,
        )
        plan_rows.append(
            {
                "type_id": prod_type_id,
                "product_name": product_name,
                "data": d,
                "metrics": metrics,
                "bp_ids": [int(b["id"]) for b in bps],
                "mat_hangar_id": mat_hangar_id,
                "solar_system_id": solar_system_id,
                "deposit_hangar_id": deposit_hangar_id,
                "mat_hub": mat_hub,
                "sell_hub": sell_hub,
                "facility": hangar_name,
            }
        )

    plan_ids = plan_service.insert_plans_batch(plan_rows, auto_bind=False)
    bindings = [(pid, r["bp_ids"]) for pid, r in zip(plan_ids, plan_rows, strict=False) if pid and pid > 0]
    if bindings:
        plan_execution.bind_blueprints_many(bindings)

    bus = get_event_bus()
    bus.publish(EVENT_PLANS_CHANGED, {"source": "inventory_blueprint", "count": len(plan_ids)})
    bus.publish(EVENT_INVENTORY_CHANGED, {"action": "add_blueprints_to_plan", "count": len(valid)})
    return {
        "ok": True,
        "plan_ids": plan_ids,
        "groups": len(plan_rows),
        "blueprint_count": len(valid),
        "skipped": skipped,
    }


# ═══════════════════════════════════════════════════════════
#  蓝图剪贴板导入（正式复用 ui_data_service）
# ═══════════════════════════════════════════════════════════


@router.post("/blueprints/import/preview")
@router.post("/blueprints/import-preview")
def preview_blueprint_import(payload: dict[str, Any]) -> dict[str, Any]:
    """正式蓝图剪贴板解析（兼容 5 列 Tab、过滤材料行、full 默认待删与占用标记）。"""
    _ensure_tables()
    text = str(payload.get("text") or "").strip()
    hangar_id = int(payload.get("hangar_id") or 1)
    mode = _normalize_import_mode(payload.get("mode"), default="full")
    if not text:
        return {
            "hangar_id": hangar_id,
            "mode": mode,
            "items": [],
            "filtered_materials": 0,
            "unresolved_count": 0,
            "unmatched": [],
        }

    parsed, filtered_materials, unresolved_count = ui_data_service.parse_blueprint_clipboard_text(
        text, db=get_container().db
    )
    running_locked = _get_running_occupied_bp_ids()
    all_occupied = _get_occupied_bp_ids()
    pending_only = all_occupied - running_locked

    existing_groups: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    names: dict[int, str] = {}
    for bp in inventory_manager.get_blueprints(hangar_id):
        bpid = int(bp["blueprint_type_id"])
        key = group_key(bpid, bool(bp["is_bpo"]), int(bp.get("me_level") or 0), int(bp.get("te_level") or 0))
        existing_groups.setdefault(key, []).append(
            {
                "id": int(bp["id"]),
                "runs": int(bp.get("runs") or 0),
                "quantity": int(bp.get("quantity") or 1),
                "notes": str(bp.get("notes") or ""),
                "occupied": int(bp["id"]) in running_locked,
                "pending_occupied": int(bp["id"]) in pending_only,
            }
        )
        if bp.get("zh_name") or bp.get("en_name"):
            names.setdefault(bpid, str(bp.get("zh_name") or bp.get("en_name")))

    clip_groups: dict[tuple[Any, ...], list[int]] = {}
    for r in parsed:
        bpid = int(r["blueprint_type_id"])
        key = group_key(bpid, bool(r["is_bpo"]), int(r["me"]), int(r["te"]))
        clip_groups.setdefault(key, []).extend([int(r["runs"])] * int(r["qty"]))
        if r.get("name"):
            names.setdefault(bpid, str(r["name"]))

    items: list[dict[str, Any]] = []
    for key in sorted(set(clip_groups) | set(existing_groups)):
        ex_rows = existing_groups.get(key, [])
        clip_runs = clip_groups.get(key, [])
        existing_qty = sum(max(int(r.get("quantity") or 1), 0) for r in ex_rows)
        clip_qty = len(clip_runs)
        if mode == "full":
            target_qty = clip_qty
            delta = clip_qty - existing_qty
        else:
            target_qty = existing_qty + clip_qty
            delta = clip_qty
        occupied_count = sum(max(int(r.get("quantity") or 1), 0) for r in ex_rows if r.get("occupied"))
        pending_occupied_count = sum(max(int(r.get("quantity") or 1), 0) for r in ex_rows if r.get("pending_occupied"))
        diff_status = (
            "new"
            if existing_qty == 0
            else ("delete" if delta < 0 else ("update" if delta > 0 or _bp_runs_differ(ex_rows, clip_runs) else "same"))
        )
        selected = _bp_default_checked(ex_rows, clip_runs, delta)
        items.append(
            {
                "blueprint_type_id": int(key[0]),
                "type_id": int(key[0]),
                "name": name_resolver.normalize_blueprint_zh_name(names.get(int(key[0]), f"ID:{key[0]}")),
                "is_bpo": bool(key[1]),
                "me": int(key[2]),
                "te": int(key[3]),
                "me_level": int(key[2]),
                "te_level": int(key[3]),
                "runs": clip_runs[0] if clip_runs else (ex_rows[0]["runs"] if ex_rows else 0),
                "clip_runs": clip_runs,
                "existing_rows": ex_rows,
                "qty": clip_qty,
                "quantity": clip_qty,
                "existing_qty": existing_qty,
                "target_qty": target_qty,
                "delta": delta,
                "diff_status": diff_status,
                "occupied_count": occupied_count,
                "pending_occupied_count": pending_occupied_count,
                "blocked": bool(occupied_count >= existing_qty and existing_qty > 0 and delta < 0),
                "selected": selected,
                "checked": selected,
            }
        )

    return {
        "hangar_id": hangar_id,
        "mode": mode,
        "items": items,
        "filtered_materials": filtered_materials,
        "unresolved_count": unresolved_count,
        "unmatched": [],
    }


@router.post("/blueprints/import/apply")
@router.post("/blueprints/import-apply")
def apply_blueprint_import(payload: dict[str, Any]) -> dict[str, Any]:
    """正式复用 ui_data_service.apply_blueprint_diff 应用蓝图差异并返回 changes 明细。"""
    _ensure_tables()
    hangar_id = int(payload.get("hangar_id") or 1)
    mode = _normalize_import_mode(payload.get("mode"), default="full")
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list):
        raise HTTPException(status_code=400, detail="items 必须为数组")

    before_map, names_before = _snapshot_blueprints(hangar_id)
    diff_rows: list[dict[str, Any]] = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        is_selected = it.get("selected") if "selected" in it else it.get("checked", True)
        if not is_selected:
            continue
        bpid_raw = it.get("blueprint_type_id", it.get("type_id"))
        if bpid_raw is None:
            continue
        bpid = int(bpid_raw)
        is_bpo = bool(it.get("is_bpo", True))
        me = max(0, min(10, int(it.get("me", it.get("me_level", 0)) or 0)))
        te = max(0, min(20, int(it.get("te", it.get("te_level", 0)) or 0)))
        if "clip_runs" in it and isinstance(it["clip_runs"], list):
            clip_runs = [int(u) for u in it["clip_runs"]]
        else:
            qty = max(0, int(it.get("qty", it.get("quantity", 1)) or 0))
            runs = 0 if is_bpo else max(0, int(it.get("runs", 1) or 0))
            clip_runs = [runs] * qty
        existing_rows = list(it.get("existing_rows") or [])
        if "existing_rows" not in it and it.get("existing_id"):
            existing_rows = [
                {
                    "id": int(it["existing_id"]),
                    "runs": 0 if is_bpo else int(it.get("runs", 1) or 0),
                    "quantity": max(1, int(it.get("existing_qty", 1) or 1)),
                    "notes": "",
                }
            ]
        target_qty = int(it.get("target_qty", len(clip_runs)) or 0)
        diff_rows.append(
            {
                "blueprint_type_id": bpid,
                "is_bpo": is_bpo,
                "me": me,
                "te": te,
                "clip_runs": clip_runs,
                "existing_rows": existing_rows,
                "target_qty": max(0, target_qty),
            }
        )

    added, removed, blocked = ui_data_service.apply_blueprint_diff(diff_rows, hangar_id, mode, db=get_container().db)
    after_map, names_after = _snapshot_blueprints(hangar_id)
    changes = _build_blueprint_changes(before_map, after_map, {**names_before, **names_after})
    if added or removed or changes:
        get_event_bus().publish(
            EVENT_INVENTORY_CHANGED,
            {"action": "import_blueprints", "hangar_id": hangar_id, "added": added, "removed": removed},
        )
    return {
        "ok": True,
        "hangar_id": hangar_id,
        "mode": mode,
        "added": added,
        "removed": removed,
        "blocked": blocked,
        "applied": added + removed,
        "changes": changes,
    }
