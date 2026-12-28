"""角色分站贸易税率解析服务 — 读取真实贸易技能与未修饰声望，403/未登录优雅降级。"""

from __future__ import annotations

import threading
import time
from typing import Any

from core.logger import log
from core.skill_keys import ACCOUNTING, ADVANCED_BROKER_RELATIONS, BROKER_RELATIONS
from services.esi import char_config_resolver
from services.esi.esi_oauth_service import (
    ESI_BASE,
    EsiAuthRevoked,
    EsiScopeMissing,
    _get_json,
    get_valid_access_token,
    list_token_rows,
)
from services.infra.database_manager import get_db
from services.market.trade_math import (
    npc_broker_rate,
    relist_multiplier,
    sales_tax_rate,
    satellite_hub_for_region,
)

#: 贸易相关核心技能 type_id。
SKILL_ACCOUNTING = 16622
SKILL_BROKER_RELATIONS = 3446
SKILL_ADVANCED_BROKER_RELATIONS = 16597

#: 四大贸易中心默认主 NPC 空间站（用于未传 station_id 时解析军团/势力声望）。
DEFAULT_HUB_STATIONS: dict[int, int] = {
    10000002: 60003760,  # Jita IV - Moon 4 - Caldari Navy Assembly Plant
    10000043: 60008494,  # Amarr VIII (Oris) - Emperor Family Academy
    10000032: 60011866,  # Dodixie IX - Moon 20 - Federation Navy Assembly Plant
    10000030: 60004588,  # Rens VI - Moon 8 - Brutor Tribe Treasury
    10000042: 60004516,  # Hek IV - Krusual Tribe Bureau
}

#: 常见主交易站 NPC 军团 -> 势力 ID 映射。
NPC_CORP_TO_FACTION: dict[int, int] = {
    1000035: 500001,  # Caldari Navy -> Caldari State
    1000004: 500001,  # Ytiri -> Caldari State
    1000005: 500001,  # Hyasyoda -> Caldari State
    1000033: 500001,  # Caldari Business Tribunal -> Caldari State
    1000084: 500003,  # Emperor Family -> Amarr Empire
    1000066: 500003,  # Ministry of Internal Order -> Amarr Empire
    1000120: 500004,  # Federation Navy -> Gallente Federation
    1000114: 500004,  # Astral Mining -> Gallente Federation
    1000049: 500002,  # Brutor Tribe -> Minmatar Republic
    1000047: 500002,  # Krusual Tribe -> Minmatar Republic
    1000057: 500002,  # Boundless Creation -> Minmatar Republic
    1000052: 500002,  # Republic Fleet -> Minmatar Republic
}

#: 星域 ID -> char_config.json 市场键映射。
REGION_TO_MARKET_HUB: dict[int, str] = {
    10000002: "jita",
    10000043: "amarr",
    10000032: "dodixie",
    10000030: "rens",
    10000042: "hek",
}

_STANDINGS_TTL_S = 900.0
_STANDINGS_ERR_TTL_S = 45.0
_STANDINGS_CACHE: dict[int, tuple[float, list[dict[str, Any]], bool, bool]] = {}
_CACHE_LOCK = threading.Lock()


def invalidate_standings_cache(character_id: int | None = None) -> None:
    """清理角色声望内存缓存；传入 `character_id` 时仅清理该角色，否则清空全部。"""
    with _CACHE_LOCK:
        if character_id is None:
            _STANDINGS_CACHE.clear()
        else:
            _STANDINGS_CACHE.pop(int(character_id), None)


def _resolve_char_config_entry(
    *,
    char_name: str | None = None,
    character_id: int | None = None,
    token_name: str = "",
) -> tuple[str, dict[str, Any] | None]:
    """从 `char_config.json` 中按显示名、esi_character_id 或 esi_name 匹配角色配置条目。"""
    try:
        data = char_config_resolver.load_all_data() or {}
    except Exception:
        log.debug("读取 char_config.json 失败，跳过角色配置回退", exc_info=True)
        return "", None
    raw_chars = data.get("characters")
    if not isinstance(raw_chars, dict) or not raw_chars:
        return "", None

    req_name = (char_name or "").strip()
    if req_name and isinstance(raw_chars.get(req_name), dict):
        return req_name, raw_chars[req_name]

    if character_id:
        for k, v in raw_chars.items():
            if isinstance(v, dict) and int(v.get("esi_character_id") or 0) == int(character_id):
                return k, v
    if token_name:
        if isinstance(raw_chars.get(token_name), dict):
            return token_name, raw_chars[token_name]
        for k, v in raw_chars.items():
            if isinstance(v, dict) and str(v.get("esi_name") or "").strip() == token_name:
                return k, v

    if not req_name and not character_id:
        cur = str(data.get("current") or "").strip()
        if cur and isinstance(raw_chars.get(cur), dict):
            return cur, raw_chars[cur]
        first_key = next(iter(raw_chars))
        first_val = raw_chars.get(first_key)
        if isinstance(first_val, dict):
            return first_key, first_val
    return "", None


def _skills_from_char_config(entry: dict[str, Any] | None) -> tuple[int, int, int]:
    """从 `char_config.json` 角色条目的 `skills` 读取贸易三技能等级（兼容中英文键）。"""
    if not isinstance(entry, dict):
        return 0, 0, 0
    skills = entry.get("skills")
    if not isinstance(skills, dict):
        return 0, 0, 0

    def _lv(*keys: str) -> int:
        best = 0
        for k in keys:
            val = skills.get(k)
            if isinstance(val, int | float):
                best = max(best, max(0, min(5, int(val))))
        return best

    return (
        _lv(ACCOUNTING, "Accounting"),
        _lv(BROKER_RELATIONS, "Broker Relations"),
        _lv(ADVANCED_BROKER_RELATIONS, "Advanced Broker Relations"),
    )


def _standings_from_char_config(entry: dict[str, Any] | None, region_id: int) -> tuple[float, float, bool]:
    """从 `char_config.json` 角色条目的 `market[hub]` 读取势力/军团声望。"""
    if not isinstance(entry, dict):
        return 0.0, 0.0, False
    hub_key = REGION_TO_MARKET_HUB.get(int(region_id))
    if not hub_key:
        return 0.0, 0.0, False
    market = entry.get("market")
    if not isinstance(market, dict):
        return 0.0, 0.0, False
    hub_cfg = market.get(hub_key)
    if not isinstance(hub_cfg, dict):
        return 0.0, 0.0, False
    if "faction_standing" not in hub_cfg and "corp_standing" not in hub_cfg:
        return 0.0, 0.0, False
    return float(hub_cfg.get("faction_standing") or 0.0), float(hub_cfg.get("corp_standing") or 0.0), True


def _load_trade_skills(character_id: int | None) -> tuple[int, int, int, str]:
    """从 `user.db` 读取角色贸易技能与名称；缺失时回退 0 级。"""
    db = get_db()
    if not character_id:
        return 0, 0, 0, ""

    char_name = ""
    rows = db.query_all(
        "user",
        "SELECT character_name FROM esi_tokens WHERE character_id = ? LIMIT 1",
        (int(character_id),),
    )
    if rows:
        char_name = str(rows[0]["character_name"] or "")

    accounting = broker = abr = 0
    col_rows = db.query_all("user", "PRAGMA table_info(user_skills)")
    skill_cols = {str(r["name"] or "") for r in col_rows}
    if "character_id" in skill_cols:
        skill_rows = db.query_all(
            "user",
            "SELECT skill_type_id, level FROM user_skills WHERE character_id = ? AND skill_type_id IN (?, ?, ?)",
            (int(character_id), SKILL_ACCOUNTING, SKILL_BROKER_RELATIONS, SKILL_ADVANCED_BROKER_RELATIONS),
        )
    else:
        skill_rows = db.query_all(
            "user",
            "SELECT skill_type_id, level FROM user_skills WHERE skill_type_id IN (?, ?, ?)",
            (SKILL_ACCOUNTING, SKILL_BROKER_RELATIONS, SKILL_ADVANCED_BROKER_RELATIONS),
        )
    for r in skill_rows:
        stid = int(r["skill_type_id"] or 0)
        lv = int(r["level"] or 0)
        if stid == SKILL_ACCOUNTING:
            accounting = max(accounting, lv)
        elif stid == SKILL_BROKER_RELATIONS:
            broker = max(broker, lv)
        elif stid == SKILL_ADVANCED_BROKER_RELATIONS:
            abr = max(abr, lv)
    return accounting, broker, abr, char_name


def _station_corp_and_region(station_id: int) -> tuple[int, int]:
    """查询 NPC 空间站的 `corporation_id` 与所属 `region_id`。"""
    if station_id <= 0:
        return 0, 0
    row = get_db().query_one(
        "ref",
        "SELECT s.corporation_id, ss.region_id "
        "FROM station s LEFT JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
        "WHERE s.station_id = ? LIMIT 1",
        (int(station_id),),
    )
    if not row:
        return 0, 0
    return int(row["corporation_id"] or 0), int(row["region_id"] or 0)


async def _fetch_character_standings(character_id: int) -> tuple[list[dict[str, Any]], bool, bool]:
    """拉取角色原始声望（带 15 分钟内存缓存；403/未授权同样负缓存，避免扫描阻塞）。

    返回 `(standings, standings_synced, needs_reauth)`。
    """
    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _STANDINGS_CACHE.get(character_id)
        if cached and now < cached[0]:
            return cached[1], cached[2], cached[3]

    try:
        from services.esi.client import APIClient

        access, cid, _name = await get_valid_access_token(character_id)
        async with APIClient(timeout=15) as client:
            raw = await _get_json(
                client,
                f"{ESI_BASE}/characters/{cid}/standings/",
                access,
                scope_hint="声望",
            )
    except EsiScopeMissing:
        log.info("角色 %s 缺少 esi-characters.read_standings.v1 权限，声望按 0.0 降级", character_id)
        with _CACHE_LOCK:
            _STANDINGS_CACHE[character_id] = (time.monotonic() + _STANDINGS_TTL_S, [], False, True)
        return [], False, True
    except EsiAuthRevoked:
        log.info("角色 %s 未授权或令牌失效，声望按 0.0 降级", character_id)
        with _CACHE_LOCK:
            _STANDINGS_CACHE[character_id] = (time.monotonic() + _STANDINGS_TTL_S, [], False, True)
        return [], False, True
    except Exception:
        log.warning(
            "拉取角色 %s 声望失败，按 0.0 降级（短缓存 %ss）", character_id, int(_STANDINGS_ERR_TTL_S), exc_info=True
        )
        with _CACHE_LOCK:
            _STANDINGS_CACHE[character_id] = (time.monotonic() + _STANDINGS_ERR_TTL_S, [], False, False)
        return [], False, False

    standings = [s for s in (raw or []) if isinstance(s, dict)]
    with _CACHE_LOCK:
        _STANDINGS_CACHE[character_id] = (time.monotonic() + _STANDINGS_TTL_S, standings, True, False)
    return standings, True, False


async def resolve_character_trade_profile(
    character_id: int | None = None,
    station_id: int | None = None,
    region_id: int | None = None,
    char_name: str | None = None,
) -> dict[str, Any]:
    """解析角色在指定空间站/星域的真实贸易税费配置。

    技能优先级：`char_config.json` -> `user.db.user_skills` -> `0`。
    声望优先级：ESI 实盘声望 -> `char_config.json` 人物设置声望 -> `0.0`。
    未传 `character_id` 或旧 token 缺声望 scope 时优雅回退，绝不抛 500。
    """
    resolved_region = int(region_id or 10000002)
    resolved_station = int(station_id or DEFAULT_HUB_STATIONS.get(resolved_region, 60003760))
    corp_id, station_region = _station_corp_and_region(resolved_station)
    if station_region and not region_id:
        resolved_region = station_region
    faction_id = NPC_CORP_TO_FACTION.get(corp_id, 0)

    resolved_cid = int(character_id) if character_id else None
    token_rows = list_token_rows()
    token_name = ""
    if resolved_cid is not None:
        for tr in token_rows:
            if int(tr.get("character_id") or 0) == resolved_cid:
                token_name = str(tr.get("character_name") or "").strip()
                break
    elif char_name:
        cfg_name_probe, cfg_entry_probe = _resolve_char_config_entry(char_name=char_name)
        if cfg_entry_probe:
            esi_cid = int(cfg_entry_probe.get("esi_character_id") or 0)
            esi_ename = str(cfg_entry_probe.get("esi_name") or "").strip()
            for tr in token_rows:
                tr_cid = int(tr.get("character_id") or 0)
                tr_name = str(tr.get("character_name") or "").strip()
                if (esi_cid and tr_cid == esi_cid) or (esi_ename and tr_name == esi_ename) or tr_name == cfg_name_probe:
                    resolved_cid = tr_cid
                    token_name = tr_name
                    break
    elif token_rows:
        resolved_cid = int(token_rows[0]["character_id"])
        token_name = str(token_rows[0].get("character_name") or "").strip()

    cfg_name, cfg_entry = _resolve_char_config_entry(
        char_name=char_name,
        character_id=resolved_cid,
        token_name=token_name,
    )

    cfg_acc, cfg_br, cfg_abr = _skills_from_char_config(cfg_entry)
    db_acc, db_br, db_abr, db_char_name = _load_trade_skills(resolved_cid)
    if cfg_acc or cfg_br or cfg_abr:
        accounting, broker, abr = cfg_acc, cfg_br, cfg_abr
    else:
        accounting, broker, abr = db_acc, db_br, db_abr

    resolved_name = cfg_name or db_char_name or token_name or (char_name or "")

    faction_standing = 0.0
    corp_standing = 0.0
    standings_synced = False
    needs_reauth = False
    standings_source = "default"

    if resolved_cid is not None:
        standings, standings_synced, needs_reauth = await _fetch_character_standings(resolved_cid)
        if standings_synced:
            standings_source = "esi"
            for s in standings:
                fid = int(s.get("from_id") or 0)
                ftype = str(s.get("from_type") or "")
                val = float(s.get("standing") or 0.0)
                if ftype == "npc_corp" and corp_id and fid == corp_id:
                    corp_standing = val
                elif ftype == "faction" and faction_id and fid == faction_id:
                    faction_standing = val

    if standings_source != "esi":
        cfg_fac, cfg_corp, has_cfg_standing = _standings_from_char_config(cfg_entry, resolved_region)
        if has_cfg_standing:
            faction_standing, corp_standing = cfg_fac, cfg_corp
            standings_source = "char_config"

    s_tax = sales_tax_rate(accounting)
    n_broker = npc_broker_rate(broker, faction_standing, corp_standing)
    r_mult = relist_multiplier(abr)

    return {
        "character_id": resolved_cid,
        "character_name": resolved_name,
        "region_id": resolved_region,
        "station_id": resolved_station,
        "corporation_id": corp_id,
        "faction_id": faction_id,
        "accounting_level": accounting,
        "broker_relations_level": broker,
        "advanced_broker_relations_level": abr,
        "faction_standing": round(faction_standing, 4),
        "corp_standing": round(corp_standing, 4),
        "sales_tax_rate": round(s_tax, 6),
        "npc_broker_rate": round(n_broker, 6),
        "relist_multiplier": round(r_mult, 4),
        "standings_synced": standings_synced,
        "standings_source": standings_source,
        "needs_reauth": needs_reauth,
        "satellite_hub": satellite_hub_for_region(resolved_region),
    }
