"""统一多空间市场源（MarketSource）注册表：内置五大交易中心播种、SDE 权威回填与 CRUD。"""

from __future__ import annotations

from typing import Any

from core.constants import TRADE_HUB_IDS, TRADE_HUB_SYSTEM_IDS
from core.logger import log
from services.infra.database_manager import get_db
from services.infra.schema_migrations_market_sources import MARKET_SOURCES_DDL

BENCHMARK_SOURCE_ID = "region:10000002"
BUILTIN_REGION_IDS: frozenset[int] = frozenset(int(v) for v in TRADE_HUB_IDS.values())
STRUCTURE_MARKET_SCOPE = "esi-markets.structure_markets.v1"

_HUB_NAME_TO_SOURCE_ID: dict[str, str] = {name: f"region:{int(rid)}" for name, rid in TRADE_HUB_IDS.items()}
_HUB_NAME_LOWER_TO_SOURCE_ID: dict[str, str] = {k.lower(): v for k, v in _HUB_NAME_TO_SOURCE_ID.items()}
_REGION_ID_TO_HUB_NAME: dict[int, str] = {int(rid): name for name, rid in TRADE_HUB_IDS.items()}

_BUILTIN_META: tuple[tuple[str, int, int, float], ...] = (
    ("Jita", 10000002, TRADE_HUB_SYSTEM_IDS.get("Jita", 30000142), 0.946),
    ("Amarr", 10000043, TRADE_HUB_SYSTEM_IDS.get("Amarr", 30002187), 1.0),
    ("Dodixie", 10000032, TRADE_HUB_SYSTEM_IDS.get("Dodixie", 30002659), 0.87),
    ("Rens", 10000030, TRADE_HUB_SYSTEM_IDS.get("Rens", 30002510), 0.88),
    ("Hek", 10000042, TRADE_HUB_SYSTEM_IDS.get("Hek", 30002053), 0.512),
)

_SELECT_COLS = (
    "source_id, kind, short_label, full_name, region_id, solar_system_id, security_status, "
    "location_id, character_id, group_tag, custom_broker_fee_pct, is_builtin, is_benchmark, "
    "auto_sync, enabled, etag, expires_at, last_sync_at, status, last_error"
)


def _row_to_dict(row: Any) -> dict[str, Any]:
    return {
        "source_id": str(row[0]),
        "kind": str(row[1]),
        "short_label": str(row[2]),
        "full_name": str(row[3]),
        "region_id": int(row[4] or 0),
        "solar_system_id": int(row[5] or 0),
        "security_status": float(row[6]) if row[6] is not None else None,
        "location_id": int(row[7] or 0),
        "character_id": int(row[8]) if row[8] is not None else None,
        "group_tag": str(row[9] or ""),
        "custom_broker_fee_pct": float(row[10]) if row[10] is not None else None,
        "is_builtin": bool(row[11]),
        "is_benchmark": bool(row[12]),
        "auto_sync": bool(row[13]),
        "enabled": bool(row[14]),
        "etag": str(row[15] or ""),
        "expires_at": str(row[16] or ""),
        "last_sync_at": str(row[17] or ""),
        "status": str(row[18] or "idle"),
        "last_error": str(row[19] or ""),
    }


def resolve_source_id(raw: str | int | None) -> str:
    """将旧 hub 名、纯数字 region_id 或标准 source_id 统一规范化；空或未知回落 Jita。"""
    if raw is None:
        return BENCHMARK_SOURCE_ID
    text = str(raw).strip()
    if not text:
        return BENCHMARK_SOURCE_ID
    if ":" in text:
        prefix, _, rest = text.partition(":")
        prefix_l = prefix.strip().lower()
        rest_s = rest.strip()
        if prefix_l in ("region", "station", "structure") and rest_s.isdigit():
            return f"{prefix_l}:{int(rest_s)}"
        return BENCHMARK_SOURCE_ID
    if text in _HUB_NAME_TO_SOURCE_ID:
        return _HUB_NAME_TO_SOURCE_ID[text]
    if text.lower() in _HUB_NAME_LOWER_TO_SOURCE_ID:
        return _HUB_NAME_LOWER_TO_SOURCE_ID[text.lower()]
    if text.isdigit():
        return f"region:{int(text)}"
    return BENCHMARK_SOURCE_ID


def is_builtin_region_source(source_id: str) -> tuple[bool, int]:
    """判断 source_id 是否属于内置五大星域；返回 (is_builtin, region_id)。"""
    norm = resolve_source_id(source_id)
    if norm.startswith("region:"):
        rid = int(norm.split(":", 1)[1])
        if rid in BUILTIN_REGION_IDS:
            return True, rid
    return False, 0


def source_id_to_hub_name(source_id: str) -> str | None:
    """若 source_id 是内置五大星域，返回其旧 hub 名（如 'Jita'）。"""
    ok, rid = is_builtin_region_source(source_id)
    return _REGION_ID_TO_HUB_NAME.get(rid) if ok else None


def _ensure_table(conn: Any) -> None:
    conn.execute(MARKET_SOURCES_DDL)


def _lookup_sde_region(region_id: int) -> tuple[str, str]:
    try:
        rows = get_db().query_all(
            "ref",
            "SELECT region_name, COALESCE(zh_name, '') FROM region WHERE region_id = ? LIMIT 1",
            (int(region_id),),
        )
        if rows:
            en_name = str(rows[0][0] or "").strip()
            zh_name = str(rows[0][1] or "").strip()
            return zh_name or en_name or str(region_id), en_name or zh_name or str(region_id)
    except Exception:
        log.debug("查询 SDE region 元信息失败 region_id=%s", region_id, exc_info=True)
    return f"Region {region_id}", f"Region {region_id}"


def _lookup_sde_station(station_id: int) -> dict[str, Any] | None:
    try:
        rows = get_db().query_all(
            "ref",
            "SELECT s.station_id, s.station_name, s.solar_system_id, ss.region_id, ss.security, ss.solar_system_name "
            "FROM station s LEFT JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
            "WHERE s.station_id = ? LIMIT 1",
            (int(station_id),),
        )
        if not rows:
            return None
        r = rows[0]
        return {
            "location_id": int(r[0]),
            "full_name": str(r[1] or f"Station {station_id}"),
            "solar_system_id": int(r[2] or 0),
            "region_id": int(r[3] or 0),
            "security_status": float(r[4]) if r[4] is not None else None,
            "solar_system_name": str(r[5] or ""),
        }
    except Exception:
        log.debug("查询 SDE station 元信息失败 station_id=%s", station_id, exc_info=True)
        return None


def ensure_builtin_sources() -> None:
    """幂等初始化 market_sources 表并播种五大交易中心内置预设源。"""
    with get_db().connect("user") as conn:
        _ensure_table(conn)
        for hub_name, rid, sys_id, default_sec in _BUILTIN_META:
            sid = f"region:{rid}"
            sec = default_sec
            try:
                sys_rows = get_db().query_all(
                    "ref",
                    "SELECT security FROM solar_system WHERE solar_system_id = ? LIMIT 1",
                    (int(sys_id),),
                )
                if sys_rows and sys_rows[0][0] is not None:
                    sec = float(sys_rows[0][0])
            except Exception:
                log.debug("回填内置源安等失败 sys_id=%s", sys_id, exc_info=True)
            zh_or_en, full = _lookup_sde_region(rid)
            display_full = (
                f"{hub_name} ({full})" if full and full != hub_name and not full.startswith("Region ") else hub_name
            )
            conn.execute(
                """INSERT OR IGNORE INTO market_sources (
                    source_id, kind, short_label, full_name, region_id, solar_system_id,
                    security_status, location_id, character_id, group_tag, custom_broker_fee_pct,
                    is_builtin, is_benchmark, auto_sync, enabled, status
                ) VALUES (?, 'region', ?, ?, ?, ?, ?, 0, NULL, ?, NULL, 1, ?, ?, 1, 'ok')""",
                (
                    sid,
                    hub_name,
                    display_full,
                    rid,
                    sys_id,
                    round(sec, 3),
                    "",
                    1 if sid == BENCHMARK_SOURCE_ID else 0,
                    1 if sid == BENCHMARK_SOURCE_ID else 0,
                ),
            )
            _ = zh_or_en
        conn.commit()


def list_sources(*, include_disabled: bool = True) -> list[dict[str, Any]]:
    """列出全部市场源（自动确保内置源已播种）。"""
    ensure_builtin_sources()
    sql = f"SELECT {_SELECT_COLS} FROM market_sources "
    if not include_disabled:
        sql += "WHERE enabled = 1 "
    sql += (
        "ORDER BY is_benchmark DESC, is_builtin DESC, "
        "CASE kind WHEN 'region' THEN 0 WHEN 'npc_station' THEN 1 ELSE 2 END, short_label ASC"
    )
    with get_db().connect("user") as conn:
        rows = conn.execute(sql).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_source(source_id: str) -> dict[str, Any] | None:
    """按 source_id（兼容旧 hub 名/纯数字）查询单条市场源配置。"""
    ensure_builtin_sources()
    norm = resolve_source_id(source_id)
    with get_db().connect("user") as conn:
        row = conn.execute(f"SELECT {_SELECT_COLS} FROM market_sources WHERE source_id = ? LIMIT 1", (norm,)).fetchone()
    return _row_to_dict(row) if row else None


def get_source_broker_fee_pct(source_id: str) -> float | None:
    """若市场源配置了自定义中介费百分比（如玩家堡垒），返回该值，否则返回 None。"""
    src = get_source(source_id)
    if not src:
        return None
    val = src.get("custom_broker_fee_pct")
    if val is None:
        return None
    try:
        fee = float(val)
        return max(0.0, min(100.0, fee))
    except (TypeError, ValueError):
        return None


def create_source(payload: dict[str, Any]) -> dict[str, Any]:
    """创建自定义市场源（region / npc_station / structure），SDE 权威回填地理与安等。"""
    ensure_builtin_sources()
    kind = str(payload.get("kind") or "").strip().lower()
    if kind not in ("region", "npc_station", "structure"):
        raise ValueError(f"不支持的市场源类型: {kind}")

    raw_loc = int(payload.get("location_id") or 0)
    raw_reg = int(payload.get("region_id") or 0)
    if kind == "region":
        if raw_reg <= 0:
            raise ValueError("region_id 必须为正整数")
        source_id = f"region:{raw_reg}"
        short_default, full_default = _lookup_sde_region(raw_reg)
        sys_id = int(payload.get("solar_system_id") or 0)
        sec = float(payload["security_status"]) if payload.get("security_status") is not None else None
        loc_id = 0
        char_id = None
    elif kind == "npc_station":
        if raw_loc <= 0:
            raise ValueError("location_id 必须为正整数")
        source_id = f"station:{raw_loc}"
        sde = _lookup_sde_station(raw_loc)
        if sde is None:
            if raw_reg <= 0:
                raise ValueError(f"未在 SDE 中找到 NPC 空间站 {raw_loc}，请检查 ID")
            full_default = str(payload.get("full_name") or f"Station {raw_loc}")
            short_default = full_default[:18]
            sys_id = int(payload.get("solar_system_id") or 0)
            sec = float(payload["security_status"]) if payload.get("security_status") is not None else None
        else:
            full_default = sde["full_name"]
            short_default = sde["solar_system_name"] or full_default[:18]
            raw_reg = sde["region_id"]
            sys_id = sde["solar_system_id"]
            sec = sde["security_status"]
        loc_id = raw_loc
        char_id = None
    else:
        if raw_loc < 1_000_000_000_000:
            raise ValueError("玩家堡垒 location_id 须为 13 位结构 ID")
        source_id = f"structure:{raw_loc}"
        full_default = str(payload.get("full_name") or f"Structure {raw_loc}").strip()
        short_default = str(payload.get("short_label") or full_default[:18]).strip()
        sys_id = int(payload.get("solar_system_id") or 0)
        sec = float(payload["security_status"]) if payload.get("security_status") is not None else None
        loc_id = raw_loc
        raw_char = payload.get("character_id")
        char_id = int(raw_char) if raw_char not in (None, "", 0, "0") else None

    short_label = str(payload.get("short_label") or short_default).strip()[:28] or source_id
    full_name = str(payload.get("full_name") or full_default).strip() or short_label
    group_tag = str(payload.get("group_tag") or "").strip()[:32]
    raw_fee = payload.get("custom_broker_fee_pct")
    custom_fee = max(0.0, min(100.0, float(raw_fee))) if raw_fee not in (None, "") else None
    auto_sync = 1 if payload.get("auto_sync", False) else 0
    enabled = 1 if payload.get("enabled", True) else 0

    with get_db().connect("user") as conn:
        exists = conn.execute("SELECT 1 FROM market_sources WHERE source_id = ? LIMIT 1", (source_id,)).fetchone()
        if exists:
            raise ValueError(f"市场源已存在: {source_id}")
        conn.execute(
            """INSERT INTO market_sources (
                source_id, kind, short_label, full_name, region_id, solar_system_id,
                security_status, location_id, character_id, group_tag, custom_broker_fee_pct,
                is_builtin, is_benchmark, auto_sync, enabled, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, 'idle')""",
            (
                source_id,
                kind,
                short_label,
                full_name,
                raw_reg,
                sys_id,
                sec,
                loc_id,
                char_id,
                group_tag,
                custom_fee,
                auto_sync,
                enabled,
            ),
        )
        conn.commit()
    return get_source(source_id) or {}


def update_source(source_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    """更新市场源配置（内置基准源禁止禁用或清除基准锚点）。"""
    ensure_builtin_sources()
    norm = resolve_source_id(source_id)
    cur = get_source(norm)
    if cur is None:
        raise KeyError(f"未找到市场源: {norm}")

    updates: list[str] = []
    params: list[Any] = []
    if "short_label" in patch and str(patch["short_label"]).strip():
        updates.append("short_label = ?")
        params.append(str(patch["short_label"]).strip()[:28])
    if "full_name" in patch and str(patch["full_name"]).strip():
        updates.append("full_name = ?")
        params.append(str(patch["full_name"]).strip())
    if "group_tag" in patch:
        updates.append("group_tag = ?")
        params.append(str(patch["group_tag"] or "").strip()[:32])
    if "character_id" in patch:
        raw_char = patch["character_id"]
        updates.append("character_id = ?")
        params.append(int(raw_char) if raw_char not in (None, "", 0, "0") else None)
    if "custom_broker_fee_pct" in patch:
        raw_fee = patch["custom_broker_fee_pct"]
        updates.append("custom_broker_fee_pct = ?")
        params.append(max(0.0, min(100.0, float(raw_fee))) if raw_fee not in (None, "") else None)
    if "auto_sync" in patch:
        updates.append("auto_sync = ?")
        params.append(1 if patch["auto_sync"] else 0)
    if "enabled" in patch:
        if cur["is_benchmark"] and not patch["enabled"]:
            raise ValueError("全局基准市场源禁止禁用")
        updates.append("enabled = ?")
        params.append(1 if patch["enabled"] else 0)
    if not updates:
        return cur
    params.append(norm)
    with get_db().connect("user") as conn:
        conn.execute(f"UPDATE market_sources SET {', '.join(updates)} WHERE source_id = ?", tuple(params))
        conn.commit()
    return get_source(norm) or cur


def delete_source(source_id: str) -> dict[str, Any]:
    """删除自定义市场源并同步清理其聚合价格摘要；禁止删除内置或基准源。"""
    ensure_builtin_sources()
    norm = resolve_source_id(source_id)
    cur = get_source(norm)
    if cur is None:
        raise KeyError(f"未找到市场源: {norm}")
    if cur["is_builtin"] or cur["is_benchmark"]:
        raise ValueError("系统内置或基准市场源禁止删除")
    with get_db().connect("user") as conn:
        conn.execute("DELETE FROM market_sources WHERE source_id = ?", (norm,))
        conn.commit()
    try:
        with get_db().connect("mkt") as mconn:
            if mconn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_market_prices'"
            ).fetchone():
                mconn.execute("DELETE FROM source_market_prices WHERE source_id = ?", (norm,))
                mconn.commit()
    except Exception:
        log.debug("清理 source_market_prices 失败 source_id=%s", norm, exc_info=True)
    return {"ok": True, "deleted": norm}


def search_sde_locations(q: str, limit: int = 20) -> list[dict[str, Any]]:
    """从本地 reference.db 搜索星域与 NPC 空间站（供零门槛添加低安/00 市场源）。"""
    kw = str(q or "").strip()
    if not kw:
        return []
    like = f"%{kw}%"
    lim = max(1, min(50, int(limit or 20)))
    results: list[dict[str, Any]] = []
    try:
        reg_rows = get_db().query_all(
            "ref",
            "SELECT region_id, region_name, COALESCE(zh_name, '') FROM region "
            "WHERE region_name LIKE ? OR zh_name LIKE ? OR CAST(region_id AS TEXT) = ? "
            "ORDER BY region_name ASC LIMIT ?",
            (like, like, kw, min(lim, 12)),
        )
        for r in reg_rows:
            rid = int(r[0])
            en_name = str(r[1] or "")
            zh_name = str(r[2] or "")
            results.append(
                {
                    "source_id": f"region:{rid}",
                    "kind": "region",
                    "region_id": rid,
                    "location_id": 0,
                    "solar_system_id": 0,
                    "security_status": None,
                    "short_label": zh_name or en_name,
                    "full_name": f"{zh_name} ({en_name})" if zh_name and zh_name != en_name else (en_name or str(rid)),
                }
            )
        rem = max(1, lim - len(results))
        sta_rows = get_db().query_all(
            "ref",
            "SELECT s.station_id, s.station_name, s.solar_system_id, ss.region_id, ss.security, ss.solar_system_name "
            "FROM station s LEFT JOIN solar_system ss ON ss.solar_system_id = s.solar_system_id "
            "WHERE s.station_name LIKE ? OR ss.solar_system_name LIKE ? OR CAST(s.station_id AS TEXT) = ? "
            "ORDER BY s.station_name ASC LIMIT ?",
            (like, like, kw, rem),
        )
        for r in sta_rows:
            sid = int(r[0])
            name = str(r[1] or f"Station {sid}")
            sys_name = str(r[5] or "")
            results.append(
                {
                    "source_id": f"station:{sid}",
                    "kind": "npc_station",
                    "region_id": int(r[3] or 0),
                    "location_id": sid,
                    "solar_system_id": int(r[2] or 0),
                    "security_status": round(float(r[4]), 3) if r[4] is not None else None,
                    "short_label": sys_name or name[:18],
                    "full_name": name,
                }
            )
    except Exception:
        log.debug("搜索 SDE 市场位置失败 q=%s", kw, exc_info=True)
    return results[:lim]


def discover_character_structures(character_id: int | None = None) -> list[dict[str, Any]]:
    """从本地角色挂单表中发现去重的玩家堡垒 ID（缺表或无数据时静默返回空列表）。"""
    found: dict[int, dict[str, Any]] = {}
    try:
        with get_db().connect("user") as conn:
            has_orders = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='open_orders'"
            ).fetchone()
            if has_orders:
                cols = {r[1] for r in conn.execute("PRAGMA table_info(open_orders)").fetchall()}
                if "location_id" in cols:
                    sql = "SELECT DISTINCT location_id, char_id FROM open_orders WHERE location_id >= 1000000000000"
                    params: list[Any] = []
                    if character_id and "char_id" in cols:
                        sql += " AND char_id = ?"
                        params.append(int(character_id))
                    for loc_id, cid in conn.execute(sql, tuple(params)).fetchall():
                        lid = int(loc_id)
                        found.setdefault(
                            lid,
                            {
                                "source_id": f"structure:{lid}",
                                "location_id": lid,
                                "character_id": int(cid) if cid else character_id,
                                "full_name": f"Structure {lid}",
                                "origin": "open_orders",
                            },
                        )
    except Exception:
        log.debug("自动发现角色玩家堡垒失败 character_id=%s", character_id, exc_info=True)
    return list(found.values())
