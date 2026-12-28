"""
蓝图数据拉取 — 从 SDE 解析 blueprints.yaml

流程：
  1. 检查本地缓存 data/blueprints.yaml 是否存在
  2. 若不存在 → 下载 SDE zip(~112MB)，提取 blueprints.yaml 并缓存
  3. 解析 YAML → 写入 blueprint_* 表
  4. 后续打包分发时：带上 reference.db 即可（表已填充），无需重新下载

首次拉取需要下载一次，后续跳过。
"""

import asyncio
import os
import sqlite3
import zipfile

import aiosqlite
import yaml
from tqdm import tqdm

from core.logger import log
from core.paths import blueprint_db_path

DATABASE_PATH = blueprint_db_path()
_INITIAL_DATABASE_PATH = DATABASE_PATH


def _db_path() -> str:
    return DATABASE_PATH if DATABASE_PATH != _INITIAL_DATABASE_PATH else blueprint_db_path()


CACHE_DIR = os.path.join(os.path.dirname(DATABASE_PATH), "..", "data")
CACHE_FILE = os.path.join(CACHE_DIR, "blueprints.yaml")
SDE_ZIP_PATH = os.path.join(CACHE_DIR, "sde.zip")  # 与 sde_cache.py 共享的 zip 缓存


CREATE_TABLES_SQL = """
    CREATE TABLE IF NOT EXISTS blueprint_activities (
        blueprint_type_id INTEGER,
        activity TEXT,
        time INTEGER,
        max_production_limit INTEGER DEFAULT 1,
        PRIMARY KEY (blueprint_type_id, activity)
    );
    CREATE TABLE IF NOT EXISTS blueprint_materials (
        blueprint_type_id INTEGER,
        activity TEXT,
        material_type_id INTEGER,
        quantity INTEGER,
        wastefactor INTEGER DEFAULT 10,
        PRIMARY KEY (blueprint_type_id, activity, material_type_id)
    );
    CREATE TABLE IF NOT EXISTS blueprint_products (
        blueprint_type_id INTEGER,
        activity TEXT,
        product_type_id INTEGER,
        quantity INTEGER DEFAULT 1,
        probability REAL DEFAULT 1.0,
        PRIMARY KEY (blueprint_type_id, activity, product_type_id)
    );
    CREATE TABLE IF NOT EXISTS blueprint_skills (
        blueprint_type_id INTEGER,
        activity TEXT,
        skill_type_id INTEGER,
        level INTEGER,
        PRIMARY KEY (blueprint_type_id, activity, skill_type_id)
    );
"""


async def create_tables(db: aiosqlite.Connection):
    await db.executescript(CREATE_TABLES_SQL)
    # 新库直接带上查找索引（老库由 bp v2→v3 迁移补，两处共用同一份定义）
    from services.storage.blueprint_reader import blueprint_index_sql

    for sql in blueprint_index_sql():
        await db.execute(sql)
    await db.commit()


def _extract_blueprints_yaml() -> str:
    """从共享 SDE zip 提取 blueprints.yaml 写入缓存，返回缓存文件路径。"""
    from services.importers.sde_cache import extract_zip_member_atomic

    with zipfile.ZipFile(SDE_ZIP_PATH, "r") as zf:
        candidates = [p for p in zf.namelist() if p.endswith("blueprints.yaml")]
        if not candidates:
            raise FileNotFoundError("SDE 包中未找到 blueprints.yaml")
        yaml_path = candidates[0]
        log.info(f"找到: {yaml_path}")
        size = extract_zip_member_atomic(zf, yaml_path, CACHE_FILE)
    log.info(f"缓存已保存: {CACHE_FILE} ({size / 1024 / 1024:.1f} MB)")
    return CACHE_FILE


async def ensure_cache(progress_cb=None) -> str:
    """
    确保 blueprints.yaml 缓存文件存在。
    返回缓存文件路径。
    """
    os.makedirs(CACHE_DIR, exist_ok=True)

    if os.path.exists(CACHE_FILE):
        # 缓存比 SDE zip 旧 → 重新提取：否则从旧源切到新扁平源（或 SDE build 更新）后，
        # 仍会拿上一版 blueprints.yaml 解析（行数闸门 `>1000` 还会让整步跳过）。
        try:
            # 只在 zip 确实存在时比 mtime；检测/读取阶段的 OSError（文件恰被换源清理）视作「无 zip」
            zip_newer = os.path.exists(SDE_ZIP_PATH) and os.path.getmtime(SDE_ZIP_PATH) > os.path.getmtime(CACHE_FILE)
        except OSError:
            zip_newer = False
        if not zip_newer:
            size = os.path.getsize(CACHE_FILE)
            log.info(f"使用本地缓存: {CACHE_FILE} ({size / 1024 / 1024:.1f} MB)")
            return CACHE_FILE
        log.info("blueprints.yaml 缓存早于 SDE zip（换源/升级），重新提取")

    # 复用共享的 SDE zip（items 等步骤已下载），避免重复下载 112MB
    if os.path.exists(SDE_ZIP_PATH):
        log.info("复用共享 SDE zip，提取 blueprints.yaml...")
        return _extract_blueprints_yaml()

    # 复用 sde_cache 的下载函数（单飞锁 + 断点续传 + 流式写盘），不重复实现下载
    from services.importers.sde_cache import ensure_sde_zip

    await ensure_sde_zip(progress_cb)
    return _extract_blueprints_yaml()


def parse_activities(bp_id: int, bp_data: dict):
    max_limit = bp_data.get("maxProductionLimit", 1)
    activities_rows = []
    materials_rows = []
    products_rows = []
    skills_rows = []

    for activity, detail in bp_data.get("activities", {}).items():
        activities_rows.append((bp_id, activity, detail.get("time", 0), max_limit))

        for mat in detail.get("materials", []):
            materials_rows.append((bp_id, activity, mat["typeID"], mat["quantity"], mat.get("wasteFactor", 10)))

        for prod in detail.get("products", []):
            products_rows.append(
                (
                    bp_id,
                    activity,
                    prod["typeID"],
                    prod.get("quantity", 1),
                    prod.get("probability", 1.0),
                )
            )

        for skill in detail.get("skills", []):
            skills_rows.append((bp_id, activity, skill["typeID"], skill["level"]))

    return activities_rows, materials_rows, products_rows, skills_rows


def _load_blueprints_yaml(path: str, loader) -> dict:
    """同步解析 blueprints.yaml（在 to_thread 中运行，避免阻塞事件循环）。"""
    with open(path, encoding="utf-8") as f:
        return yaml.load(f, Loader=loader) or {}


async def run_blueprint_update(progress_cb=None):
    os.makedirs(CACHE_DIR, exist_ok=True)

    try:
        async with aiosqlite.connect(_db_path(), timeout=30) as db:
            cursor = await db.execute("SELECT COUNT(*) FROM blueprint_activities")
            row = await cursor.fetchone()
            if row and row[0] > 1000:
                log.info(f"蓝图数据已就绪 ({row[0]} 条活动记录)，跳过")
                # 02-03 A 段：就绪 ≠ 新鲜。旧 SDE 源已冻结，这里检查官方 build 并告警
                # （只告警不重导：新发布源布局适配属 B 段）。
                try:
                    from services.importers.sde_cache import warn_if_sde_stale

                    await warn_if_sde_stale()
                except Exception:
                    log.exception("SDE 新鲜度检查失败（不影响蓝图初始化）")
                if progress_cb:
                    progress_cb(100, "蓝图数据已就绪")
                return
    except sqlite3.OperationalError:
        pass  # 表不存在，继续创建

    # 确保表存在
    if progress_cb:
        progress_cb(5, "创建表结构")
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await create_tables(db)

    if progress_cb:
        progress_cb(10, "获取 blueprints.yaml")

    def _dl_progress(pct: int, msg: str):
        # SDE 下载 0-99 映射到 10-14（下载只占蓝图步骤前段，主体是解析+写入 15-95）
        if progress_cb:
            progress_cb(10 + int(pct * 0.05), msg)

    yaml_path = await ensure_cache(_dl_progress)

    # 解析 YAML（CSafeLoader 加速 + to_thread 不阻塞事件循环）
    log.info("解析 YAML...")
    if progress_cb:
        progress_cb(15, "解析 YAML")
    _Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    blueprints = await asyncio.to_thread(_load_blueprints_yaml, yaml_path, _Loader)

    if not isinstance(blueprints, dict):
        raise ValueError(f"期望 dict，实际为 {type(blueprints)}")
    log.info(f"共 {len(blueprints)} 个蓝图，写入数据库...")

    # 单事务全量写入，避免中途中断后留下 >1000 行半成品触发下次永久跳过
    batch_size = 200
    bp_items = list(blueprints.items())
    total = len(bp_items)

    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        try:
            for i in tqdm(range(0, total, batch_size), desc="蓝图"):
                batch = bp_items[i : i + batch_size]
                for bp_id_str, bp_data in batch:
                    bp_id = int(bp_id_str)
                    a_rows, m_rows, p_rows, s_rows = parse_activities(bp_id, bp_data)
                    for rows, table in [
                        (a_rows, "blueprint_activities"),
                        (m_rows, "blueprint_materials"),
                        (p_rows, "blueprint_products"),
                        (s_rows, "blueprint_skills"),
                    ]:
                        if rows:
                            placeholders = ",".join("?" * len(rows[0]))
                            await db.executemany(
                                f"INSERT OR REPLACE INTO {table} VALUES ({placeholders})",
                                rows,
                            )
                if progress_cb:
                    done = min(i + len(batch), total)
                    progress_cb(15 + int(done / max(total, 1) * 80), f"写入蓝图 {done}/{total}")
            await db.commit()
        except Exception:
            await db.rollback()
            raise

    # 统计
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        for t in ["blueprint_activities", "blueprint_materials", "blueprint_products", "blueprint_skills"]:
            cursor = await db.execute(f"SELECT COUNT(*) FROM {t}")
            row = await cursor.fetchone()
            log.info(f"  {t}: {row[0]}")

    log.info("完成！缓存文件可保留用于后续重建，打包时只带 reference.db 即可。")

    # 蓝图名称补拉已移至 sde_data 步骤（run_item_data）：
    # 它需 item 表（items 步骤）与 blueprint 表（本步骤）都就绪后才执行。
    if progress_cb:
        progress_cb(100, "蓝图数据完成")


if __name__ == "__main__":
    asyncio.run(run_blueprint_update())
