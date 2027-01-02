"""SDE 空间站、星域、星系、科研代理人与 NPC 军团写入逻辑。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from contextlib import asynccontextmanager

import aiosqlite

from core.logger import log
from core.paths import reference_db_path
from services.importers.sde_cache import (
    SDE_ZIP_PATH,
    ensure_sde_zip,
    ensure_universe_cache,
    load_universe_geo,
    load_yaml_async,
)
from services.infra.db_locks import get_db_write_lock

DATABASE_PATH = reference_db_path()
BATCH_SIZE = 500
REGION_TABLE_DDL = "CREATE TABLE IF NOT EXISTS region (region_id INTEGER PRIMARY KEY, region_name TEXT, zh_name TEXT)"
SOLAR_SYSTEM_TABLE_DDL = (
    "CREATE TABLE IF NOT EXISTS solar_system ("
    "solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, "
    "region_id INTEGER, constellation_id INTEGER, security REAL)"
)
STARGATE_TABLE_DDL = (
    "CREATE TABLE IF NOT EXISTS stargate ("
    "stargate_id INTEGER PRIMARY KEY, solar_system_id INTEGER, destination_system_id INTEGER)"
)


@asynccontextmanager
async def _ref_db():
    """reference.db 写库上下文：per-DB 写锁 + 连接。"""
    async with get_db_write_lock("ref"):
        async with aiosqlite.connect(DATABASE_PATH, timeout=30) as db:
            yield db


def _ensure_dict(data):
    """Normalize BSD YAML data (list or dict) to dict keyed by ID."""
    if isinstance(data, list):
        result = {}
        for item in data:
            key = item.get("_id")
            if key is not None:
                result[key] = item
        return result
    return data or {}


def _station_rows(sta_raw) -> list[tuple]:
    """SDE station YAML → station 表行；兼容旧列表格式与新源字典格式。

    旧源 `bsd/staStations.yaml`：列表，行内 `stationID/stationName/stationTypeID/corporationID`。
    新源 `npcStations.yaml`：字典（键=stationID），无 stationName、字段改名
    `typeID/ownerID`；站名返回空串，由写库 SQL 的 COALESCE 保留旧值。
    """
    rows: list[tuple] = []
    if isinstance(sta_raw, dict):
        for raw_id, item in sta_raw.items():
            if not isinstance(item, dict):
                continue
            try:
                station_id = int(raw_id)
            except (TypeError, ValueError):
                continue
            rows.append(
                (
                    station_id,
                    "",
                    int(item["solarSystemID"]) if item.get("solarSystemID") else None,
                    int(item["operationID"]) if item.get("operationID") else None,
                    int(item["typeID"]) if item.get("typeID") else None,
                    int(item["ownerID"]) if item.get("ownerID") else None,
                )
            )
    elif isinstance(sta_raw, list):
        for item in sta_raw:
            if not isinstance(item, dict):
                continue
            raw_station_id = item.get("stationID")
            if raw_station_id is None:
                continue
            rows.append(
                (
                    int(raw_station_id),
                    item.get("stationName", "") or "",
                    int(item["solarSystemID"]) if item.get("solarSystemID") else None,
                    int(item["operationID"]) if item.get("operationID") else None,
                    int(item["stationTypeID"]) if item.get("stationTypeID") else None,
                    int(item["corporationID"]) if item.get("corporationID") else None,
                )
            )
    return rows


async def write_stations():
    """写入 station + station_operation + station_operation_service + station_service 表"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM station")
        station_count = (await c.fetchone())[0]
        c = await db.execute("SELECT COUNT(*) FROM station_operation")
        operation_count = (await c.fetchone())[0]
        c = await db.execute("SELECT COUNT(*) FROM station_service")
        service_count = (await c.fetchone())[0]
        c = await db.execute("SELECT COUNT(*) FROM station_operation_service")
        operation_service_count = (await c.fetchone())[0]
        if station_count > 0 and operation_count > 0 and service_count > 0 and operation_service_count > 0:
            log.info("station 相关表已就绪，跳过")
            return

    ss_data = _ensure_dict(await load_yaml_async("stationServices.yaml"))
    if ss_data:
        ss_rows = []
        for sid_str, sd in ss_data.items():
            service_id = int(sid_str) if not isinstance(sid_str, int) else sid_str
            raw_service_name = sd.get("serviceNameID") or sd.get("serviceName") or ""
            if isinstance(raw_service_name, dict):
                raw_service_name = raw_service_name.get("en") or raw_service_name.get("zh") or ""
            service_name = str(raw_service_name)
            ss_rows.append((service_id, service_name))
        if ss_rows:
            async with _ref_db() as db:
                for i in range(0, len(ss_rows), BATCH_SIZE):
                    await db.executemany(
                        "INSERT OR REPLACE INTO station_service (service_id, service_name) VALUES (?, ?)",
                        ss_rows[i : i + BATCH_SIZE],
                    )
                await db.commit()
            log.info(f"station_service 写入完成 ({len(ss_rows)} 条)")

    so_data = _ensure_dict(await load_yaml_async("stationOperations.yaml"))
    if so_data:
        so_rows = []
        for oid_str, od in so_data.items():
            op_id = int(oid_str) if not isinstance(oid_str, int) else oid_str
            nd = od.get("nameID") or od.get("name") or od.get("operationName") or {}
            en = (nd.get("en") or "") if isinstance(nd, dict) else ""
            zh = (nd.get("zh") or "") if isinstance(nd, dict) else ""
            so_rows.append((op_id, en, zh))
        if so_rows:
            async with _ref_db() as db:
                for i in range(0, len(so_rows), BATCH_SIZE):
                    await db.executemany(
                        "INSERT OR REPLACE INTO station_operation (operation_id, en_name, zh_name) VALUES (?, ?, ?)",
                        so_rows[i : i + BATCH_SIZE],
                    )
                await db.commit()
            log.info(f"station_operation 写入完成 ({len(so_rows)} 条)")

    sos_rows = []
    for op_id_str, od in so_data.items():
        op_id = int(op_id_str) if not isinstance(op_id_str, int) else op_id_str
        for svc in od.get("services", []) or []:
            if svc is not None:
                sos_rows.append((op_id, int(svc)))
    if sos_rows:
        async with _ref_db() as db:
            for i in range(0, len(sos_rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO station_operation_service (operation_id, service_id) VALUES (?, ?)",
                    sos_rows[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(f"station_operation_service 写入完成 ({len(sos_rows)} 条)")

    sta_raw = await load_yaml_async("staStations.yaml")
    sta_rows = _station_rows(sta_raw)
    if sta_rows:
        async with _ref_db() as db:
            for i in range(0, len(sta_rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT INTO station "
                    "(station_id, station_name, solar_system_id, operation_id, station_type_id, corporation_id) "
                    "VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(station_id) DO UPDATE SET "
                    "  station_name = COALESCE(NULLIF(excluded.station_name, ''), station.station_name), "
                    "  solar_system_id = COALESCE(excluded.solar_system_id, station.solar_system_id), "
                    "  operation_id = COALESCE(excluded.operation_id, station.operation_id), "
                    "  station_type_id = COALESCE(excluded.station_type_id, station.station_type_id), "
                    "  corporation_id = COALESCE(excluded.corporation_id, station.corporation_id)",
                    sta_rows[i : i + BATCH_SIZE],
                )
            await db.commit()
        unnamed = sum(1 for row in sta_rows if not row[1])
        if unnamed:
            log.warning(
                "station 写入完成 (%s 条)，其中 %s 条无站名（新源 npcStations.yaml 不含 stationName）"
                "—— 已保留库里已有站名；空名站名可由 ESI /universe/stations/{id}/ 后续补齐",
                len(sta_rows),
                unnamed,
            )
        else:
            log.info(f"station 写入完成 ({len(sta_rows)} 条)")


async def _ensure_region_zh_column(db: aiosqlite.Connection) -> bool:
    """reference.db（可重建缓存）一次性补 `region.zh_name` 列；补了 → True。"""
    cur = await db.execute("PRAGMA table_info(region)")
    if "zh_name" in {r[1] for r in await cur.fetchall()}:
        return False
    log.info("reference.db（可重建缓存）补列 region.zh_name：新建缓存表结构落后于当前代码")
    await db.execute("ALTER TABLE region ADD COLUMN zh_name TEXT")
    await db.commit()
    return True


async def write_region_names(progress_cb: Callable[[int, str], None] | None = None) -> int:
    """补齐 `region.zh_name`（CCP 官方中文星域名），返回写入条数。"""
    async with _ref_db() as db:
        await db.execute(REGION_TABLE_DDL)
        await _ensure_region_zh_column(db)
        cur = await db.execute("SELECT region_id FROM region WHERE zh_name IS NULL OR zh_name = ''")
        missing = [int(r[0]) for r in await cur.fetchall()]

    if not missing:
        return 0

    from services.esi.client import APIClient

    written = 0
    async with APIClient(timeout=60) as session:
        for idx, region_id in enumerate(missing):
            if progress_cb is not None:
                progress_cb(idx, f"星域中文名 {idx}/{len(missing)}")
            data = await session.fetch(f"https://esi.evetech.net/latest/universe/regions/{region_id}/?language=zh")
            name = (data or {}).get("name")
            if not name:
                continue
            async with _ref_db() as db:
                await db.execute("UPDATE region SET zh_name = ? WHERE region_id = ?", (name, region_id))
                await db.commit()
            written += 1

    log.info("星域中文名补齐完成 (%d 条)", written)
    return written


#: 增量回填 UPDATE：只补 NULL（COALESCE 保留已有值），幂等。
_SYSTEM_GEO_UPDATE_SQL = (
    "UPDATE solar_system SET region_id = COALESCE(region_id, ?), "
    "constellation_id = COALESCE(constellation_id, ?) WHERE solar_system_id = ?"
)
_SYSTEM_REGION_UPDATE_SQL = "UPDATE solar_system SET region_id = COALESCE(region_id, ?) WHERE solar_system_id = ?"


async def _solar_system_columns(db) -> set[str]:
    """`solar_system` 表现有列（兼容极老/测试用的最小 schema）。"""
    cursor = await db.execute("PRAGMA table_info(solar_system)")
    return {str(row[1]) for row in await cursor.fetchall()}


def _region_backfill_rows(
    existing: list[tuple[int, int | None, int | None]],
    geo: dict[int, tuple[int | None, int | None]],
) -> list[tuple[int | None, int | None, int]]:
    """只挑「库里 NULL 且 SDE 能给」的行 → `[(region_id, constellation_id, solar_system_id)]`。"""
    rows: list[tuple[int | None, int | None, int]] = []
    for system_id, region_id, constellation_id in existing:
        geo_region, geo_constellation = geo.get(int(system_id), (None, None))
        if (region_id is None and geo_region is not None) or (
            constellation_id is None and geo_constellation is not None
        ):
            rows.append((geo_region, geo_constellation, int(system_id)))
    return rows


async def _backfill_universe_region_ids(progress_cb=None) -> int:
    """历史库增量回填 `solar_system.region_id/constellation_id`（只补 NULL，不重导其它表）。"""
    t0 = time.time()
    await ensure_sde_zip()
    async with _ref_db() as db:
        columns = await _solar_system_columns(db)
        has_constellation = "constellation_id" in columns
        select_sql = (
            "SELECT solar_system_id, solar_system_name, region_id, constellation_id FROM solar_system"
            if has_constellation
            else "SELECT solar_system_id, solar_system_name, region_id, NULL FROM solar_system"
        )
        cursor = await db.execute(select_sql)
        existing = await cursor.fetchall()
        before = (await (await db.execute("SELECT COUNT(*) FROM solar_system WHERE region_id IS NULL")).fetchone())[0]
    name_to_id = {str(row[1] or ""): int(row[0]) for row in existing if row[1]}
    geo = await asyncio.to_thread(load_universe_geo, SDE_ZIP_PATH, name_to_id)
    candidates = _region_backfill_rows([(int(r[0]), r[2], r[3]) for r in existing], geo)
    if progress_cb:
        progress_cb(60, f"回填星系区域归属 {len(candidates)} 条")
    if candidates:
        sql = _SYSTEM_GEO_UPDATE_SQL if has_constellation else _SYSTEM_REGION_UPDATE_SQL
        params = (
            candidates if has_constellation else [(region_id, system_id) for region_id, _cid, system_id in candidates]
        )
        async with _ref_db() as db:
            for i in range(0, len(params), BATCH_SIZE):
                await db.executemany(sql, params[i : i + BATCH_SIZE])
            await db.commit()
    async with _ref_db() as db:
        after = (await (await db.execute("SELECT COUNT(*) FROM solar_system WHERE region_id IS NULL")).fetchone())[0]
    log.info(
        "solar_system 区域归属增量回填：更新 %s 行（region_id NULL %s → %s，耗时 %.1fs）",
        len(candidates),
        before,
        after,
        time.time() - t0,
    )
    return len(candidates)


async def write_universe(progress_cb=None):
    """写入 solar_system / region / stargate 表（星系名、安全等级、区域归属与星门图）。"""
    has_region_table = False
    has_stargate_table = False
    region_count = 0
    stargate_count = 0
    async with _ref_db() as db:
        columns = await _solar_system_columns(db)
        c = await db.execute(
            "SELECT COUNT(*) FROM solar_system WHERE solar_system_name IS NOT NULL AND solar_system_name != ''"
        )
        named = (await c.fetchone())[0]
        tbl_rows = await (
            await db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('region', 'stargate')")
        ).fetchall()
        existing_tables = {str(r[0]) for r in tbl_rows}
        has_region_table = "region" in existing_tables
        has_stargate_table = "stargate" in existing_tables
        if has_region_table:
            region_count = (await (await db.execute("SELECT COUNT(*) FROM region")).fetchone())[0]
        if has_stargate_table:
            stargate_count = (await (await db.execute("SELECT COUNT(*) FROM stargate")).fetchone())[0]
        missing_regions = has_region_table and region_count == 0
        missing_stargates = has_stargate_table and stargate_count == 0
        if named and "region_id" not in columns and not missing_regions and not missing_stargates:
            log.info("universe 相关表已就绪（该库无 region_id 列，跳过区域回填）")
            return
        region_null = 0
        const_null = 0
        if named and "region_id" in columns:
            region_null = (
                await (await db.execute("SELECT COUNT(*) FROM solar_system WHERE region_id IS NULL")).fetchone()
            )[0]
            if "constellation_id" in columns:
                const_null = (
                    await (
                        await db.execute("SELECT COUNT(*) FROM solar_system WHERE constellation_id IS NULL")
                    ).fetchone()
                )[0]
    if named and region_null == 0 and const_null == 0 and not missing_regions and not missing_stargates:
        log.info("universe 相关表已就绪（含区域归属与星门），跳过")
        return
    if named and not missing_regions and not missing_stargates:
        await _backfill_universe_region_ids(progress_cb)
        return

    regions, _, systems, stargates = await ensure_universe_cache(progress_cb)
    if not systems and not regions and not stargates:
        log.warning("universe 数据为空，跳过")
        return

    r_rows = [
        (int(r["region_id"]), str(r.get("region_name") or ""))
        for r in (regions or [])
        if r.get("region_id") is not None
    ]
    s_rows = []
    if not named or region_null > 0 or const_null > 0:
        for s in systems or []:
            sid = s.get("solar_system_id") or s.get("solarSystemID")
            name = s.get("solar_system_name") or s.get("solarSystemName", "") or ""
            rid = s.get("region_id") or s.get("regionID")
            cid = s.get("constellation_id") or s.get("constellationID")
            sec = s.get("security", s.get("securityStatus", 0.0))
            if sid is not None:
                s_rows.append(
                    (
                        int(sid),
                        name,
                        int(rid) if rid is not None else None,
                        int(cid) if cid is not None else None,
                        float(sec) if sec is not None else 0.0,
                    )
                )
    sg_rows = [
        (int(sg["stargate_id"]), int(sg["solar_system_id"]), int(sg["destination_system_id"]))
        for sg in (stargates or [])
        if sg.get("stargate_id") and sg.get("solar_system_id") and sg.get("destination_system_id")
    ]
    async with _ref_db() as db:
        if r_rows:
            await db.execute(REGION_TABLE_DDL)
            for i in range(0, len(r_rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO region (region_id, region_name) VALUES (?, ?)",
                    r_rows[i : i + BATCH_SIZE],
                )
            log.info(f"region 写入完成 ({len(r_rows)} 条)")
        if s_rows:
            for i in range(0, len(s_rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO solar_system (solar_system_id, solar_system_name, region_id, constellation_id, security) VALUES (?, ?, ?, ?, ?)",
                    s_rows[i : i + BATCH_SIZE],
                )
            log.info(f"solar_system 写入完成 ({len(s_rows)} 条)")
        if sg_rows:
            await db.execute(STARGATE_TABLE_DDL)
            for i in range(0, len(sg_rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO stargate (stargate_id, solar_system_id, destination_system_id) VALUES (?, ?, ?)",
                    sg_rows[i : i + BATCH_SIZE],
                )
            log.info(f"stargate 写入完成 ({len(sg_rows)} 条)")
        await db.commit()
    if sg_rows:
        from services.market.logistics import clear_gate_cache

        clear_gate_cache()


async def write_research():
    """写入 research_agent + npc_corporation + agent 表"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM research_agent")
        research_count = (await c.fetchone())[0]
        c = await db.execute("SELECT COUNT(*) FROM npc_corporation")
        corp_count = (await c.fetchone())[0]
        c = await db.execute("SELECT COUNT(*) FROM npc_corporation_trade")
        trade_count = (await c.fetchone())[0]
        c = await db.execute("SELECT COUNT(*) FROM agent")
        agent_count = (await c.fetchone())[0]
        if research_count > 0 and corp_count > 0 and trade_count > 0 and agent_count > 0:
            log.info("research 相关表已就绪，跳过")
            return

    ra_data = _ensure_dict(await load_yaml_async("researchAgents.yaml"))
    if not ra_data:
        log.warning(
            "researchAgents.yaml 缺失（新扁平发布源已不发布该文件）—— research_agent 表保持原状，"
            "科研 Agent 功能沿用旧库数据；如需更新须另找数据源"
        )
    if ra_data:
        ra_rows = []
        for aid_str, ad in ra_data.items():
            agent_id = int(aid_str) if not isinstance(aid_str, int) else aid_str
            corp_id = ad.get("corporationID")
            skill_id = ad.get("skillTypeID")
            cost_mod = ad.get("researchCostModifier", 0.0)
            ra_rows.append(
                (
                    agent_id,
                    int(corp_id) if corp_id is not None else None,
                    int(skill_id) if skill_id is not None else None,
                    float(cost_mod) if cost_mod is not None else 0.0,
                )
            )
        if ra_rows:
            async with _ref_db() as db:
                for i in range(0, len(ra_rows), BATCH_SIZE):
                    await db.executemany(
                        "INSERT OR REPLACE INTO research_agent (agent_id, corporation_id, skill_type_id, research_cost_modifier) VALUES (?, ?, ?, ?)",
                        ra_rows[i : i + BATCH_SIZE],
                    )
                await db.commit()
            log.info(f"research_agent 写入完成 ({len(ra_rows)} 条)")

    nc_data = _ensure_dict(await load_yaml_async("npcCorporations.yaml"))
    if nc_data:
        nc_rows = []
        trade_rows = []
        for cid_str, cd in nc_data.items():
            corp_id = int(cid_str) if not isinstance(cid_str, int) else cid_str
            nd = cd.get("nameID") or cd.get("name") or {}
            en = (nd.get("en") or "") if isinstance(nd, dict) else ""
            zh = (nd.get("zh") or "") if isinstance(nd, dict) else ""
            nc_rows.append((corp_id, en, zh))
            raw_trades = cd.get("corporationTrades") or {}
            trade_iter = (
                raw_trades.keys()
                if isinstance(raw_trades, dict)
                else raw_trades
                if isinstance(raw_trades, list)
                else ()
            )
            for raw_tid in trade_iter:
                try:
                    trade_rows.append((corp_id, int(raw_tid)))
                except (TypeError, ValueError):
                    continue
        if nc_rows or trade_rows:
            async with _ref_db() as db:
                for i in range(0, len(nc_rows), BATCH_SIZE):
                    await db.executemany(
                        "INSERT OR REPLACE INTO npc_corporation (corporation_id, en_name, zh_name) VALUES (?, ?, ?)",
                        nc_rows[i : i + BATCH_SIZE],
                    )
                for i in range(0, len(trade_rows), BATCH_SIZE):
                    await db.executemany(
                        "INSERT OR REPLACE INTO npc_corporation_trade (corporation_id, type_id) VALUES (?, ?)",
                        trade_rows[i : i + BATCH_SIZE],
                    )
                await db.commit()
            log.info("npc_corporation (%s 条) 与 npc_corporation_trade (%s 条) 写入完成", len(nc_rows), len(trade_rows))

    ag_data = _ensure_dict(await load_yaml_async("agents.yaml"))
    if not ag_data:
        log.warning("agents.yaml 缺失（新扁平发布源已不发布该文件）—— agent 表保持原状（沿用旧库数据）")
    if ag_data:
        ag_rows = []
        for aid_str, ad in ag_data.items():
            agent_id = int(aid_str) if not isinstance(aid_str, int) else aid_str
            corp_id = ad.get("corporationID")
            div_id = ad.get("divisionID")
            level = ad.get("level")
            loc_id = ad.get("locationID")
            quality = ad.get("quality")
            ag_rows.append(
                (
                    agent_id,
                    int(corp_id) if corp_id is not None else None,
                    int(div_id) if div_id is not None else None,
                    int(level) if level is not None else None,
                    int(loc_id) if loc_id is not None else None,
                    int(quality) if quality is not None else None,
                )
            )
        if ag_rows:
            async with _ref_db() as db:
                for i in range(0, len(ag_rows), BATCH_SIZE):
                    await db.executemany(
                        "INSERT OR REPLACE INTO agent (agent_id, corporation_id, division_id, level, location_id, quality) VALUES (?, ?, ?, ?, ?, ?)",
                        ag_rows[i : i + BATCH_SIZE],
                    )
                await db.commit()
            log.info(f"agent 写入完成 ({len(ag_rows)} 条)")
