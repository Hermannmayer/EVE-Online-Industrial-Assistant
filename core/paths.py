"""集中式路径管理 —— 兼容开发环境和 PyInstaller 打包环境

完整说明见 docs/dev/module-notes.md 的 core/paths.py 一节。
"""

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    """判断是否运行在 PyInstaller 打包后的环境中"""
    return getattr(sys, "frozen", False)


def app_root() -> str:
    """返回应用根目录（优先级：环境变量覆盖 > 打包环境 > 开发环境）

    开发环境：项目根目录（eve/）
    打包环境：exe 所在目录（dist/EVE商人助手/）
    环境变量 EVE_ASSISTANT_APP_ROOT：dev.py --fresh 用隔离目录模拟发行版开箱，
    所有派生路径（database/data 等）随之隔离，不污染开发仓库。
    """
    override = os.environ.get("EVE_ASSISTANT_APP_ROOT")
    if override:
        return override
    if is_frozen():
        # PyInstaller 打包后，exe 就在我们要的目录下
        return os.path.dirname(sys.executable)
    else:
        # 开发环境：取项目根目录（core/paths.py 的父目录的父目录）
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def database_dir() -> str:
    """数据库目录"""
    return os.path.join(app_root(), "database")


def database_path() -> str:
    """旧单库文件路径（迁移后保持兼容）"""
    return os.path.join(database_dir(), "items.db")


def reference_db_path() -> str:
    """参考数据库路径（item, industry_*, market_tree, item_dogma）"""
    return os.path.join(database_dir(), "reference.db")


def market_db_path() -> str:
    """市场价格数据库路径（market_prices, market_volume_snapshots）"""
    return os.path.join(database_dir(), "market.db")


def user_db_path() -> str:
    """用户数据数据库路径（hangars, inventory_items, production_plans, user_skills）"""
    return os.path.join(database_dir(), "user.db")


def blueprint_db_path() -> str:
    """蓝图数据库路径（blueprint_activities, blueprint_materials, blueprint_products, blueprint_skills）"""
    return os.path.join(database_dir(), "blueprint.db")


_DB_ALIAS_FUNCS = {
    "ref": reference_db_path,
    "reference": reference_db_path,
    "mkt": market_db_path,
    "market": market_db_path,
    "user": user_db_path,
    "bp": blueprint_db_path,
    "blueprint": blueprint_db_path,
}


def db_path(alias: str) -> str:
    """按库别名动态返回数据库文件路径（响应 EVE_ASSISTANT_APP_ROOT 变化）。

    参数:
        alias: 库别名，支持 'ref'/'reference'、'mkt'/'market'、'user'、'bp'/'blueprint'。
    返回:
        对应数据库文件的路径。
    异常:
        ValueError: 传入未知别名时抛出。
    """
    fn = _DB_ALIAS_FUNCS.get(alias)
    if fn is None:
        raise ValueError(f"Unknown database alias: {alias}")
    return fn()


def data_dir() -> str:
    """数据目录（图标缓存、搜索历史等）"""
    return os.path.join(app_root(), "data")


def icon_cache_dir() -> str:
    """图标缓存目录"""
    return os.path.join(data_dir(), "caches", "icons")


def progress_file() -> str:
    """更新进度文件路径"""
    return os.path.join(data_dir(), "update_progress.json")


def search_history_file() -> str:
    """搜索历史文件路径"""
    return os.path.join(data_dir(), "search_history.json")


def window_geometry_file() -> str:
    """窗口位置文件路径"""
    return os.path.join(data_dir(), "window_geometry.json")


def trade_cart_file() -> str:
    """贸易购物车文件路径（跨区域价差排行加入的候选）"""
    return os.path.join(data_dir(), "trade_cart.json")


def log_dir() -> Path:
    """日志目录（用户主目录 .eve-assistant 下，不随 exe 目录移动）"""
    return Path.home() / ".eve-assistant" / "logs"


def crashes_dir() -> Path:
    """崩溃转储目录（用户主目录 .eve-assistant 下，不随 exe 目录移动）"""
    return Path.home() / ".eve-assistant" / "crashes"


def ensure_dirs_exist():
    """确保所有必要目录存在（打包后首次运行时创建）"""
    os.makedirs(database_dir(), exist_ok=True)
    os.makedirs(data_dir(), exist_ok=True)
    os.makedirs(icon_cache_dir(), exist_ok=True)


# 兼容旧版直接引用
DB_PATH = database_path()
REF_DB_PATH = reference_db_path()
MKT_DB_PATH = market_db_path()
USR_DB_PATH = user_db_path()
BP_DB_PATH = blueprint_db_path()
ICON_DIR = icon_cache_dir()
