"""构建完全合成的演示数据集，公开 README 截图专用，零账号数据。

数据来源红线（三条）、硬闸门与用法见 docs/dev/implementation-notes.md 的「演示数据集」。
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
import tempfile
from pathlib import Path

# ════════════════════════════════════════════════════════════════
#  0. 预解析 --root 并把应用根目录指过去
#     **必须在 import core.paths 之前**：`core.paths` 的 DB/数据目录常量是
#     模块级求值的，晚一步就会指向真实仓库（那正是要避免的事）。
# ════════════════════════════════════════════════════════════════


def _argv_value(flag: str) -> str | None:
    """从 sys.argv 里取 `--flag value` / `--flag=value`（预解析用，早于 argparse）。"""
    argv = sys.argv
    for index, arg in enumerate(argv):
        if arg == flag and index + 1 < len(argv):
            return argv[index + 1]
        if arg.startswith(flag + "="):
            return arg.split("=", 1)[1]
    return None


_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEMO_ROOT = Path(
    _argv_value("--root") or os.environ.get("EVE_DEMO_ROOT") or (Path(tempfile.gettempdir()) / "eve-demo-root")
).resolve()
SOURCE_ROOT = Path(_argv_value("--source-root") or _PROJECT_ROOT).resolve()
SOURCE_DB_DIR = SOURCE_ROOT / "database"
SOURCE_DATA_DIR = SOURCE_ROOT / "data"

#: 演示根就是「应用根目录」—— 所有页面/服务读的都必须是它。
os.environ["EVE_ASSISTANT_APP_ROOT"] = str(DEMO_ROOT)

# 自检要 import 本仓库的 services/domain（真实服务共用一份口径），所以源码根必须在 sys.path 上。
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

# 控制台是 GBK：`⚠` 等字符会让 print 抛 UnicodeEncodeError（与 shell_snapshot.py 同一处理）。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")


# ════════════════════════════════════════════════════════════════
#  1. 常量：虚构名字 / 固定种子 / 行星级常量
# ════════════════════════════════════════════════════════════════

_DEMO_SEED = json.loads(
    (Path(__file__).resolve().parent.parent / "fixtures" / "demo_seed.json").read_text(encoding="utf-8")
)

SEED = int(_DEMO_SEED["seed"])

DEMO_LANG = (_argv_value("--lang") or os.environ.get("EVE_DEMO_LANG") or "zh-CN").strip()
IS_DEMO_EN = DEMO_LANG.lower().startswith("en")

DEMO_ISSUERS: tuple[tuple[int, str], ...]
if IS_DEMO_EN:
    CHAR_MAIN = "Demo Industrialist"
    CHAR_ALT = "Demo Trader"
    HANGAR_MAIN = "Demo Main Hangar"
    HANGAR_LINE = "Demo Production Line"
    HANGAR_REACTOR = "Demo Reactor"
    HANGAR_TRADE = "Demo Trade Hub"
    DEMO_ISSUERS = (
        (900000001, "Demo Logistics Corp"),
        (900000002, "Demo Freight Co"),
        (900000003, "Demo Mining Group"),
    )
else:
    CHAR_MAIN = str(_DEMO_SEED["characters"]["main"])
    CHAR_ALT = str(_DEMO_SEED["characters"]["alt"])
    HANGAR_MAIN = str(_DEMO_SEED["hangars"]["main"])
    HANGAR_LINE = str(_DEMO_SEED["hangars"]["line"])
    HANGAR_REACTOR = str(_DEMO_SEED["hangars"]["reactor"])
    HANGAR_TRADE = str(_DEMO_SEED["hangars"]["trade"])
    DEMO_ISSUERS = tuple((int(cid), str(name)) for cid, name in _DEMO_SEED["demo_issuers"])

CHAR_NAMES = (CHAR_MAIN, CHAR_ALT)

HUB_REGIONS: dict[str, int] = {str(k): int(v) for k, v in _DEMO_SEED["hub_regions"].items()}

MINERAL_TYPES: tuple[int, ...] = tuple(int(t) for t in _DEMO_SEED["mineral_types"])
PLEX_TYPE_ID = int(_DEMO_SEED["plex_type_id"])
BASE_PRICES: dict[int, float] = {int(k): float(v) for k, v in _DEMO_SEED["base_prices"].items()}

INDEX_KEYS = tuple(str(k) for k in _DEMO_SEED["index_keys"])
INDEX_TYPE_IDS = {str(k): int(v) for k, v in _DEMO_SEED["index_type_ids"].items()}

ASSET_DAYS = int(_DEMO_SEED["windows"]["asset_days"])
HISTORY_DAYS = int(_DEMO_SEED["windows"]["history_days"])
SNAPSHOT_DAYS = int(_DEMO_SEED["windows"]["snapshot_days"])

OUTLIER_SELL_VOLUME = int(_DEMO_SEED["depth_volumes"]["outlier_sell_volume"])
OUTLIER_BUY_VOLUME = int(_DEMO_SEED["depth_volumes"]["outlier_buy_volume"])
THICK_SELL_VOLUME = int(_DEMO_SEED["depth_volumes"]["thick_sell_volume"])
THICK_BUY_VOLUME = int(_DEMO_SEED["depth_volumes"]["thick_buy_volume"])

#: 演示根自身路径的守卫（绝不写进真实仓库）
_MARKER_FILE = ".eve-demo-root"


# ════════════════════════════════════════════════════════════════
#  2. 安全闸门：只允许 sqlite_master 查询
# ════════════════════════════════════════════════════════════════

#: 针对**真实** user.db 执行过的非 schema 查询次数 —— 全程必须为 0（交付时要报这个数）。
_SOURCE_USER_ROWS_READ = 0


def _schema_only(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list:
    """只允许 `SELECT ... FROM sqlite_master` 这类结构查询，其余一律拒绝。

    这是本脚本对「不读 user.db 数据行」这条红线在**代码层面**的落实：
    就算后面有人手滑写了 `SELECT * FROM inventory_items`，这里会当场抛错，
    而不是悄悄把账号数据读出来。
    """
    global _SOURCE_USER_ROWS_READ
    stripped = " ".join(sql.split()).upper()
    if not stripped.startswith("SELECT") or "SQLITE_MASTER" not in stripped:
        raise RuntimeError(
            f"演示数据脚本只允许查 sqlite_master，已拒绝执行：{sql!r}\n（用户红线：绝不读取 user.db 的任何数据行）"
        )
    return conn.execute(sql, params).fetchall()


def read_source_schema(db_path: Path, skip: tuple[str, ...] = ("sqlite_sequence", "sqlite_stat1")) -> list[str]:
    """从真实库读**建表 DDL** 列表（只查 sqlite_master，不碰数据行）。"""
    if not db_path.exists():
        raise FileNotFoundError(f"缺少 schema 来源库：{db_path}")
    # mode=ro：连写权限都不给，从物理上杜绝误改真实库
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        rows = _schema_only(conn, "SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name")
        ddl: list[str] = []
        for name, sql in rows:
            if name in skip or not sql:
                continue
            ddl.append(str(sql))
        return ddl
    finally:
        conn.close()


def _apply_ddl(db_path: Path, ddl: list[str]) -> None:
    """把 DDL 列表应用到目标库（先删旧文件，保证幂等重建）。"""
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        for statement in ddl:
            conn.execute(statement)
        conn.commit()
    finally:
        conn.close()


def _set_user_version(db_path: Path, version: int) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(f"PRAGMA user_version = {int(version)}")
        conn.commit()
    finally:
        conn.close()


def _ddl_signature(db_path: Path) -> str:
    """库的「结构指纹」：表名 + 列名，用于自检「演示库 schema 与真实库同形」。"""
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        parts: list[str] = []
        for (name,) in _schema_only(conn, "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            if name in ("sqlite_sequence", "sqlite_stat1"):
                continue
            cols = [r[1] for r in conn.execute(f"PRAGMA table_info({name})")]
            parts.append(f"{name}({','.join(cols)})")
        return "|".join(parts)
    finally:
        conn.close()


# ════════════════════════════════════════════════════════════════
#  3. 演示物品选取（全部来自公共 SDE，确定性）
# ════════════════════════════════════════════════════════════════


def _connect_demo_ref() -> sqlite3.Connection:
    conn = sqlite3.connect(DEMO_ROOT / "database" / "reference.db")
    conn.execute(f"ATTACH DATABASE '{DEMO_ROOT / 'database' / 'blueprint.db'}' AS bp")
    return conn


def pick_demo_items(conn: sqlite3.Connection) -> dict:
    """从公共 SDE 里确定性挑出演示用物品种类（可制造品/反应产物/材料/矿石/蓝图）。"""
    name_col = "i.en_name" if IS_DEMO_EN else "i.zh_name"
    # 可制造品：有 manufacturing 蓝图产物、且是已发布的市场物品
    products = conn.execute(
        f"""
        SELECT bp.product_type_id, bp.blueprint_type_id, {name_col}
          FROM bp.blueprint_products bp
          JOIN item i ON i.type_id = bp.product_type_id
         WHERE bp.activity = 'manufacturing'
           AND i.market_group_id IS NOT NULL
           AND COALESCE({name_col}, '') <> ''
           AND bp.product_type_id > 0
         GROUP BY bp.product_type_id
         ORDER BY bp.product_type_id
         LIMIT 400
        """
    ).fetchall()
    if len(products) < 40:
        raise RuntimeError("reference/blueprint 库里可制造的物品太少，无法构造演示数据")
    # 均匀取样，避免全挤在同一个 type_id 区段（看起来像真市场）
    step = max(1, len(products) // 14)
    picked_products = [products[i] for i in range(0, len(products), step)][:14]

    # 反应产物
    reactions = conn.execute(
        f"""
        SELECT bp.product_type_id, bp.blueprint_type_id, {name_col}
          FROM bp.blueprint_products bp
          JOIN item i ON i.type_id = bp.product_type_id
         WHERE bp.activity = 'reaction'
           AND i.market_group_id IS NOT NULL
           AND COALESCE({name_col}, '') <> ''
         GROUP BY bp.product_type_id
         ORDER BY bp.product_type_id
         LIMIT 60
        """
    ).fetchall()
    reaction_picked = [reactions[i] for i in range(0, len(reactions), max(1, len(reactions) // 3))][:3]

    # 材料：被这些蓝图真正用到的 type_id（保证 BOM/占用/缺口都能算出来）
    bp_ids = [int(p[1]) for p in picked_products] + [int(r[1]) for r in reaction_picked]
    marks = ",".join("?" * len(bp_ids))
    materials = [
        int(r[0])
        for r in conn.execute(
            f"SELECT DISTINCT material_type_id FROM bp.blueprint_materials "
            f"WHERE blueprint_type_id IN ({marks}) ORDER BY material_type_id",
            bp_ids,
        ).fetchall()
    ]
    # 「计划用到的材料」单独再取一份：演示计划只覆盖前 8 个产品 + 反应，
    # 把这批材料优先放进库存，仓库页的「规划占用 / 缺口」列才会有成片的数字
    # （否则大多数行都是 0，README 截图看不出这两列在干什么）。
    plan_bp_ids = [int(p[1]) for p in picked_products[:8]] + [int(r[1]) for r in reaction_picked]
    marks = ",".join("?" * len(plan_bp_ids))
    plan_materials = [
        int(r[0])
        for r in conn.execute(
            f"SELECT material_type_id FROM bp.blueprint_materials "
            f"WHERE blueprint_type_id IN ({marks}) GROUP BY material_type_id ORDER BY material_type_id",
            plan_bp_ids,
        ).fetchall()
    ]

    # 「生产投入品」：与 market_index_service **同一口径** —— 官方 MER 篮子的 PPPI ∪ SPPI
    # （官方逐 type 成员清单经 SDE `market_group_id` 映射；这里只取演示数据样本，
    #  但必须复用同一分类函数，否则演示库的指数篮子会和真实库/官方清单分叉）
    from services.market.market_index_service import classify_official_basket

    index_members = sorted(
        int(type_id)
        for type_id, market_group_id in conn.execute("SELECT type_id, market_group_id FROM item")
        if classify_official_basket(int(type_id), market_group_id) in ("pppi", "sppi")
    )
    if len(index_members) < 60:
        raise RuntimeError("SDE item 表里官方 MER 篮子（PPPI∪SPPI）成员太少，指数篮子会空")
    index_step = max(1, len(index_members) // 150)
    index_sample = index_members[::index_step][:150]

    # 矿石：category_id=25 且有回收配方（估价页「精炼价值」列要有数）
    ores = [
        int(r[0])
        for r in conn.execute(
            """
            SELECT i.type_id FROM item i
             WHERE i.category_id = 25
               AND EXISTS (SELECT 1 FROM reprocessing_materials rm WHERE rm.type_id = i.type_id)
             ORDER BY i.type_id LIMIT 40
            """
        ).fetchall()
    ]

    # 科研输入蓝图：有 copying 活动的蓝图（拷贝/研究计划要绑 BPO）
    copy_bps = [
        int(r[0])
        for r in conn.execute(
            "SELECT DISTINCT blueprint_type_id FROM bp.blueprint_activities "
            "WHERE activity = 'copying' ORDER BY blueprint_type_id LIMIT 400"
        ).fetchall()
    ]
    invention_bps = [
        int(r[0])
        for r in conn.execute(
            "SELECT DISTINCT blueprint_type_id FROM bp.blueprint_products "
            "WHERE activity = 'invention' ORDER BY blueprint_type_id LIMIT 400"
        ).fetchall()
    ]
    if not copy_bps or not invention_bps:
        raise RuntimeError("蓝图表缺 copying / invention 活动，科研计划无法演示")

    return {
        "products": picked_products,
        "reactions": reaction_picked,
        "materials": materials,
        "plan_materials": plan_materials,
        "index_sample": index_sample,
        "ores": ores,
        "copy_bps": copy_bps,
        "invention_bps": invention_bps,
    }


def pick_stations(conn: sqlite3.Connection) -> dict[str, int]:
    """吉他和阿玛尔各挑一个**真实 SDE 空间站**（合同起止点；跳数要算得出来）。"""
    out: dict[str, int] = {}
    for hub, system_id in (("Jita", 30000142), ("Amarr", 30002187), ("Dodixie", 30002659)):
        row = conn.execute(
            "SELECT station_id FROM station WHERE solar_system_id = ? ORDER BY station_id LIMIT 1",
            (system_id,),
        ).fetchone()
        if not row:
            raise RuntimeError(f"reference.db 里没有星系 {system_id} 的空间站")
        out[hub] = int(row[0])
    return out


# ════════════════════════════════════════════════════════════════
#  4. 合成价格（固定种子 + BOM 推导；数值与真实行情无关）
# ════════════════════════════════════════════════════════════════


class DemoPrices:
    """演示价格表：矿物取基准价，产物按 BOM 材料成本加成，其余按体积量级推导。"""

    def __init__(self, conn: sqlite3.Connection, items: dict, rng: random.Random) -> None:
        self._conn = conn
        self._rng = rng
        self._bp_materials: dict[int, list[tuple[int, int]]] = {}
        self._bp_output_qty: dict[int, int] = {}
        for (bp_id,) in conn.execute(
            "SELECT DISTINCT blueprint_type_id FROM bp.blueprint_materials WHERE activity='manufacturing'"
        ).fetchall():
            self._bp_materials[int(bp_id)] = [
                (int(m), int(q))
                for m, q in conn.execute(
                    "SELECT material_type_id, quantity FROM bp.blueprint_materials "
                    "WHERE blueprint_type_id = ? AND activity = 'manufacturing'",
                    (int(bp_id),),
                ).fetchall()
            ]
        for bp_id, qty in conn.execute(
            "SELECT blueprint_type_id, quantity FROM bp.blueprint_products WHERE activity='manufacturing'"
        ).fetchall():
            self._bp_output_qty[int(bp_id)] = max(int(qty or 1), 1)

        volumes = dict(conn.execute("SELECT type_id, volume FROM item").fetchall())

        self.price: dict[int, float] = dict(BASE_PRICES)

        # 材料：按体积量级 + 抖动推导（量级合理即可，不追求与真实行情一致）
        for type_id in items["materials"] + items["index_sample"] + items["ores"]:
            if type_id in self.price:
                continue
            volume = float(volumes.get(type_id) or 0.0)
            base = 45.0 + max(volume, 0.01) * 2600.0
            self.price[type_id] = _round_price(base * rng.uniform(1.0, 4.2))

        # 产物：材料成本 × 加成 ÷ 每轮产出
        for product_id, bp_id, _name in items["products"]:
            self.price[int(product_id)] = self._product_price(int(bp_id), int(product_id))

        # 反应产物：没有 manufacturing 配方，按材料表 reaction 活动推
        for product_id, bp_id, _name in items["reactions"]:
            price = self._reaction_product_price(int(bp_id))
            self.price[int(product_id)] = price or _round_price(max(200.0, rng.uniform(800.0, 90_000.0)))

        # 蓝图（科研计划的产物是蓝图）：按它造出来的东西定价 × 流程数
        for bp_id in items["copy_bps"][:200] + items["invention_bps"][:200]:
            if int(bp_id) in self.price:
                continue
            output = conn.execute(
                "SELECT product_type_id, quantity FROM bp.blueprint_products "
                "WHERE blueprint_type_id = ? AND activity = 'manufacturing' LIMIT 1",
                (int(bp_id),),
            ).fetchone()
            if output:
                unit = self.price.get(int(output[0])) or 0.0
                self.price[int(bp_id)] = _round_price(max(unit * max(int(output[1] or 1), 1) * 6.0, 25_000.0))
            else:
                self.price[int(bp_id)] = _round_price(rng.uniform(80_000.0, 400_000.0))

    def _materials_of(self, bp_id: int) -> list[tuple[int, int]]:
        return self._bp_materials.get(bp_id) or []

    def _reaction_product_price(self, bp_id: int) -> float | None:
        rows = [
            (int(m), int(q))
            for m, q in self._conn.execute(
                "SELECT material_type_id, quantity FROM bp.blueprint_materials "
                "WHERE blueprint_type_id = ? AND activity = 'reaction'",
                (bp_id,),
            ).fetchall()
        ]
        if not rows:
            return None
        cost = sum(self.price.get(m, 100.0) * q for m, q in rows)
        out_qty = self._conn.execute(
            "SELECT quantity FROM bp.blueprint_products WHERE blueprint_type_id = ? AND activity = 'reaction'",
            (bp_id,),
        ).fetchone()
        per_cycle = max(int((out_qty or [1])[0] or 1), 1)
        return _round_price(cost / per_cycle * self._rng.uniform(1.10, 1.60))

    def _product_price(self, bp_id: int, product_id: int) -> float:
        cost = sum(self.price.get(m, 150.0) * q for m, q in self._materials_of(bp_id))
        per_cycle = self._bp_output_qty.get(bp_id, 1)
        if cost <= 0:
            return _round_price(self._rng.uniform(2_000.0, 900_000.0))
        return _round_price(cost / per_cycle * self._rng.uniform(1.08, 1.85))


def _round_price(value: float) -> float:
    """把价格修成「看起来像挂单」的圆整值（保留 3 位有效数字）。"""
    value = max(float(value), 0.01)
    magnitude = 10 ** max(0, len(str(int(value))) - 3)
    return float(max(magnitude, round(value / magnitude) * magnitude))


#: 供 `DemoPrices` 查 reaction 材料用的模块级连接（建价格表时已 ATTACH 蓝图表）
_ATTACHED_REF: sqlite3.Connection


# ════════════════════════════════════════════════════════════════
