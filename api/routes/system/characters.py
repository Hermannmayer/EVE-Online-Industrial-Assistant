"""角色配置路由。"""

from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, HTTPException

from core.char_settings_common import (
    SKILL_CATEGORIES,
    calc_broker_fee,
    calc_max_orders,
    calc_relist_discount,
    calc_sales_tax,
)
from core.char_settings_common import (
    TRADE_HUBS as CHAR_TRADE_HUBS,
)
from core.logger import log
from services.esi import char_config_resolver, esi_oauth_service
from services.esi.implant_loader import load_implants
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_CHAR_CONFIG_CHANGED, EVENT_PLANS_CHANGED, get_event_bus

from .._i18n_text import text as t
from .common import _CHAR_CONFIG_LOCK, _REFINING_BASE_SKILLS, _implant_slot_titles

router = APIRouter()


def _make_default_character() -> dict[str, Any]:
    return {
        "skills": {},
        "implants": [None, None, None],
        "market": {hub_key: {"faction_standing": 5.0, "corp_standing": 5.0} for hub_key, *_ in CHAR_TRADE_HUBS},
    }


def _collect_esi_meta(characters: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """合并 char_config 内已记录的 ESI 元信息与 `esi_tokens` 表绑定记录。"""
    tokens_by_name: dict[str, dict[str, Any]] = {}
    tokens_by_id: dict[int, dict[str, Any]] = {}
    try:
        for row in esi_oauth_service.list_token_rows():
            cid = int(row.get("character_id") or 0)
            cname = str(row.get("character_name") or "").strip()
            if cid > 0:
                tokens_by_id[cid] = row
            if cname:
                tokens_by_name[cname] = row
    except Exception:
        # 单元测试或无 user.db 时降级为空映射，仅使用 char_config 内字段
        log.debug("读取 esi_tokens 元信息失败，降级使用 char_config", exc_info=True)
        tokens_by_id = {}
        tokens_by_name = {}

    meta: dict[str, dict[str, Any]] = {}
    for display_name, entry in characters.items():
        if not isinstance(entry, dict):
            continue
        raw_cid = entry.get("esi_character_id")
        cid = int(raw_cid) if isinstance(raw_cid, int | float) and int(raw_cid) > 0 else 0
        esi_name = str(entry.get("esi_name") or "").strip()
        if cid and cid in tokens_by_id:
            token_name = str(tokens_by_id[cid].get("character_name") or "").strip()
            if token_name and not esi_name:
                esi_name = token_name
        elif display_name in tokens_by_name:
            t_row = tokens_by_name[display_name]
            cid = cid or int(t_row.get("character_id") or 0)
            if not esi_name:
                esi_name = str(t_row.get("character_name") or "").strip()
        if cid or esi_name:
            info: dict[str, Any] = {}
            if cid:
                info["esi_character_id"] = cid
            if esi_name:
                info["esi_name"] = esi_name
            meta[display_name] = info
    return meta


def _collect_orphan_characters(characters: dict[str, Any]) -> dict[str, int]:
    """扫描 `production_plans.char_name` 中存在、但 `char_config.json` 缺失的角色及产线数。"""
    try:
        rows = get_db().query_all(
            "user",
            "SELECT TRIM(char_name) AS name, COUNT(*) AS cnt "
            "FROM production_plans "
            "WHERE TRIM(COALESCE(char_name, '')) <> '' "
            "GROUP BY TRIM(char_name)",
        )
    except Exception:
        return {}
    orphans: dict[str, int] = {}
    for r in rows:
        name = str(r["name"] or "").strip()
        if name and name not in characters:
            orphans[name] = int(r["cnt"] or 0)
    return orphans


def _cascade_rename_plans(old_name: str, new_name: str) -> int:
    """级联更新 `production_plans.char_name`，返回受影响行数。"""
    with get_db().connect("user") as conn:
        cur = conn.execute(
            "UPDATE production_plans SET char_name = ? WHERE TRIM(char_name) = ?",
            (new_name, old_name),
        )
        conn.commit()
        return int(cur.rowcount or 0)


@router.get("/characters/schema")
def get_characters_schema() -> dict[str, Any]:
    """导出人物设置完整 Schema：技能分类、中文技能名、25 矿石专精、A/B/C 增效体目录与 4 大交易中心。"""
    categories = [
        {"name": cat_name, "icon": icon_key, "skills": list(skills)} for cat_name, icon_key, skills in SKILL_CATEGORIES
    ]
    all_skills = list(dict.fromkeys(s for _c, _i, skills in SKILL_CATEGORIES for s in skills))
    ore_specs: list[str] = []
    for cat_name, _icon_key, skills in SKILL_CATEGORIES:
        if cat_name == "精炼":
            ore_specs = [s for s in skills if s not in _REFINING_BASE_SKILLS]
            break

    implants = load_implants()
    slots: list[dict[str, Any]] = []
    for slot_key in ("A", "B", "C"):
        slot_items = [
            {
                "type_id": int(imp["type_id"]),
                "zh_name": str(imp["zh_name"]),
                "en_name": str(imp["en_name"]),
                "bonus_desc": str(imp.get("bonus_desc") or ""),
                "slot": str(imp.get("slot") or "C"),
            }
            for imp in implants
            if str(imp.get("slot") or "C") == slot_key
        ]
        slots.append(
            {
                "key": slot_key,
                "title": _implant_slot_titles()[slot_key],
                "items": slot_items,
            }
        )

    hubs = [
        {
            "key": hub_key,
            "name": hub_name,
            "faction": faction_name,
            "corp": corp_name,
        }
        for hub_key, hub_name, faction_name, corp_name in CHAR_TRADE_HUBS
    ]
    return {
        "skill_categories": categories,
        "all_skills": all_skills,
        "ore_specializations": ore_specs,
        "implant_slots": slots,
        "trade_hubs": hubs,
    }


def _parse_standing_value(raw: Any, field_name: str, default: float = 5.0) -> float:
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise HTTPException(
            status_code=400, detail=t(f"{field_name} 必须为有限数值", f"{field_name} must be a finite number")
        )
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail=t(f"{field_name} 必须为有限数值", f"{field_name} must be a finite number")
        ) from exc
    if not math.isfinite(val) or val < -10.0 or val > 10.0:
        raise HTTPException(
            status_code=400,
            detail=t(f"{field_name} 必须在 -10 到 10 之间", f"{field_name} must be between -10 and 10"),
        )
    return val


@router.post("/characters/calc-market")
def calc_character_market(payload: dict[str, Any]) -> dict[str, Any]:
    """根据传入技能字典与各中心声望，复用 core.char_settings_common 实时计算交易费率。"""
    raw_skills = payload.get("skills")
    skills: dict[str, int] = {}
    if isinstance(raw_skills, dict):
        for sk_name, sk_val in raw_skills.items():
            if isinstance(sk_val, bool):
                raise HTTPException(
                    status_code=400, detail=t("skills 等级必须为整数", "skills levels must be integers")
                )
            try:
                lvl = int(sk_val or 0)
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(
                    status_code=400, detail=t("skills 等级必须为整数", "skills levels must be integers")
                ) from exc
            skills[str(sk_name)] = max(0, min(5, lvl))
    raw_standings = payload.get("standings")
    standings: dict[str, Any] = raw_standings if isinstance(raw_standings, dict) else {}

    sales_tax = calc_sales_tax(skills)
    relist_discount = calc_relist_discount(skills)
    max_orders = calc_max_orders(skills)
    hub_results: list[dict[str, Any]] = []
    for hub_key, hub_name, faction_name, corp_name in CHAR_TRADE_HUBS:
        raw_entry = standings.get(hub_key)
        entry: dict[str, Any] = raw_entry if isinstance(raw_entry, dict) else {}
        faction_s = _parse_standing_value(entry.get("faction_standing"), "faction_standing", 5.0)
        corp_s = _parse_standing_value(entry.get("corp_standing"), "corp_standing", 5.0)
        broker_fee = calc_broker_fee(skills, faction_s, corp_s)
        hub_results.append(
            {
                "key": hub_key,
                "name": hub_name,
                "faction": faction_name,
                "corp": corp_name,
                "faction_standing": faction_s,
                "corp_standing": corp_s,
                "broker_fee": broker_fee,
                "sales_tax": sales_tax,
                "relist_discount": relist_discount,
                "max_orders": max_orders,
            }
        )
    return {
        "sales_tax": sales_tax,
        "relist_discount": relist_discount,
        "max_orders": max_orders,
        "hubs": hub_results,
    }


@router.get("/characters/skillqueue")
def get_characters_skillqueue(character_id: int | None = None) -> dict[str, Any]:
    """拉取全部（或指定）已授权 ESI 角色的当前技能训练队列摘要。"""
    if character_id is not None and int(character_id) > 0:
        res = esi_oauth_service.fetch_character_skillqueue(int(character_id))
        return {"ok": bool(res.get("ok")), "items": [res]}

    tokens = esi_oauth_service.list_token_rows()
    if not tokens:
        return {"ok": True, "items": []}

    items: list[dict[str, Any]] = []
    for row in tokens:
        cid = int(row.get("character_id") or 0)
        if cid <= 0:
            continue
        res = esi_oauth_service.fetch_character_skillqueue(cid)
        items.append(res)
    return {"ok": True, "items": items}


@router.get("/characters")
def get_characters() -> dict[str, Any]:
    """返回全部角色配置、ESI 原名元信息与产线孤立角色统计。"""
    data = char_config_resolver.load_all_data()
    raw_chars = data.get("characters")
    characters = raw_chars if isinstance(raw_chars, dict) else {}
    orphans = _collect_orphan_characters(characters)
    return {
        "names": list(characters.keys()),
        "data": data,
        "esi_meta": _collect_esi_meta(characters),
        "orphan_names": list(orphans.keys()),
        "orphan_counts": orphans,
    }


@router.post("/characters/rename")
def rename_character(payload: dict[str, Any]) -> dict[str, Any]:
    """受控级联重命名角色：允许修改软件内显示名，保留 `esi_name` / `esi_character_id` 并同步更新产线表。"""
    old_name = str(payload.get("old_name") or "").strip()
    new_name = str(payload.get("new_name") or "").strip()
    if not old_name or not new_name:
        raise HTTPException(
            status_code=400, detail=t("原角色名与新角色名均不能为空", "Both old_name and new_name are required")
        )
    if old_name == new_name:
        raise HTTPException(status_code=400, detail=t("新角色名与原名相同", "New name must differ from old name"))

    with _CHAR_CONFIG_LOCK:
        data = dict(char_config_resolver.load_all_data() or {})
        raw_chars = data.get("characters")
        if not isinstance(raw_chars, dict) or old_name not in raw_chars:
            raise HTTPException(
                status_code=404, detail=t(f"角色「{old_name}」不存在", f'Character "{old_name}" not found')
            )
        if new_name in raw_chars:
            raise HTTPException(
                status_code=409, detail=t(f"角色「{new_name}」已存在", f'Character "{new_name}" already exists')
            )

        esi_meta = _collect_esi_meta(raw_chars)
        next_chars: dict[str, Any] = {}
        for k, v in raw_chars.items():
            if k == old_name:
                entry = dict(v) if isinstance(v, dict) else _make_default_character()
                meta = esi_meta.get(old_name)
                if meta:
                    if meta.get("esi_character_id") and not entry.get("esi_character_id"):
                        entry["esi_character_id"] = int(meta["esi_character_id"])
                    if meta.get("esi_name") and not entry.get("esi_name"):
                        entry["esi_name"] = str(meta["esi_name"])
                next_chars[new_name] = entry
            else:
                next_chars[k] = v

        data["characters"] = next_chars
        if data.get("current") == old_name:
            data["current"] = new_name
        char_config_resolver.save_all_data(data)

    updated_plans = _cascade_rename_plans(old_name, new_name)
    bus = get_event_bus()
    bus.publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "rename", "old_name": old_name, "new_name": new_name})
    if updated_plans > 0:
        bus.publish(EVENT_PLANS_CHANGED, {"source": "char_rename", "count": updated_plans})

    orphans = _collect_orphan_characters(next_chars)
    return {
        "ok": True,
        "old_name": old_name,
        "new_name": new_name,
        "updated_plans": updated_plans,
        "names": list(next_chars.keys()),
        "data": data,
        "esi_meta": _collect_esi_meta(next_chars),
        "orphan_names": list(orphans.keys()),
        "orphan_counts": orphans,
    }


@router.post("/characters/adopt-orphan")
def adopt_orphan_character(payload: dict[str, Any]) -> dict[str, Any]:
    """恢复产线孤立角色到 `char_config.json`，或将指定误改名角色合并回原孤立角色名。"""
    orphan_name = str(payload.get("orphan_name") or "").strip()
    merge_from = str(payload.get("merge_from") or "").strip() or None
    if not orphan_name:
        raise HTTPException(status_code=400, detail=t("孤立角色名不能为空", "orphan_name is required"))

    with _CHAR_CONFIG_LOCK:
        data = dict(char_config_resolver.load_all_data() or {})
        raw_chars = dict(data.get("characters") or {}) if isinstance(data.get("characters"), dict) else {}
        if orphan_name in raw_chars:
            raise HTTPException(
                status_code=409, detail=t(f"角色「{orphan_name}」已存在", f'Character "{orphan_name}" already exists')
            )

        updated_plans = 0
        if merge_from:
            if merge_from not in raw_chars:
                raise HTTPException(
                    status_code=404,
                    detail=t(f"待合并角色「{merge_from}」不存在", f'Character "{merge_from}" not found'),
                )
            esi_meta = _collect_esi_meta(raw_chars)
            next_chars: dict[str, Any] = {}
            for k, v in raw_chars.items():
                if k == merge_from:
                    entry = dict(v) if isinstance(v, dict) else _make_default_character()
                    meta = esi_meta.get(merge_from)
                    if meta:
                        if meta.get("esi_character_id") and not entry.get("esi_character_id"):
                            entry["esi_character_id"] = int(meta["esi_character_id"])
                        if meta.get("esi_name") and not entry.get("esi_name"):
                            entry["esi_name"] = str(meta["esi_name"])
                    next_chars[orphan_name] = entry
                else:
                    next_chars[k] = v
            raw_chars = next_chars
            if data.get("current") == merge_from:
                data["current"] = orphan_name
            updated_plans = _cascade_rename_plans(merge_from, orphan_name)
        else:
            raw_chars[orphan_name] = _make_default_character()

        data["characters"] = raw_chars
        char_config_resolver.save_all_data(data)

    bus = get_event_bus()
    bus.publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "adopt_orphan", "character_name": orphan_name})
    if updated_plans > 0:
        bus.publish(EVENT_PLANS_CHANGED, {"source": "adopt_orphan", "count": updated_plans})

    orphans = _collect_orphan_characters(raw_chars)
    return {
        "ok": True,
        "character_name": orphan_name,
        "merged_from": merge_from,
        "updated_plans": updated_plans,
        "names": list(raw_chars.keys()),
        "data": data,
        "esi_meta": _collect_esi_meta(raw_chars),
        "orphan_names": list(orphans.keys()),
        "orphan_counts": orphans,
    }


@router.put("/characters")
def save_characters(payload: dict[str, Any]) -> dict[str, Any]:
    """保存全量角色配置（禁止删空最后一个角色，完整保留中文技能字典/增效体/市场声望）。"""
    data = payload.get("data")
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=400, detail=t("data 必须为角色配置对象", "data must be a character configuration object")
        )
    characters = data.get("characters")
    if isinstance(characters, dict) and len(characters) == 0:
        raise HTTPException(status_code=400, detail=t("至少需要保留 1 个角色", "At least 1 character must be kept"))
    if characters is not None and not isinstance(characters, dict):
        raise HTTPException(
            status_code=400, detail=t("data.characters 必须为对象", "data.characters must be an object")
        )
    if isinstance(characters, dict) and characters and data.get("current") not in characters:
        data["current"] = next(iter(characters))
    with _CHAR_CONFIG_LOCK:
        char_config_resolver.save_all_data(data)
    get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "api"})
    return {"ok": True, "names": char_config_resolver.get_character_list()}
