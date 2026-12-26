"""ESI 认证角色导入路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from core.char_settings_common import ALL_SKILLS, merge_esi_skill_levels, union_skill_levels
from core.char_settings_common import (
    TRADE_HUBS as CHAR_TRADE_HUBS,
)
from core.logger import log
from services.esi import char_config_resolver, esi_oauth_service
from services.esi.implant_loader import load_implants
from services.infra.event_bus import EVENT_CHAR_CONFIG_CHANGED, get_event_bus

from .._i18n_text import text as t

router = APIRouter()


def _new_character_dict() -> dict[str, Any]:
    default_market = {hub_key: {"faction_standing": 5.0, "corp_standing": 5.0} for hub_key, *_ in CHAR_TRADE_HUBS}
    return {
        "skills": {},
        "implants": [None, None, None],
        "market": {k: dict(v) for k, v in default_market.items()},
    }


def _implants_to_three_slots(type_ids: list[int]) -> tuple[list[int | None], list[int]]:
    catalog = {int(imp["type_id"]): str(imp["slot"]) for imp in load_implants()}
    by_slot: dict[str, int] = {}
    unknown: list[int] = []
    for tid in type_ids:
        slot = catalog.get(int(tid))
        if slot is None:
            unknown.append(int(tid))
        else:
            by_slot.setdefault(slot, int(tid))
    return [by_slot.get(key) for key in ("A", "B", "C")], unknown


@router.post("/characters/esi-import")
def import_character_from_esi(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """从 ESI OAuth 导入或刷新单个角色的技能与三槽增效体并持久化。"""
    body = payload if isinstance(payload, dict) else {}
    target_name = str(body.get("character_name") or "").strip() or None
    force_browser = bool(body.get("force_browser", False))

    try:
        esi_payload = esi_oauth_service.import_character_esi_payload(
            character_name=target_name,
            force_browser=force_browser,
        )
    except Exception as exc:
        log.warning("ESI 角色导入失败 target=%s force_browser=%s: %s", target_name, force_browser, exc)
        raise HTTPException(status_code=502, detail=str(exc) or t("从 ESI 导入失败", "Import from ESI failed")) from exc

    char_name = str(esi_payload.get("character_name") or "").strip()
    if not char_name:
        raise HTTPException(
            status_code=502, detail=t("ESI 未返回有效角色名称", "ESI did not return a valid character name")
        )

    esi_skills = {str(k): int(v or 0) for k, v in dict(esi_payload.get("skills") or {}).items()}
    all_data = dict(char_config_resolver.load_all_data() or {})
    characters = dict(all_data.get("characters") or {})

    if char_name in characters and isinstance(characters[char_name], dict):
        entry = dict(characters[char_name])
        old_skills = dict(entry.get("skills") or {})
        merged = merge_esi_skill_levels(old_skills, esi_skills, ALL_SKILLS)
        entry["skills"] = merged
        matched = sum(1 for name in merged if name in esi_skills)
        note = t(
            f"已更新「{char_name}」：{matched}/{len(merged)} 个技能拿到等级",
            f'Updated "{char_name}": levels received for {matched}/{len(merged)} skills',
        )
    else:
        entry = _new_character_dict()
        skills_map = union_skill_levels(characters, esi_skills, ALL_SKILLS)
        entry["skills"] = skills_map
        matched = sum(1 for name in skills_map if name in esi_skills)
        note = t(
            f"已添加角色「{char_name}」：{matched}/{len(skills_map)} 个技能拿到等级",
            f'Added character "{char_name}": levels received for {matched}/{len(skills_map)} skills',
        )

    raw_implants = [int(t) for t in (esi_payload.get("implants") or [])]
    slots, unknown = _implants_to_three_slots(raw_implants)
    if any(slot is not None for slot in slots):
        entry["implants"] = slots
    implant_count = sum(1 for slot in slots if slot is not None)
    note += t(f"；{implant_count} 个增效体", f"; {implant_count} implants")
    if unknown:
        note += t(
            f"（{len(unknown)} 个不属于本应用可选的工业增效体，已忽略）",
            f" ({len(unknown)} industrial implants not offered by this app were ignored)",
        )

    characters[char_name] = entry
    all_data["characters"] = characters
    all_data["current"] = char_name
    char_config_resolver.save_all_data(all_data)
    get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"source": "esi", "character_name": char_name})

    return {
        "ok": True,
        "character_name": char_name,
        "note": note,
        "current": char_name,
        "names": list(characters.keys()),
        "data": all_data,
    }
