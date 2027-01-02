"""机库配置路由。"""

from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, HTTPException

from services.industry.hangar_industry_config import (
    FACILITY_TYPE_LABELS,
    STRUCTURE_BASE,
    get_rig_catalog,
    parse_rigs,
    resolve_hangar_industry_config,
    validate_rig_set,
)
from services.infra import user_settings
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_HANGAR_CONFIG_CHANGED, get_event_bus
from services.storage import hangar_service, inventory_manager

from .._i18n_text import is_english
from .._i18n_text import text as t
from .common import _DEFAULT_HANGAR_KEY_MAP

router = APIRouter()

_FACILITY_LABELS_EN = {
    "npc": "NPC station",
    "raitaru": "Raitaru (Medium)",
    "azbel": "Azbel (Large)",
    "sotiyo": "Sotiyo (XL)",
    "athanor": "Athanor (Refinery/Medium)",
    "tatara": "Tatara (Refinery/Large)",
}


@router.get("/hangars/rig-catalog")
def get_hangar_rig_catalog(facility_type: str = "raitaru") -> dict[str, Any]:
    """返回设施本体加成说明及指定设施类型可装配的结构改装件分类目录。"""
    ft = (facility_type or "npc").strip()
    if ft not in STRUCTURE_BASE:
        raise HTTPException(status_code=400, detail=t(f"未知设施类型: {ft}", f"Unknown facility type: {ft}"))
    facilities = [
        {
            "key": k,
            "label": _FACILITY_LABELS_EN.get(k, k) if is_english() else FACILITY_TYPE_LABELS.get(k, k),
            "mat": float(v["mat"]),
            "cost": float(v["cost"]),
            "time": float(v["time"]),
            "reaction_time": float(v.get("reaction_time", v["time"])),
            "rig_size": v["rig_size"],
        }
        for k, v in STRUCTURE_BASE.items()
    ]
    items = get_rig_catalog(ft)
    grouped: dict[str, dict[str, Any]] = {}
    for item in items:
        cat_key = str(item["category_key"])
        bucket = grouped.setdefault(
            cat_key,
            {
                "category_key": cat_key,
                "category_label": str(item["category_label"]),
                "items": [],
            },
        )
        bucket["items"].append(item)
    return {
        "facility_type": ft,
        "rig_size": STRUCTURE_BASE[ft]["rig_size"],
        "facilities": facilities,
        "categories": list(grouped.values()),
        "items": items,
    }


@router.get("/hangars")
def list_hangars() -> dict[str, Any]:
    """返回全部机库列表（附带 `system_name`）及四类默认机库 ID。"""
    from services.infra.name_resolver import resolve_system_display_names_batch

    raw_hangars = inventory_manager.get_hangars() if hasattr(inventory_manager, "get_hangars") else []
    sids = [int(h["solar_system_id"]) for h in raw_hangars if h.get("solar_system_id")]
    sys_names = resolve_system_display_names_batch(sids) if sids else {}
    bindings = hangar_service.get_all_hangar_esi_bindings()
    hangars: list[dict[str, Any]] = []
    for h in raw_hangars:
        item = dict(h)
        sid = item.get("solar_system_id")
        item["system_name"] = sys_names.get(int(sid), "") if sid else ""
        item["esi_binding"] = bindings.get(str(int(item["id"])), {"mode": "manual"})
        hangars.append(item)
    settings = user_settings.load_settings()
    defaults = {
        "research": settings.get("default_research_hangar_id"),
        "mat": settings.get("default_mat_hangar_id"),
        "output": settings.get("default_deposit_hangar_id"),
        "trade": settings.get("default_trade_hangar_id"),
    }
    return {"hangars": hangars, "defaults": defaults}


def _parse_facility_tax(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise HTTPException(
            status_code=400, detail=t("facility_tax 必须为有限数值", "facility_tax must be a finite number")
        )
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=t("facility_tax 必须为有限数值", "facility_tax must be a finite number")
        ) from exc
    if not math.isfinite(val) or val < 0.0 or val > 100.0:
        raise HTTPException(
            status_code=400,
            detail=t("facility_tax 必须在 0 到 100 之间", "facility_tax must be between 0 and 100"),
        )
    return val


def _parse_strict_int(raw: Any, field: str) -> int:
    if isinstance(raw, bool):
        raise HTTPException(status_code=400, detail=t(f"{field} 必须为整数", f"{field} must be an integer"))
    try:
        return int(raw)
    except (TypeError, ValueError, OverflowError) as exc:
        raise HTTPException(status_code=400, detail=t(f"{field} 必须为整数", f"{field} must be an integer")) from exc


@router.post("/hangars")
def create_hangar(payload: dict[str, Any]) -> dict[str, Any]:
    """新增机库（可选持久化 facility_tax / facility_type / rigs）并发布机库变更事件。"""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail=t("机库名称不能为空", "Hangar name cannot be empty"))
    has_config = any(k in payload for k in ("facility_tax", "facility_type", "rigs"))
    tax_val: float | None = None
    facility_type = "npc"
    rigs: list[int] = []
    if has_config:
        tax_val = _parse_facility_tax(payload.get("facility_tax"))
        facility_type = str(payload["facility_type"]).strip() if payload.get("facility_type") else "npc"
        raw_rigs = payload.get("rigs")
        try:
            rigs = [int(r) for r in raw_rigs if not isinstance(r, bool)] if isinstance(raw_rigs, list) else []
            if isinstance(raw_rigs, list) and any(isinstance(r, bool) for r in raw_rigs):
                raise ValueError("bool")
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=400, detail=t("rigs 必须为整数列表", "rigs must be a list of integers")
            ) from exc
        problems = validate_rig_set(rigs, facility_type)
        if problems:
            raise HTTPException(status_code=400, detail="；".join(problems))
    hangar_id = inventory_manager.create_hangar(
        name,
        solar_system_id=payload.get("system_id") if "system_id" in payload else payload.get("solar_system_id"),
    )
    if hangar_id <= 0:
        raise HTTPException(
            status_code=400,
            detail=t("创建机库失败（名称可能已存在）", "Failed to create hangar (the name may already exist)"),
        )
    if has_config:
        inventory_manager.update_hangar_config(hangar_id, facility_type, tax_val, rigs)
    if "esi_binding" in payload:
        try:
            hangar_service.save_hangar_esi_binding(hangar_id, payload.get("esi_binding"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {"hangar_id": hangar_id})
    return {"ok": True, "id": hangar_id}


@router.patch("/hangars/{hangar_id}")
def update_hangar(hangar_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """修改机库名称、星系、设施类型、设施税及改装件（经 validate_rig_set 校验）并返回加成汇总。"""
    hangars = inventory_manager.get_hangars()
    current = next((h for h in hangars if int(h["id"]) == hangar_id), None)
    if current is None:
        raise HTTPException(status_code=404, detail=t(f"机库不存在: {hangar_id}", f"Hangar not found: {hangar_id}"))

    if "name" in payload:
        new_name = str(payload.get("name") or "").strip()
        if not new_name:
            raise HTTPException(status_code=400, detail=t("机库名称不能为空", "Hangar name cannot be empty"))
        try:
            inventory_manager.rename_hangar(hangar_id, new_name)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=t(f"重命名失败（名称可能已存在）: {exc}", f"Rename failed (the name may already exist): {exc}"),
            ) from exc

    next_system_id = current.get("solar_system_id")
    if "solar_system_id" in payload or "system_id" in payload:
        raw_sys = payload["solar_system_id"] if "solar_system_id" in payload else payload["system_id"]
        if raw_sys is None or raw_sys == "":
            next_system_id = None
        else:
            next_system_id = _parse_strict_int(raw_sys, "solar_system_id")
        inventory_manager.update_hangar_system(hangar_id, next_system_id)

    next_ft = str(current.get("facility_type") or "npc")
    if "facility_type" in payload:
        raw_ft = payload.get("facility_type")
        next_ft = str(raw_ft).strip() if raw_ft else "npc"
        if next_ft not in STRUCTURE_BASE:
            raise HTTPException(
                status_code=400,
                detail=t(f"未知设施类型: {next_ft}", f"Unknown facility type: {next_ft}"),
            )

    next_tax = current.get("facility_tax")
    if "facility_tax" in payload:
        next_tax = _parse_facility_tax(payload.get("facility_tax"))

    next_rigs = parse_rigs(current.get("rigs"))
    if "rigs" in payload:
        raw_rigs = payload.get("rigs")
        if raw_rigs is None:
            next_rigs = []
        elif isinstance(raw_rigs, list):
            if any(isinstance(r, bool) for r in raw_rigs):
                raise HTTPException(
                    status_code=400, detail=t("rigs 必须为整数数组", "rigs must be an array of integers")
                )
            try:
                next_rigs = [int(r) for r in raw_rigs]
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(
                    status_code=400, detail=t("rigs 必须为整数数组", "rigs must be an array of integers")
                ) from exc
        else:
            raise HTTPException(status_code=400, detail=t("rigs 必须为整数数组", "rigs must be an array of integers"))

    if any(k in payload for k in ("facility_type", "facility_tax", "rigs")):
        problems = validate_rig_set(next_rigs, next_ft)
        if problems:
            raise HTTPException(status_code=400, detail="；".join(problems))
        inventory_manager.update_hangar_config(hangar_id, next_ft, next_tax, next_rigs)

    if "esi_binding" in payload:
        try:
            saved_binding = hangar_service.save_hangar_esi_binding(hangar_id, payload.get("esi_binding"))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        saved_binding = hangar_service.get_hangar_esi_binding(hangar_id)

    updated = next((h for h in inventory_manager.get_hangars() if int(h["id"]) == hangar_id), None)
    if updated is not None:
        updated = {**updated, "esi_binding": saved_binding}

    synced_location_hangar_ids: list[int] = []
    has_facility_change = any(
        k in payload for k in ("facility_type", "facility_tax", "rigs", "solar_system_id", "system_id")
    )
    sync_same_loc = bool(payload.get("sync_same_location", True))
    bound_loc_id = int(saved_binding.get("location_id") or 0) if isinstance(saved_binding, dict) else 0
    if has_facility_change and sync_same_loc and bound_loc_id > 0:
        sync_res = hangar_service.save_location_profile_and_sync_hangars(
            bound_loc_id,
            location_name=str(saved_binding.get("location_name") or ""),
            solar_system_id=int(next_system_id) if next_system_id is not None else None,
            facility_type=next_ft,
            facility_tax=next_tax,
            rigs=next_rigs,
        )
        synced_location_hangar_ids = list(sync_res.get("synced_hangar_ids") or [])

    resolved = resolve_hangar_industry_config(hangar_id, system_id=next_system_id)
    get_event_bus().publish(
        EVENT_HANGAR_CONFIG_CHANGED,
        {"hangar_id": hangar_id, "synced_location_hangar_ids": synced_location_hangar_ids},
    )
    return {
        "ok": True,
        "id": hangar_id,
        "hangar": updated,
        "bonuses": resolved,
        "esi_binding": saved_binding,
        "synced_location_hangar_ids": synced_location_hangar_ids,
    }


@router.post("/hangars/provision-from-esi")
def provision_hangars_from_esi(payload: dict[str, Any]) -> dict[str, Any]:
    """从 ESI 发现结果一键批量创建分部机库，或将已有手工老机库无损迁移绑定到真实分部。"""
    scope = str(payload.get("scope") or "corp").strip().lower()
    if scope not in ("personal", "corp"):
        raise HTTPException(
            status_code=400, detail=t("scope 必须为 personal 或 corp", "scope must be personal or corp")
        )
    char_id = int(payload["char_id"]) if payload.get("char_id") not in (None, "", 0) else None
    corp_id = int(payload["corp_id"]) if payload.get("corp_id") not in (None, "", 0) else None
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise HTTPException(status_code=400, detail=t("items 不能为空", "items cannot be empty"))

    existing_hangars = inventory_manager.get_hangars()
    existing_hangar_ids = {int(h["id"]) for h in existing_hangars if h.get("id") is not None}
    existing_names = {str(h.get("name") or "").strip().lower() for h in existing_hangars}
    existing_bindings = hangar_service.get_all_hangar_esi_bindings()

    def _find_existing_by_source(target_binding: dict[str, Any]) -> int | None:
        target_key = hangar_service._binding_source_key(target_binding)
        if target_key is None:
            return None
        for hid_str, b in existing_bindings.items():
            if hangar_service._binding_source_key(b) == target_key:
                return int(hid_str)
        return None

    def _unique_name(base: str) -> str:
        clean = base.strip() or "ESI Hangar"
        if clean.lower() not in existing_names:
            existing_names.add(clean.lower())
            return clean
        idx = 2
        while f"{clean} #{idx}".lower() in existing_names:
            idx += 1
        out = f"{clean} #{idx}"
        existing_names.add(out.lower())
        return out

    created: list[dict[str, Any]] = []
    migrated: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    errors: list[str] = []

    for raw in items:
        if not isinstance(raw, dict):
            continue
        loc_id = int(raw.get("location_id") or 0)
        loc_name = str(raw.get("location_name") or "").strip()
        sys_id = int(raw["solar_system_id"]) if raw.get("solar_system_id") not in (None, "", 0) else None
        flag = str(raw.get("location_flag") or ("CorpSAG1" if scope == "corp" else "Hangar")).strip()
        div_label = str(raw.get("division_label") or flag).strip()
        desired_name = str(raw.get("hangar_name") or f"{loc_name} · {div_label}").strip()
        migrate_hid = int(raw["migrate_hangar_id"]) if raw.get("migrate_hangar_id") not in (None, "", 0) else 0

        if loc_id <= 0:
            errors.append(f"{desired_name}: 缺少有效的 location_id")
            continue

        binding_obj: dict[str, Any] = {
            "mode": scope,
            "char_id": char_id,
            "corporation_id": corp_id if scope == "corp" else None,
            "location_id": loc_id,
            "location_name": loc_name,
            "location_flag": flag,
            "division": flag if scope == "corp" else None,
            "division_label": div_label if scope == "corp" else None,
        }
        profile = hangar_service.get_location_profile(loc_id)

        try:
            if migrate_hid > 0:
                if migrate_hid not in existing_hangar_ids:
                    errors.append(f"{desired_name}: 目标迁移机库 #{migrate_hid} 不存在")
                    continue
                if sys_id is not None:
                    inventory_manager.update_hangar_system(migrate_hid, sys_id)
                hangar_service.save_hangar_esi_binding(migrate_hid, binding_obj)
                if profile is not None:
                    inventory_manager.update_hangar_config(
                        migrate_hid,
                        str(profile.get("facility_type") or "npc"),
                        profile.get("facility_tax"),
                        list(profile.get("rigs") or []),
                    )
                existing_bindings[str(migrate_hid)] = binding_obj
                migrated.append({"hangar_id": migrate_hid, "location_id": loc_id, "location_flag": flag})
                continue

            dup_hid = _find_existing_by_source(binding_obj)
            if dup_hid is not None:
                skipped.append({"hangar_id": dup_hid, "location_id": loc_id, "location_flag": flag, "reason": "exists"})
                continue

            name = _unique_name(desired_name)
            new_hid = inventory_manager.create_hangar(name, solar_system_id=sys_id)
            if new_hid <= 0:
                errors.append(f"{name}: 创建机库失败")
                continue
            hangar_service.save_hangar_esi_binding(new_hid, binding_obj)
            if profile is not None:
                inventory_manager.update_hangar_config(
                    new_hid,
                    str(profile.get("facility_type") or "npc"),
                    profile.get("facility_tax"),
                    list(profile.get("rigs") or []),
                )
            existing_bindings[str(new_hid)] = binding_obj
            created.append({"hangar_id": new_hid, "name": name, "location_id": loc_id, "location_flag": flag})
        except ValueError as exc:
            errors.append(f"{desired_name}: {exc}")

    if created or migrated:
        get_event_bus().publish(
            EVENT_HANGAR_CONFIG_CHANGED,
            {"action": "provision_from_esi", "created": len(created), "migrated": len(migrated)},
        )
    return {
        "ok": len(errors) == 0 or bool(created or migrated),
        "created": created,
        "migrated": migrated,
        "skipped": skipped,
        "errors": errors,
    }


@router.get("/hangars/{hangar_id}/references")
def get_hangar_references(hangar_id: int) -> dict[str, Any]:
    """查询指定机库被哪些默认配置、生产计划、库存与蓝图引用。"""
    hangars = inventory_manager.get_hangars()
    if not any(int(h["id"]) == hangar_id for h in hangars):
        raise HTTPException(status_code=404, detail=t(f"机库不存在: {hangar_id}", f"Hangar not found: {hangar_id}"))

    refs = inventory_manager.hangar_references(hangar_id)
    settings = user_settings.load_settings()
    default_keys = [
        alias
        for alias, setting_key in _DEFAULT_HANGAR_KEY_MAP.items()
        if settings.get(setting_key) is not None and int(settings[setting_key]) == hangar_id
    ]
    with get_db().connect("user") as conn:
        mat_plans = int(
            conn.execute("SELECT COUNT(*) FROM production_plans WHERE mat_hangar_id = ?", (hangar_id,)).fetchone()[0]
        )
        dep_plans = int(
            conn.execute("SELECT COUNT(*) FROM production_plans WHERE deposit_hangar_id = ?", (hangar_id,)).fetchone()[
                0
            ]
        )
        inv_count = int(
            conn.execute("SELECT COUNT(*) FROM inventory_items WHERE hangar_id = ?", (hangar_id,)).fetchone()[0]
        )
        bp_count = int(
            conn.execute("SELECT COUNT(*) FROM user_blueprints WHERE hangar_id = ?", (hangar_id,)).fetchone()[0]
        )
    return {
        "ok": True,
        "hangar_id": hangar_id,
        "references": refs,
        "detail": {
            "default_keys": default_keys,
            "mat_plan_count": mat_plans,
            "deposit_plan_count": dep_plans,
            "inventory_count": inv_count,
            "blueprint_count": bp_count,
        },
    }


@router.delete("/hangars/{hangar_id}")
def delete_hangar(hangar_id: int, repoint_to: int | None = None) -> dict[str, Any]:
    """删除指定机库；传 repoint_to 时先将引用改指到目标机库再删除并发布变更事件。"""
    if repoint_to is not None:
        if repoint_to == hangar_id:
            raise HTTPException(
                status_code=400,
                detail=t("repoint_to 不能指向待删除机库自身", "repoint_to cannot point to the hangar being deleted"),
            )
        hangars = inventory_manager.get_hangars()
        if not any(int(h["id"]) == repoint_to for h in hangars):
            raise HTTPException(
                status_code=400,
                detail=t(f"目标机库不存在: {repoint_to}", f"Target hangar not found: {repoint_to}"),
            )
    inventory_manager.delete_hangar(hangar_id, repoint_to=repoint_to)
    get_event_bus().publish(
        EVENT_HANGAR_CONFIG_CHANGED, {"hangar_id": hangar_id, "deleted": True, "repoint_to": repoint_to}
    )
    return {"ok": True, "id": hangar_id, "repoint_to": repoint_to}


@router.put("/hangars/defaults")
def set_default_hangars(payload: dict[str, Any]) -> dict[str, Any]:
    """更新四类默认机库配置。"""
    for k, setting_key in _DEFAULT_HANGAR_KEY_MAP.items():
        if k in payload:
            val = payload[k]
            user_settings.set_default_hangar_id(setting_key, _parse_strict_int(val, k) if val is not None else None)
    get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {"defaults": True})
    return {"ok": True}
