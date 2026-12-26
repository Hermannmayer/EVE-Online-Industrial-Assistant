"""角色配置路由。"""

from __future__ import annotations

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
from services.esi import char_config_resolver
from services.esi.implant_loader import load_implants
from services.infra.event_bus import EVENT_CHAR_CONFIG_CHANGED, get_event_bus

from .._i18n_text import text as t
from .common import _REFINING_BASE_SKILLS, _implant_slot_titles

router = APIRouter()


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


@router.post("/characters/calc-market")
def calc_character_market(payload: dict[str, Any]) -> dict[str, Any]:
    """根据传入技能字典与各中心声望，复用 core.char_settings_common 实时计算交易费率。"""
    raw_skills = payload.get("skills")
    skills: dict[str, int] = raw_skills if isinstance(raw_skills, dict) else {}
    raw_standings = payload.get("standings")
    standings: dict[str, Any] = raw_standings if isinstance(raw_standings, dict) else {}

    sales_tax = calc_sales_tax(skills)
    relist_discount = calc_relist_discount(skills)
    max_orders = calc_max_orders(skills)
    hub_results: list[dict[str, Any]] = []
    for hub_key, hub_name, faction_name, corp_name in CHAR_TRADE_HUBS:
        raw_entry = standings.get(hub_key)
        entry: dict[str, Any] = raw_entry if isinstance(raw_entry, dict) else {}
        faction_s = float(entry.get("faction_standing", 5.0))
        corp_s = float(entry.get("corp_standing", 5.0))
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


@router.get("/characters")
def get_characters() -> dict[str, Any]:
    """返回全部角色配置字典与角色名称列表。"""
    return {
        "names": char_config_resolver.get_character_list(),
        "data": char_config_resolver.load_all_data(),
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
    char_config_resolver.save_all_data(data)
    get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "api"})
    return {"ok": True, "names": char_config_resolver.get_character_list()}
