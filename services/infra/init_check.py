"""
数据初始化检测 — 检查各组件是否已就绪
"""

import os
import sqlite3
from contextlib import closing
from urllib.parse import quote

from core.logger import log
from core.paths import blueprint_db_path, market_db_path, reference_db_path, user_db_path

_DEFAULT_REF_DB_PATH = reference_db_path()
_DEFAULT_MKT_DB_PATH = market_db_path()
_DEFAULT_BP_DB_PATH = blueprint_db_path()
_DEFAULT_USR_DB_PATH = user_db_path()
REF_DB_PATH = _DEFAULT_REF_DB_PATH
MKT_DB_PATH = _DEFAULT_MKT_DB_PATH
BP_DB_PATH = _DEFAULT_BP_DB_PATH
USR_DB_PATH = _DEFAULT_USR_DB_PATH


def _ref_db_path() -> str:
    return REF_DB_PATH if REF_DB_PATH != _DEFAULT_REF_DB_PATH else reference_db_path()


def _mkt_db_path() -> str:
    return MKT_DB_PATH if MKT_DB_PATH != _DEFAULT_MKT_DB_PATH else market_db_path()


def _bp_db_path() -> str:
    return BP_DB_PATH if BP_DB_PATH != _DEFAULT_BP_DB_PATH else blueprint_db_path()


def _user_db_path() -> str:
    return USR_DB_PATH if USR_DB_PATH != _DEFAULT_USR_DB_PATH else user_db_path()


# item 表「已填名称」达到该数量即视为完整（typeIDs.yaml 全集约 4~5 万条）。
# 初始化检测(getitems 跳过判定)共用此阈值，避免 1万~5万区间重复拉取。
ITEMS_NAMED_READY = 50000


def _open_readonly(db_path: str) -> sqlite3.Connection | None:
    """以只读 URI 打开已存在的 SQLite 库；文件不存在返回 None，避免创建 0 字节空库。"""
    if not db_path or not os.path.exists(db_path):
        return None
    uri_path = quote(os.path.abspath(db_path).replace("\\", "/"), safe="/:")
    return sqlite3.connect(f"file:{uri_path}?mode=ro", uri=True, timeout=30.0)


def check_items() -> int:
    """返回 item 表中 **已填写名称** 的行数，<ITEMS_NAMED_READY 视为未初始化"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM item WHERE en_name IS NOT NULL AND en_name != ''")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("item 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_item_names_ratio() -> float:
    """返回 item 表中缺名的比例（0~1），< 5% 视为可接受"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 1.0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM item")
            total = int(c.fetchone()[0])
            if total < ITEMS_NAMED_READY:
                return 1.0
            c.execute("SELECT COUNT(*) FROM item WHERE en_name IS NULL OR en_name = ''")
            missing = int(c.fetchone()[0])
            return missing / max(total, 1)
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("item 表未建/查询失败，按默认值继续", exc_info=True)
        return 1.0


def check_prices() -> int:
    """返回 market_prices 行数"""
    try:
        conn = _open_readonly(_mkt_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM market_prices")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("market_prices 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_blueprints() -> int:
    """返回 blueprint_activities 行数，>1000 视为已初始化"""
    try:
        conn = _open_readonly(_bp_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='blueprint_activities'")
            if not c.fetchone():
                return 0
            c.execute("SELECT COUNT(*) FROM blueprint_activities")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("blueprint_activities 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_blueprint_names() -> int:
    """返回蓝图 type_id 在 item 表中缺名的数量"""
    ref_path = _ref_db_path()
    bp_path = _bp_db_path()
    if not os.path.exists(ref_path) or not os.path.exists(bp_path):
        return 9999
    try:
        conn = _open_readonly(ref_path)
        if conn is None:
            return 9999
        with closing(conn):
            bp_uri = quote(os.path.abspath(bp_path).replace("\\", "/"), safe="/:")
            conn.execute(f"ATTACH DATABASE 'file:{bp_uri}?mode=ro' AS bp")
            c = conn.cursor()
            c.execute(
                "SELECT COUNT(*) FROM item"
                " WHERE (zh_name IS NULL OR zh_name = '')"
                " AND type_id IN (SELECT DISTINCT blueprint_type_id FROM bp.blueprint_activities)"
            )
            row = c.fetchone()
            return int(row[0]) if row else 0
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("蓝图库未建/查询失败，按默认值继续", exc_info=True)
        return 9999  # 无法判断时视为未就绪


def check_implants() -> int:
    """返回 item_dogma 行数，>30 视为已初始化（32 个工业/发明植入体有 dogma）。"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='item_dogma'")
            if not c.fetchone():
                return 0
            c.execute("SELECT COUNT(*) FROM item_dogma")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("item_dogma 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_market_tree() -> int:
    """返回 market_tree 行数，>500 视为已初始化"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='market_tree'")
            if not c.fetchone():
                return 0
            c.execute("SELECT COUNT(*) FROM market_tree")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("market_tree 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_industry() -> int:
    """返回 industry_system_costs 行数，>100 视为已初始化"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='industry_system_costs'")
            if not c.fetchone():
                return 0
            c.execute("SELECT COUNT(*) FROM industry_system_costs")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("industry 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_icons() -> tuple[int, int]:
    """返回 (已缓存/免下载数, 总数)，缓存达到 80% 视为已初始化

    缓存目录不存在时 cached=0，但 total 仍按 item 表统计——否则目录不存在
    (0 >= 0) 会被 check_all 误判为图标已就绪，导致初始化从不下载图标。
    """
    from core.paths import icon_cache_dir

    cache_dir = icon_cache_dir()
    cached = 0
    noicon = 0
    if os.path.exists(cache_dir):
        cached = len([f for f in os.listdir(cache_dir) if f.endswith(".png")])
        noicon = len([f for f in os.listdir(cache_dir) if f.endswith(".noicon")])
        from services.infra.icon_seed_bootstrap import count_dedup_cached_types

        cached = max(cached, count_dedup_cached_types(cache_dir))
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            total = 0
        else:
            with closing(conn):
                c = conn.cursor()
                c.execute("SELECT COUNT(*) FROM item WHERE market_group_id IS NOT NULL AND market_group_id > 0")
                total = c.fetchone()[0]
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("item 表未建/查询失败，按默认值继续", exc_info=True)
        total = 0
    return cached + noicon, max(total, 1)


def check_meta_groups() -> int:
    """返回 meta_group 表行数"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM meta_group")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("meta_group 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_type_materials() -> int:
    """返回 reprocessing_materials 表行数"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM reprocessing_materials")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("reprocessing_materials 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_dogma_attrs() -> int:
    """返回 dogma_attribute 表行数"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM dogma_attribute")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("dogma_attribute 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_stations() -> int:
    """返回 station 表行数"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM station")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("station 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_universe() -> int:
    """返回 solar_system 表行数，>0 视为 universe 星系数据已加载。

    用于 sde_data 就绪判定：星系表（星系搜索/机库星系成本依赖）有行才说明
    SDE universe 扩展数据成功写入，否则已有库永远不触发 sde_data 步骤重跑。
    判据与星系搜索一致（solar_system），避免「初始化显示完成但星系表空」的矛盾。
    """
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='solar_system'")
            if not c.fetchone():
                return 0
            c.execute("SELECT COUNT(*) FROM solar_system")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("solar_system 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_structure_rigs() -> int:
    """返回 structure_rigs 行数，>80 视为改件加成已初始化"""
    try:
        conn = _open_readonly(_ref_db_path())
        if conn is None:
            return 0
        with closing(conn):
            c = conn.cursor()
            c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='structure_rigs'")
            if not c.fetchone():
                return 0
            c.execute("SELECT COUNT(*) FROM structure_rigs")
            return int(c.fetchone()[0])
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("structure_rigs 表未建/查询失败，按默认值继续", exc_info=True)
        return 0


def check_schema() -> bool:
    """检查已存在的库的 schema 版本是否匹配预期

    不存在的库视为「待初始化」（由 init 流程创建），不阻塞启动检查。
    库文件存在但版本读取失败（损坏/不可读）→ 判为未就绪，触发修复，
    避免「有文件但读不出版本」被静默跳过、误判 schema 就绪。
    """
    from services.infra.schema_migrations import DB_SCHEMA_VERSIONS, get_db_version

    path_map = {
        "ref": _ref_db_path(),
        "mkt": _mkt_db_path(),
        "user": _user_db_path(),
        "bp": _bp_db_path(),
    }
    try:
        for alias, expected in DB_SCHEMA_VERSIONS.items():
            db_path = path_map.get(alias)
            if not db_path or not os.path.exists(db_path):
                continue  # 库不存在 → 待初始化
            if get_db_version(alias) != expected:
                return False
        return True
    except Exception:
        # 吞的是「库未建/表缺失」等预期内异常：初始化检查用默认值表示未就绪，debug 级别避免每次启动刷屏
        log.debug("schema 版本读取失败，按默认值继续", exc_info=True)
        return False


def check_all() -> dict:
    """返回各组件状态 { "items": bool, "price_baseline": bool, "blueprints": bool, ... }

    注意：价格完整订单簿不属于初始化职责（由主窗口后台更新），
    此处仅以 market_prices 是否有数据判定「价格基础数据」步骤就绪。

    步骤拆分（加速并行）：
      - blueprints 主体：只写 blueprint 表（仅需 SDE zip），可与 items 并行；
        蓝图名称补拉（依赖 item 表）并入 sde_data。
      - sde_core：SDE 扩展数据中不依赖 item 表的部分（universe/stations/dogma/materials），
        仅需 SDE zip，可与 items 并行。
      - sde_data：依赖 item 表的部分（meta_groups/categories 写 item 表 + 蓝图名称补拉）。
    """
    cached, total = check_icons()
    return {
        "schema": check_schema(),
        "items": check_items() >= ITEMS_NAMED_READY and check_item_names_ratio() < 0.05 and check_market_tree() > 500,
        "price_baseline": check_prices() > 0,
        "blueprints": check_blueprints() >= 1000,
        "implants": check_implants() > 30,
        "icons": total > 1 and cached >= int(total * 0.8),
        "industry": check_industry() > 100,
        "rigs": check_structure_rigs() > 80,
        "sde_core": (
            check_type_materials() > 0 and check_dogma_attrs() > 0 and check_stations() > 0 and check_universe() > 0
        ),
        "sde_data": check_meta_groups() > 0 and check_blueprint_names() < 100,
    }


def missing_count() -> int:
    """返回未就绪的组件数量"""
    status = check_all()
    return sum(1 for v in status.values() if not v)
