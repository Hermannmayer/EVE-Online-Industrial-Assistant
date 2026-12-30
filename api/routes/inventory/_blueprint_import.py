"""蓝图剪贴板导入预览与差异应用逻辑（自 api/routes/inventory/blueprints.py 拆分）。"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from core.container import get_container
from domain.blueprint_sync import group_key
from services.infra import name_resolver, ui_data_service
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, get_event_bus
from services.storage import inventory_manager

from .._i18n_text import text
from .schemas import (
    _bp_default_checked,
    _bp_runs_differ,
    _build_blueprint_changes,
    _ensure_tables,
    _get_occupied_bp_ids,
    _get_running_occupied_bp_ids,
    _normalize_import_mode,
    _snapshot_blueprints,
)


def preview_blueprint_import_impl(payload: dict[str, Any]) -> dict[str, Any]:
    """正式蓝图剪贴板解析（兼容 5 列 Tab、过滤材料行、full 默认待删与占用标记）。"""
    _ensure_tables()
    raw_text = str(payload.get("text") or "").strip()
    hangar_id = int(payload.get("hangar_id") or 1)
    mode = _normalize_import_mode(payload.get("mode"), default="full")
    if not raw_text:
        return {
            "hangar_id": hangar_id,
            "mode": mode,
            "items": [],
            "filtered_materials": 0,
            "unresolved_count": 0,
            "unmatched": [],
        }

    parsed, filtered_materials, unresolved_count = ui_data_service.parse_blueprint_clipboard_text(
        raw_text, db=get_container().db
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


def apply_blueprint_import_impl(payload: dict[str, Any]) -> dict[str, Any]:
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


__all__ = ["apply_blueprint_import_impl", "preview_blueprint_import_impl"]
