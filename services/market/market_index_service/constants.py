"""大盘指数服务的常量定义：指数 key、固定篮子、窗口与 DDL。"""

from __future__ import annotations

from typing import Any

#: Jita（The Forge）—— 目前唯一历史天数够长的中心（计划 §6 风险表）
JITA_RID = 10000002

#: 进程内短 TTL 缓存（秒）。切页/重开大盘时同一 (区域, keys, 锚定日) 直接返回深拷贝，
#: 不再重算「官方成员表 + 74 万行观测装载 + 逐成员价格/涨幅」；`refresh_index_daily()`
#: 成功后会立即清空，价格导入等其它写路径最迟 TTL 后自然失效。
INDEX_MEMO_TTL_S = 600.0

INDEX_KEYS: tuple[str, ...] = ("mpi", "pppi", "sppi", "cpi", "plex")

INDEX_LABELS: dict[str, str] = {
    "mpi": "矿物指数 (MPI)",
    "pppi": "初级投入品 (PPPI)",
    "sppi": "次级投入品 (SPPI)",
    "cpi": "消费品 (CPI)",
    "plex": "PLEX (全服统一价)",
}

INDEX_LABELS_EN: dict[str, str] = {
    "mpi": "Minerals Index (MPI)",
    "pppi": "Primary inputs (PPPI)",
    "sppi": "Secondary inputs (SPPI)",
    "cpi": "Consumer goods (CPI)",
    "plex": "PLEX (global unified price)",
}

#: 物化表里「指数本身」用的保留 `type_id`。真实 EVE type_id 恒为正数，这里用负数区分合成行。
INDEX_TYPE_IDS: dict[str, int] = {"mpi": -1, "pppi": -2, "sppi": -3, "cpi": -4, "plex": -5}

#: MPI 固定 8 矿（与 CCP MPI 完全一致）
MPI_TYPES: tuple[int, ...] = (34, 35, 36, 37, 38, 39, 40, 11399)

#: PLEX 锚
PLEX_TYPE_ID = 44992

#: PLEX 的官方成交市场：**Global PLEX Market**（region `19000001`，官方名 `GPMR-01`）。
#: 依据 CCP dev blog 2025-07-04（https://developers.eveonline.com/blog/global-plex-market-and-sde-updates）：
#: PLEX 自 2025-07-07 起全服统一交易，`/markets/19000001/history/?type_id=44992` 就是它的权威日线
#: （2026-10-11 实测 200、404 条、2025-09-01 ~ 2026-10-09，**每行带 volume / order_count**）；
#: 4 个贸易中心的同一端点对它恒返回空（实测 `[]`）。
#: 这里**故意重复**定义而不是从 `services.importers.getprices` 导入：那个包的 `__init__.py`
#: 会把全部下载器（SDE / 图标 / 合同…）一并拉进来，而本模块在 UI 启动路径上、只该是轻量读端。
PLEX_REGION_ID = 19000001

#: 篮子来源：CCP 官方 MER 的逐 type 成员清单（见模块 docstring）。
#: 重新生成流程：下载 `EVEOnline_MER_<YYYYMM>.zip` → 取 `data/index_baskets.csv` → 用
#: `type_id ↔ reference.db.item.market_group_id` 做「单指数市场分组 → 连续区间」
#: + 「区间覆盖不到的官方成员 / 区间会误收的本地 type」两份例外清单。
MER_BASKET_SOURCE = "CCP Monthly Economic Report 2026-09 · data/index_baskets.csv"
#: 官方数据包地址（本次快照；换新月份只改月份号即可下载）
MER_BASKET_URL = "https://monthly-economic-report.s3.eu-west-1.amazonaws.com/EVEOnline_MER_202609.zip"
#: 官方数据包下载核对日期
MER_BASKET_CHECKED_AT = "2026-10-17"

#: 成员来源（`get_index_series` 的 `members[].source`）：
#: ``fixed`` 固定篮子 / ``official`` 官方 MER 成员清单（经 market_group 映射）。
MEMBER_SOURCES: dict[str, str] = {
    "mpi": "fixed",
    "pppi": "official",
    "sppi": "official",
    "cpi": "official",
    "plex": "fixed",
}

#: 基期点位（首个可算日 = 100）
BASE_VALUE = 100.0

#: 权重/准入的滚动窗口（日历天）—— 30 天滚动再平衡
REBALANCE_DAYS = 30

#: 准入阈值 ①：近 REBALANCE_DAYS 天成交额必须 **大于** 该值（0 = 有成交额即可）
MIN_TURNOVER_ISK = 0.0

#: 准入阈值 ②：近 REBALANCE_DAYS 天必须有成交的天数下限（薄市场抗噪，计划 §2.2.1）
MIN_COVERED_DAYS = 5

#: 单成分权重上限（超过则按上限计，再按合计归一化）—— 计划 §2.2.4
WEIGHT_CAP = 0.25

#: 单成分日收益截断（去极值）—— 计划 §2.2.7
RETURN_CLAMP = 0.20

#: 参考价间隔上限：超过这么多天没成交，价格变化不再是「日收益」（当日不参与）
RETURN_GAP_DAYS = 30

#: 装载窗口：最长卡片窗口 180 天 + 权重窗口 30 天 + 余量，用于控制内存与 SQL 规模
LOAD_WINDOW_DAYS = 220

#: 一次 SQL 里 `IN (...)` 的参数个数上限（SQLite 变量上限的保守取值，与 blueprint_repository 同口径）
_SQL_CHUNK = 900

#: 卡片涨跌窗口：`chg1` 用「上一个点」，其余按日历天回看
CHG_WINDOWS: tuple[tuple[str, int], ...] = (
    ("chg1", 1),
    ("chg7", 7),
    ("chg30", 30),
    ("chg90", 90),
    ("chg180", 180),
)

#: `market_index_daily` 建表语句（现由 `services/schema_migrations.py` 的 `mkt` v6 统一管理，此处保留供建表/测试引用）
MARKET_INDEX_DDL = """
    CREATE TABLE IF NOT EXISTS market_index_daily (
        type_id INTEGER NOT NULL,
        region_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        price REAL NOT NULL,
        volume INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (type_id, region_id, date)
    )
"""

#: 尾部「还没补齐的一天」的判定阈值：当天覆盖的 type 数低于窗口常态的这个比例时不算数据日。
#: ESI 的市场历史**按天逐步出**，最新一两天往往只有几百个 type（实测 2026-10-04 只有 434 个，
#: 前一天 2,926 个）—— 把它当锚点，广度与指数会落在残缺的一天上（涨跌家数从 2,300+ 掉到 399）。
COVERAGE_RATIO = 0.5


#: `_last_history_day` 回看窗口天数：避免在 180 万+ 行 `price_history` 上对整个星域做 `GROUP BY date`。
_ANCHOR_LOOKBACK_DAYS = 60

#: `price_history` 的主键索引名（SQLite 为 `PRIMARY KEY (type_id, region_id, date)` 自动生成）。
#: 取「有数据的成员集合」时**强制走它**：这是覆盖索引，只读索引页不回表，
#: 实测 139 万行 ~0.3s；不强制时优化器会走 `idx_price_history_region_date` + 回表 +
#: TEMP B-TREE 去重（同一查询实测 ~6s）。
_HISTORY_PK_INDEX = "sqlite_autoindex_price_history_1"

_UNSET_ANCHOR: Any = object()
