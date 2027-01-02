"""
SDE 扩展数据加载器 — 将 16 个新表写入 reference.db

功能:
  - metaGroups.yaml         → meta_group 表 + item.meta_group_id
  - categories.yaml         → category 表 + item.category_id (via groupIDs.yaml)
  - typeMaterials.yaml      → reprocessing_materials 表
  - dogmaAttributes.yaml    → dogma_attribute 表
  - dogmaEffects.yaml       → dogma_effect 表
  - iconIDs.yaml            → icon_ids 表
  - staStations.yaml        → station 表（详见 sde_loader_universe）
  - stationOperations.yaml  → station_operation 表
  - operationServices.yaml  → station_operation_service 表
  - stationServices.yaml    → station_service 表
  - researchAgents.yaml     → research_agent 表
  - npcCorporations.yaml    → npc_corporation 表
  - agents.yaml             → agent 表
  - universe/               → solar_system 表（星系名/安全等级/区域归属）
"""

import asyncio
from contextlib import asynccontextmanager

import aiosqlite

from core.logger import log
from core.paths import reference_db_path
from services.importers.sde_cache import (
    SDE_ZIP_PATH,
    ensure_sde_cache,
    ensure_sde_zip,
    ensure_universe_cache,
    load_universe_geo,
    load_yaml_async,
)
from services.importers.sde_loader_universe import (
    _SYSTEM_GEO_UPDATE_SQL,
    _SYSTEM_REGION_UPDATE_SQL,
    _backfill_universe_region_ids,
    _ensure_region_zh_column,
    _region_backfill_rows,
    _solar_system_columns,
    _station_rows,
    write_region_names,
    write_research,
    write_stations,
    write_universe,
)
from services.infra.db_locks import get_db_write_lock

DATABASE_PATH = reference_db_path()
BATCH_SIZE = 500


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


REFERENCE_TABLE_DDLS: tuple[str, ...] = (
    "CREATE TABLE IF NOT EXISTS meta_group (meta_group_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT)",
    "CREATE TABLE IF NOT EXISTS reprocessing_materials (type_id INTEGER NOT NULL, material_type_id INTEGER NOT NULL, quantity INTEGER NOT NULL, PRIMARY KEY (type_id, material_type_id))",
    "CREATE TABLE IF NOT EXISTS dogma_attribute (attribute_id INTEGER PRIMARY KEY, name TEXT, display_name TEXT, unit_id INTEGER, icon_id INTEGER)",
    "CREATE TABLE IF NOT EXISTS dogma_effect (effect_id INTEGER PRIMARY KEY, effect_name TEXT, description TEXT, icon_id INTEGER)",
    "CREATE TABLE IF NOT EXISTS icon_ids (icon_id INTEGER PRIMARY KEY, icon_file TEXT, description TEXT)",
    "CREATE TABLE IF NOT EXISTS category (category_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT)",
    "CREATE TABLE IF NOT EXISTS station (station_id INTEGER PRIMARY KEY, station_name TEXT, solar_system_id INTEGER, operation_id INTEGER, station_type_id INTEGER, corporation_id INTEGER)",
    "CREATE TABLE IF NOT EXISTS station_operation (operation_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT)",
    "CREATE TABLE IF NOT EXISTS station_operation_service (operation_id INTEGER, service_id INTEGER, PRIMARY KEY (operation_id, service_id))",
    "CREATE TABLE IF NOT EXISTS station_service (service_id INTEGER PRIMARY KEY, service_name TEXT)",
    "CREATE TABLE IF NOT EXISTS research_agent (agent_id INTEGER PRIMARY KEY, corporation_id INTEGER, skill_type_id INTEGER, research_cost_modifier REAL)",
    "CREATE TABLE IF NOT EXISTS npc_corporation (corporation_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT)",
    "CREATE TABLE IF NOT EXISTS npc_corporation_trade (corporation_id INTEGER NOT NULL, type_id INTEGER NOT NULL, PRIMARY KEY (corporation_id, type_id))",
    "CREATE TABLE IF NOT EXISTS agent (agent_id INTEGER PRIMARY KEY, corporation_id INTEGER, division_id INTEGER, level INTEGER, location_id INTEGER, quality INTEGER)",
    REGION_TABLE_DDL,
    "CREATE TABLE IF NOT EXISTS constellation (constellation_id INTEGER PRIMARY KEY, constellation_name TEXT, region_id INTEGER)",
    SOLAR_SYSTEM_TABLE_DDL,
    STARGATE_TABLE_DDL,
)


async def initialize_database():
    """创建 16 个新表 + item 表新增列"""
    async with _ref_db() as db:
        for sql in REFERENCE_TABLE_DDLS:
            await db.execute(sql)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_npc_corp_trade_type ON npc_corporation_trade(type_id)")
        for col, col_type in [("meta_group_id", "INTEGER"), ("category_id", "INTEGER"), ("base_price", "REAL")]:
            try:
                await db.execute(f"ALTER TABLE item ADD COLUMN {col} {col_type}")
            except aiosqlite.OperationalError as e:
                if "duplicate column" not in str(e).lower():
                    log.info("item.%s 补列跳过：%s", col, e)
        from services.infra.item_kind import item_name_index_sql

        cur = await db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='item'")
        if await cur.fetchone():
            for idx_sql in item_name_index_sql():
                await db.execute(idx_sql)
        await db.commit()
    log.info("SDE 扩展数据库表结构已初始化")


async def write_meta_groups():
    """写入 meta_group 表 + 更新 item.meta_group_id"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM meta_group")
        meta_count = (await c.fetchone())[0]
        c = await db.execute("SELECT COUNT(*) FROM item WHERE meta_group_id IS NOT NULL")
        item_meta_count = (await c.fetchone())[0]
        if meta_count > 0 and item_meta_count > 10000:
            log.info("meta_group 已就绪，跳过")
            return

    data = await load_yaml_async("metaGroups.yaml")
    if not data:
        log.warning("metaGroups.yaml 为空，跳过")
        return

    rows = []
    for sid, item_data in data.items():
        mgid = int(sid) if not isinstance(sid, int) else sid
        nd = item_data.get("nameID") or item_data.get("name") or {}
        en = (nd.get("en") or "") if isinstance(nd, dict) else ""
        zh = (nd.get("zh") or "") if isinstance(nd, dict) else ""
        rows.append((mgid, en, zh))

    if rows:
        async with _ref_db() as db:
            for i in range(0, len(rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO meta_group (meta_group_id, en_name, zh_name) VALUES (?, ?, ?)",
                    rows[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(f"meta_group 写入完成 ({len(rows)} 条)")

    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM item WHERE meta_group_id IS NOT NULL")
        if (await c.fetchone())[0] > 10000:
            log.info("item.meta_group_id 已就绪，跳过")
            return

    type_ids = await load_yaml_async("typeIDs.yaml")
    if not type_ids:
        return

    updates = []
    base_price_updates = []
    for tid_str, tdata in type_ids.items():
        tid = int(tid_str) if not isinstance(tid_str, int) else tid_str
        mgid = tdata.get("metaGroupID")
        if mgid is not None:
            updates.append((int(mgid), tid))
        bp = tdata.get("basePrice")
        if bp is not None:
            base_price_updates.append((float(bp), tid))

    if updates or base_price_updates:
        async with _ref_db() as db:
            for i in range(0, len(updates), BATCH_SIZE):
                await db.executemany(
                    "UPDATE item SET meta_group_id = ? WHERE type_id = ?",
                    updates[i : i + BATCH_SIZE],
                )
            for i in range(0, len(base_price_updates), BATCH_SIZE):
                await db.executemany(
                    "UPDATE item SET base_price = ? WHERE type_id = ?",
                    base_price_updates[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(
            "item.meta_group_id (%s 条) 与 base_price (%s 条) 更新完成",
            len(updates),
            len(base_price_updates),
        )


async def write_type_materials():
    """写入 reprocessing_materials 表"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM reprocessing_materials")
        if (await c.fetchone())[0] > 0:
            log.info("reprocessing_materials 已就绪，跳过")
            return

    data = await load_yaml_async("typeMaterials.yaml")
    if not data:
        log.warning("typeMaterials.yaml 为空，跳过")
        return

    rows = []
    for tid_str, tdata in data.items():
        tid = int(tid_str) if not isinstance(tid_str, int) else tid_str
        materials = tdata.get("materials", []) or []
        for mat in materials:
            rows.append((tid, mat.get("materialTypeID", 0), mat.get("quantity", 0)))

    if rows:
        async with _ref_db() as db:
            for i in range(0, len(rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO reprocessing_materials (type_id, material_type_id, quantity) VALUES (?, ?, ?)",
                    rows[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(f"reprocessing_materials 写入完成 ({len(rows)} 条)")
    else:
        log.info("reprocessing_materials 无数据")


async def write_dogma_attributes():
    """写入 dogma_attribute 表"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM dogma_attribute")
        if (await c.fetchone())[0] > 500:
            log.info("dogma_attribute 已就绪，跳过")
            return

    data = await load_yaml_async("dogmaAttributes.yaml")
    if not data:
        log.warning("dogmaAttributes.yaml 为空，跳过")
        return

    rows = []
    for aid_str, adata in data.items():
        attribute_id = int(aid_str) if not isinstance(aid_str, int) else aid_str
        name = adata.get("name", "") or ""
        display_name = adata.get("displayName") or adata.get("name") or ""
        unit_id = adata.get("unitID")
        icon_id = adata.get("iconID")
        rows.append((attribute_id, name, display_name, unit_id, icon_id))

    if rows:
        async with _ref_db() as db:
            for i in range(0, len(rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO dogma_attribute (attribute_id, name, display_name, unit_id, icon_id) VALUES (?, ?, ?, ?, ?)",
                    rows[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(f"dogma_attribute 写入完成 ({len(rows)} 条)")


async def write_icon_ids():
    """写入 icon_ids 表"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM icon_ids")
        if (await c.fetchone())[0] > 0:
            log.info("icon_ids 已就绪，跳过")
            return

    data = await load_yaml_async("iconIDs.yaml")
    if not data:
        log.warning("iconIDs.yaml 为空，跳过")
        return

    rows = []
    for iid_str, idata in data.items():
        icon_id = int(iid_str) if not isinstance(iid_str, int) else iid_str
        icon_file = idata.get("iconFile", "") or ""
        description = idata.get("description", "") or ""
        rows.append((icon_id, icon_file, description))

    if rows:
        async with _ref_db() as db:
            for i in range(0, len(rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO icon_ids (icon_id, icon_file, description) VALUES (?, ?, ?)",
                    rows[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(f"icon_ids 写入完成 ({len(rows)} 条)")


async def write_categories():
    """写入 category 表 + 更新 item.category_id"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM category")
        category_count = (await c.fetchone())[0]
        c = await db.execute("SELECT COUNT(*) FROM item WHERE category_id IS NOT NULL")
        item_category_count = (await c.fetchone())[0]
        if category_count > 0 and item_category_count > 50000:
            log.info("category 已就绪，跳过")
            return

    data = await load_yaml_async("categories.yaml")
    if not data:
        log.warning("categories.yaml 为空，跳过")
        return

    rows = []
    for sid, item_data in data.items():
        cid = int(sid) if not isinstance(sid, int) else sid
        nd = item_data.get("nameID") or item_data.get("name") or {}
        en = (nd.get("en") or "") if isinstance(nd, dict) else ""
        zh = (nd.get("zh") or "") if isinstance(nd, dict) else ""
        rows.append((cid, en, zh))

    if rows:
        async with _ref_db() as db:
            for i in range(0, len(rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO category (category_id, en_name, zh_name) VALUES (?, ?, ?)",
                    rows[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(f"category 写入完成 ({len(rows)} 条)")

    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM item WHERE category_id IS NOT NULL")
        if (await c.fetchone())[0] > 50000:
            log.info("item.category_id 已就绪，跳过")
            return

    groups = await load_yaml_async("groupIDs.yaml")
    if not groups:
        return

    group_to_cat = {}
    for gid_str, gdata in groups.items():
        gid = int(gid_str) if not isinstance(gid_str, int) else gid_str
        cat_id = gdata.get("categoryID")
        if cat_id is not None:
            group_to_cat[gid] = int(cat_id)

    if group_to_cat:
        updates = [(cat_id, gid) for gid, cat_id in group_to_cat.items()]
        async with _ref_db() as db:
            await db.execute("CREATE INDEX IF NOT EXISTS idx_item_group_id ON item(group_id)")
            for i in range(0, len(updates), BATCH_SIZE):
                await db.executemany(
                    "UPDATE item SET category_id = ? WHERE group_id = ?",
                    updates[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(f"item.category_id 更新完成 ({len(updates)} 个 group 映射)")


async def write_dogma_effects():
    """写入 dogma_effect 表"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM dogma_effect")
        if (await c.fetchone())[0] > 500:
            log.info("dogma_effect 已就绪，跳过")
            return

    data = await load_yaml_async("dogmaEffects.yaml")
    if not data:
        log.warning("dogmaEffects.yaml 为空，跳过")
        return

    rows = []
    for eid_str, edata in data.items():
        effect_id = int(eid_str) if not isinstance(eid_str, int) else eid_str
        effect_name = edata.get("effectName") or edata.get("name") or ""
        description = edata.get("description", "") or ""
        icon_id = edata.get("iconID")
        rows.append((effect_id, effect_name, description, icon_id))

    if rows:
        async with _ref_db() as db:
            for i in range(0, len(rows), BATCH_SIZE):
                await db.executemany(
                    "INSERT OR REPLACE INTO dogma_effect (effect_id, effect_name, description, icon_id) VALUES (?, ?, ?, ?)",
                    rows[i : i + BATCH_SIZE],
                )
            await db.commit()
        log.info(f"dogma_effect 写入完成 ({len(rows)} 条)")


# 不依赖 item 表的部分（仅需 SDE zip，可与 items 的下载/typeIDs 解析并行）
CORE_WRITERS = [
    ("write_type_materials", write_type_materials),
    ("write_dogma_attributes", write_dogma_attributes),
    ("write_dogma_effects", write_dogma_effects),
    ("write_icon_ids", write_icon_ids),
    ("write_stations", write_stations),
    ("write_research", write_research),
    ("write_universe", write_universe),
    ("write_region_names", write_region_names),
]

# 依赖 item 表的部分（必须等 items 写完 item 表后执行）
ITEM_WRITERS = [
    ("write_meta_groups", write_meta_groups),
    ("write_categories", write_categories),
]


async def _run_writers(writers, progress_cb):
    """逐表写入（单表失败不影响其他）"""
    for i, (name, func) in enumerate(writers):
        if progress_cb:
            pct = 15 + int(i / max(len(writers), 1) * 75)
            progress_cb(pct, f"写入 {name}...")
        try:
            if name == "write_universe":
                await func(progress_cb=progress_cb)
            else:
                await func()
            log.info(f"[OK] {name} 完成")
        except Exception as e:
            log.error(f"[FAIL] {name}: {e}", exc_info=True)


async def run_core(progress_cb=None):
    """SDE 扩展数据（不依赖 item 表）— universe/stations/research/dogma/materials。"""
    if progress_cb:
        progress_cb(5, "确保 SDE 缓存就绪...")
    await ensure_sde_cache(progress_cb)
    await initialize_database()
    await _run_writers(CORE_WRITERS, progress_cb)
    if progress_cb:
        progress_cb(100, "SDE 扩展数据完成")


async def run_item_data(progress_cb=None):
    """SDE 扩展数据（依赖 item 表）— meta_groups/categories + 蓝图名称补拉。"""
    await _run_writers(ITEM_WRITERS, progress_cb)
    from services.importers.getitems import fill_missing_blueprint_names

    if progress_cb:
        progress_cb(95, "补拉蓝图名称")
    await fill_missing_blueprint_names()
    if progress_cb:
        progress_cb(100, "SDE 扩展数据完成")


async def main(progress_cb=None):
    """CLI/兼容入口：跑全部写入（含依赖 item 表的部分）。"""
    if progress_cb:
        progress_cb(5, "确保 SDE 缓存就绪...")
    await ensure_sde_cache(progress_cb)
    await initialize_database()
    await _run_writers(CORE_WRITERS + ITEM_WRITERS, progress_cb)
    from services.importers.getitems import fill_missing_blueprint_names

    if progress_cb:
        progress_cb(95, "补拉蓝图名称")
    await fill_missing_blueprint_names()
    if progress_cb:
        progress_cb(100, "SDE 扩展数据完成")
    log.info("SDE 扩展数据初始化完成")


__all__ = [
    "BATCH_SIZE",
    "CORE_WRITERS",
    "DATABASE_PATH",
    "ITEM_WRITERS",
    "SDE_ZIP_PATH",
    "_SYSTEM_GEO_UPDATE_SQL",
    "_SYSTEM_REGION_UPDATE_SQL",
    "_backfill_universe_region_ids",
    "_ensure_dict",
    "_ensure_region_zh_column",
    "_ref_db",
    "_region_backfill_rows",
    "_run_writers",
    "_solar_system_columns",
    "_station_rows",
    "ensure_sde_cache",
    "ensure_sde_zip",
    "ensure_universe_cache",
    "initialize_database",
    "load_universe_geo",
    "load_yaml_async",
    "main",
    "run_core",
    "run_item_data",
    "write_categories",
    "write_dogma_attributes",
    "write_dogma_effects",
    "write_icon_ids",
    "write_meta_groups",
    "write_region_names",
    "write_research",
    "write_stations",
    "write_type_materials",
    "write_universe",
]


if __name__ == "__main__":
    asyncio.run(main())
