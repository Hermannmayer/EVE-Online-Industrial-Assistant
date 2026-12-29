"""蓝图库读写、经济指标、规划绑定与剪贴板导入路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.container import get_container
from core.logger import log
from domain.blueprint_sync import group_key
from services.esi import char_config_resolver
from services.industry import plan_execution, plan_service, research_plans
from services.infra import name_resolver, ui_data_service, user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus
from services.storage import blueprint_inventory_service, inventory_manager

from .._i18n_text import text
from .schemas import (
    _bp_default_checked,
    _bp_runs_differ,
    _build_blueprint_changes,
    _enrich_blueprints,
    _ensure_tables,
    _extract_ids,
    _get_occupied_bp_ids,
    _get_running_occupied_bp_ids,
    _load_hangars_enriched,
    _load_market_categories,
    _normalize_bpc_runs_and_copies,
    _normalize_import_mode,
    _parse_tech_filter,
    _positive_mult,
    _snapshot_blueprints,
)

router = APIRouter()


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
        raise HTTPException(
            status_code=400,
            detail=text(
                "请提供有效的 hangar_id 与 blueprint_type_id", "Please provide a valid hangar_id and blueprint_type_id"
            ),
        ) from exc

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
        raise HTTPException(status_code=404, detail=text("蓝图记录不存在", "Blueprint record does not exist"))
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
            raise HTTPException(
                status_code=400, detail=text(f"字段 {key} 格式无效", f"Invalid format for field {key}")
            ) from exc
        if key == "me_level":
            val = max(0, min(10, int(val)))
        elif key == "te_level":
            val = max(0, min(20, int(val)))
        elif key == "runs":
            runs_val = int(val)
            if is_bpo and runs_val < 0:
                raise HTTPException(
                    status_code=400,
                    detail=text("原图(BPO)不允许将流程数设为负数", "A BPO cannot have a negative number of runs"),
                )
            if not is_bpo and runs_val < 1:
                raise HTTPException(
                    status_code=400, detail=text("拷贝图(BPC)流程数必须 >= 1", "A BPC must have at least 1 run")
                )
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
        raise HTTPException(status_code=404, detail=text("蓝图记录不存在", "Blueprint record does not exist"))
    get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "delete_blueprint", "blueprint_id": bp_id})
    return {"ok": True, "deleted_id": bp_id}


@router.post("/blueprints/batch-delete")
def batch_delete_blueprints(payload: dict[str, Any]) -> dict[str, Any]:
    """批量删除蓝图记录。"""
    _ensure_tables()
    ids = _extract_ids(payload, "blueprint_ids", "ids")
    if not ids:
        raise HTTPException(status_code=400, detail=text("blueprint_ids 不能为空", "blueprint_ids cannot be empty"))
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
        raise HTTPException(
            status_code=400, detail=text("请指定有效的 target_hangar_id", "Please specify a valid target_hangar_id")
        ) from exc
    if not ids:
        raise HTTPException(status_code=400, detail=text("blueprint_ids 不能为空", "blueprint_ids cannot be empty"))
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
        raise HTTPException(status_code=400, detail=text("blueprint_ids 不能为空", "blueprint_ids cannot be empty"))
    updates: dict[str, Any] = {}
    if "me_level" in payload and payload["me_level"] is not None:
        updates["me_level"] = max(0, min(10, int(payload["me_level"])))
    if "te_level" in payload and payload["te_level"] is not None:
        updates["te_level"] = max(0, min(20, int(payload["te_level"])))
    if "runs" in payload and payload["runs"] is not None:
        runs_val = int(payload["runs"])
        if runs_val < 0:
            raise HTTPException(status_code=400, detail=text("流程数不能为负数", "Run count cannot be negative"))
        updates["runs"] = runs_val
    if "cost_per_run" in payload and payload["cost_per_run"] is not None:
        updates["cost_per_run"] = max(0.0, float(payload["cost_per_run"]))
    if not updates:
        raise HTTPException(
            status_code=400, detail=text("请至少提供一个可更新字段", "Please provide at least one updatable field")
        )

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
        raise HTTPException(status_code=400, detail=text("blueprint_ids 不能为空", "blueprint_ids cannot be empty"))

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


@router.post("/blueprints/add-to-plan")
def add_blueprints_to_plan(payload: dict[str, Any]) -> dict[str, Any]:
    """多选蓝图按 (blueprint_type_id, is_bpo, me_level, te_level, per_runs) 分组合并并行数批量入制造规划。"""
    _ensure_tables()
    ids = _extract_ids(payload, "blueprint_ids", "ids")
    if not ids:
        raise HTTPException(status_code=400, detail=text("blueprint_ids 不能为空", "blueprint_ids cannot be empty"))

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
        raise HTTPException(status_code=404, detail=text("未找到指定蓝图记录", "No matching blueprint record found"))

    unique_bp_ids = list(dict.fromkeys(int(r["blueprint_type_id"]) for r in rows))
    product_info = inventory_manager.get_blueprint_product_info_batch(unique_bp_ids)
    max_limit_map: dict[int, int] = {}
    if unique_bp_ids:
        ph = ",".join("?" for _ in unique_bp_ids)
        with db.connect("bp") as bp_conn:
            bp_columns = {str(r[1]) for r in bp_conn.execute("PRAGMA table_info(blueprint_activities)")}
            limit_expr = "max_production_limit" if "max_production_limit" in bp_columns else "0"
            for bpid_r, limit_r in bp_conn.execute(
                f"SELECT blueprint_type_id, {limit_expr} FROM blueprint_activities "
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
        raise HTTPException(
            status_code=400,
            detail=text(
                "所选蓝图无产物信息，无法加入制造规划",
                "The selected blueprints have no product information and cannot be added to a manufacturing plan",
            ),
        )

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
    deposit_hangar_id = inventory_manager.get_default_finished_hangar_id()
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


@router.post("/blueprints/import/preview")
@router.post("/blueprints/import-preview", include_in_schema=False)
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
    lang = name_resolver.current_item_language()
    bp_ids = [int(key[0]) for key in set(clip_groups) | set(existing_groups)]
    with get_container().db.connect("ref") as ref_conn:
        resolved_names = name_resolver.resolve_blueprint_display_names_batch(ref_conn, bp_ids, language=lang)
    for key in sorted(set(clip_groups) | set(existing_groups)):
        bpid = int(key[0])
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
        resolved = resolved_names.get(bpid, "")
        display_name = resolved if resolved and resolved != str(bpid) else names.get(bpid, f"ID:{bpid}")
        if lang != "en-US":
            display_name = name_resolver.normalize_blueprint_zh_name(display_name)
        items.append(
            {
                "blueprint_type_id": bpid,
                "type_id": bpid,
                "name": display_name,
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
@router.post("/blueprints/import-apply", include_in_schema=False)
def apply_blueprint_import(payload: dict[str, Any]) -> dict[str, Any]:
    """正式复用 ui_data_service.apply_blueprint_diff 应用蓝图差异并返回 changes 明细。"""
    _ensure_tables()
    hangar_id = int(payload.get("hangar_id") or 1)
    mode = _normalize_import_mode(payload.get("mode"), default="full")
    raw_items = payload.get("items") or []
    if not isinstance(raw_items, list):
        raise HTTPException(status_code=400, detail=text("items 必须为数组", "items must be an array"))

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
