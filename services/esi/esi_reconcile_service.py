"""本地老角色与 ESI 授权角色身份对齐诊断及一键绑定服务。"""

from __future__ import annotations

from typing import Any

from core.logger import log
from services.esi import char_config_resolver, esi_oauth_tokens
from services.industry import esi_job_dedup
from services.infra.event_bus import EVENT_CHAR_CONFIG_CHANGED, get_event_bus


def inspect_character_alignment() -> dict[str, Any]:
    """扫描 `char_config.json` 与 `esi_tokens`，识别可自动补齐、未关联本地与未关联 ESI 角色。"""
    data = char_config_resolver.load_all_data() or {}
    chars: dict[str, Any] = dict(data.get("characters") or {})
    token_rows = esi_oauth_tokens.list_token_rows()

    esi_by_id: dict[int, str] = {}
    esi_by_lower_name: dict[str, tuple[int, str]] = {}
    for row in token_rows:
        cid = int(row.get("character_id") or 0)
        cname = str(row.get("character_name") or "").strip()
        if cid > 0:
            esi_by_id[cid] = cname
            if cname:
                esi_by_lower_name[cname.lower()] = (cid, cname)

    linked_esi_ids: set[int] = set()
    auto_matchable: list[dict[str, Any]] = []
    unlinked_local: list[dict[str, Any]] = []
    already_linked: list[dict[str, Any]] = []

    for local_name, entry in chars.items():
        if not isinstance(entry, dict):
            continue
        raw_cid = entry.get("esi_character_id")
        try:
            cid = int(raw_cid) if raw_cid not in (None, "", 0) else 0
        except (TypeError, ValueError):
            cid = 0
        if cid > 0 and cid in esi_by_id:
            linked_esi_ids.add(cid)
            already_linked.append(
                {
                    "local_name": local_name,
                    "esi_character_id": cid,
                    "esi_name": str(entry.get("esi_name") or esi_by_id[cid]),
                }
            )
            continue

        exact_hit = esi_by_lower_name.get(local_name.strip().lower())
        if exact_hit is not None:
            hit_id, hit_name = exact_hit
            auto_matchable.append(
                {
                    "local_name": local_name,
                    "esi_character_id": hit_id,
                    "esi_name": hit_name,
                }
            )
        else:
            unlinked_local.append({"local_name": local_name})

    unlinked_esi = [
        {"esi_character_id": cid, "esi_name": cname}
        for cid, cname in sorted(esi_by_id.items())
        if cid not in linked_esi_ids
    ]
    return {
        "ok": True,
        "already_linked": already_linked,
        "auto_matchable": auto_matchable,
        "unlinked_local": unlinked_local,
        "unlinked_esi": unlinked_esi,
    }


def align_characters(
    *,
    mappings: dict[str, int] | None = None,
    auto_match: bool = True,
) -> dict[str, Any]:
    """自动补写同名老角色 ESI 身份，或按 `mappings` 手动绑定自定义昵称并同步归属配置。"""
    data = char_config_resolver.load_all_data() or {}
    chars: dict[str, Any] = dict(data.get("characters") or {})
    token_rows = esi_oauth_tokens.list_token_rows()

    esi_by_id: dict[int, str] = {}
    esi_by_lower_name: dict[str, tuple[int, str]] = {}
    for row in token_rows:
        cid = int(row.get("character_id") or 0)
        cname = str(row.get("character_name") or "").strip()
        if cid > 0:
            esi_by_id[cid] = cname
            if cname:
                esi_by_lower_name[cname.lower()] = (cid, cname)

    updated: list[dict[str, Any]] = []
    installer_binds_delta: dict[str, str] = {}

    if auto_match:
        for local_name, entry in chars.items():
            if not isinstance(entry, dict):
                continue
            raw_cid = entry.get("esi_character_id")
            if raw_cid not in (None, "", 0):
                continue
            hit = esi_by_lower_name.get(local_name.strip().lower())
            if hit is None:
                continue
            hit_id, hit_name = hit
            entry["esi_character_id"] = hit_id
            entry["esi_name"] = hit_name
            chars[local_name] = entry
            installer_binds_delta[str(hit_id)] = local_name
            updated.append({"local_name": local_name, "esi_character_id": hit_id, "esi_name": hit_name, "mode": "auto"})

    if mappings:
        for local_name, raw_cid in mappings.items():
            entry = chars.get(local_name)
            if not isinstance(entry, dict):
                continue
            cid = int(raw_cid or 0)
            if cid <= 0 or cid not in esi_by_id:
                continue
            cname = esi_by_id[cid]
            entry["esi_character_id"] = cid
            entry["esi_name"] = cname
            chars[local_name] = entry
            installer_binds_delta[str(cid)] = local_name
            updated.append({"local_name": local_name, "esi_character_id": cid, "esi_name": cname, "mode": "manual"})

    if updated:
        data["characters"] = chars
        char_config_resolver.save_all_data(data)
        try:
            cur_cfg = esi_job_dedup.get_ownership_config()
            merged_binds = dict(cur_cfg.get("installer_bindings") or {})
            merged_binds.update(installer_binds_delta)
            esi_job_dedup.save_ownership_config(installer_bindings=merged_binds)
        except Exception:
            log.debug("角色对齐后同步 installer_bindings 跳过", exc_info=True)
        get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {"action": "align_characters", "updated": len(updated)})

    return {
        "ok": True,
        "updated_count": len(updated),
        "updated": updated,
        "alignment": inspect_character_alignment(),
    }
