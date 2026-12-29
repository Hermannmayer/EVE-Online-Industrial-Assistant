"""产业链核心常量：区域、涨跌窗口、动态链定义与分类集合。"""

from __future__ import annotations

# ════════════════════════════════════════════════════════════════
#  Market Pulse：动态产业链、宏观晴雨表、受影响计划告警
# ════════════════════════════════════════════════════════════════

#: 吉他（The Forge）—— 与 `services.market.price_history.REGION_ID` 同值
JITA_RID = 10000002


#: 每行给出的涨幅窗口（天）
CHG_WINDOWS = (30, 90, 180)


#: `IN (...)` 分批上限（SQLite 变量上限的保守取值，与 blueprint_repository 同口径）
_SQL_PARAM_CHUNK = 900


#: 价格序列的一个点：(日期, 价格, 加权权重)
_Point = tuple[str, float, float]


#: market.db 可重建缓存表（不进 schema_migrations.py）
MARKET_CHAIN_DAILY_DDL = """
CREATE TABLE IF NOT EXISTS market_chain_daily (
    chain_key TEXT NOT NULL,
    region_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    product_idx REAL,
    cost_idx REAL,
    turnover_isk REAL,
    member_count INTEGER,
    PRIMARY KEY (chain_key, region_id, date)
)
"""


MARKET_CHAIN_MEMBERS_DDL = """
CREATE TABLE IF NOT EXISTS market_chain_members (
    chain_key TEXT NOT NULL,
    region_id INTEGER NOT NULL,
    type_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    chg_7d REAL,
    daily_isk REAL,
    contribution REAL,
    updated_at TEXT,
    PRIMARY KEY (chain_key, region_id, type_id, role)
)
"""


#: 6 条动态产业链定义
_CHAIN_DEFS: tuple[dict[str, str], ...] = (
    {
        "key": "t1_ships",
        "name": "T1 常规舰船链",
        "name_en": "T1 regular ship chain",
        "subtitle": "常规 T1 帝国舰船（不含旗舰/特殊/势力）· 30日成交额 Top 15",
        "subtitle_en": "Regular T1 empire ships (excluding capitals/special/faction) · top 15 by 30-day turnover",
    },
    {
        "key": "t2_ships_gear",
        "name": "T2 舰船与装备链",
        "name_en": "T2 ship and equipment chain",
        "subtitle": "T2 舰船与核心装备（不含特殊/T3）· 30日成交额 Top 15",
        "subtitle_en": "T2 ships and core equipment (excluding special/T3) · top 15 by 30-day turnover",
    },
    {
        "key": "t3_ships",
        "name": "T3 舰船与子系统链",
        "name_en": "T3 ship and subsystem chain",
        "subtitle": "T3 战略巡洋/战术驱逐/子系统 · 30日成交额 Top 15",
        "subtitle_en": "T3 strategic cruisers, tactical destroyers and subsystems · top 15 by 30-day turnover",
    },
    {
        "key": "faction_ships_gear",
        "name": "势力舰船链",
        "name_en": "Faction ship chain",
        "subtitle": "海军/海盗/三神裔/EDENCOM/死亡无畏船体（不含 BPC/LP 费用）· 30日成交额 Top 15",
        "subtitle_en": "Navy/pirate/Triglavian/EDENCOM/deathless hulls (excl. BPC/LP cost) · top 15 by 30-day turnover",
    },
    {
        "key": "capital_ships",
        "name": "旗舰级舰船链",
        "name_en": "Capital ship chain",
        "subtitle": "泰坦/无畏/航母/超航/力辅/货舰/工业指挥 · 30日成交额 Top 15",
        "subtitle_en": "Titans/dreadnoughts/carriers/supercarriers/force auxiliaries/freighters/industrial command ships · top 15 by 30-day turnover",
    },
    {
        "key": "special_ships",
        "name": "特殊舰船链",
        "name_en": "Special ship chain",
        "subtitle": "实践/旭日/元帅/SoCT/AT 等限定舰船（纯价格走势）· 30日成交额 Top 15",
        "subtitle_en": "Praxis/Sunesis/Marshal/SoCT/AT limited ships (price only) · top 15 by 30-day turnover",
    },
)

#: 枢纽星域显示名称（用于动态口径说明）
HUB_REGION_NAMES: dict[int, tuple[str, str]] = {
    10000002: ("吉他", "Jita"),
    10000043: ("艾玛", "Amarr"),
    10000032: ("多迪谢", "Dodixie"),
    10000030: ("伦斯", "Rens"),
    10000042: ("赫克", "Hek"),
    19000001: ("全服 PLEX", "Global PLEX"),
}

#: 特殊舰船显式 type_id 兜底（42685 旭日级 Sunesis 等）
_SPECIAL_SHIP_TYPE_IDS: tuple[int, ...] = (42685,)


#: 旗舰级舰船 group_id（含工业指挥舰 941：逆戟鲸/海豚/弓头鲸，货舰/跳货 513/902）
_CAPITAL_SHIP_GROUP_IDS: tuple[int, ...] = (30, 485, 513, 547, 659, 883, 902, 941, 1538, 4594)


#: T1 常规帝国舰船允许的 group_id（排除太空舱 29、穿梭机 31、轻型护卫 237、考察原型 1022、公民船 2001）
_T1_REGULAR_SHIP_GROUP_IDS: tuple[int, ...] = (25, 26, 27, 28, 419, 420, 463, 1201)


#: T2 舰船 group_id（排除 T3 战略巡洋 963 与战术驱逐 1305）
_T2_SHIP_GROUP_IDS: tuple[int, ...] = (
    324,
    358,
    380,
    540,
    541,
    543,
    830,
    831,
    832,
    833,
    834,
    893,
    894,
    898,
    900,
    906,
    1202,
    1283,
    1527,
    1534,
)


#: 特殊舰船 market_group_id（实践级/元帅级/巨蟒级/帝国型/政府型/部族型/AT 限定/奢华游艇等）
_SPECIAL_SHIP_MARKET_GROUP_IDS: tuple[int, ...] = (
    1614,
    1618,
    1619,
    1620,
    1621,
    1623,
    1624,
    1631,
    1698,
    1699,
    1837,
    1838,
    1932,
    2350,
    2702,
)


#: 势力舰船 market_group_id（海军/舰队/海盗/死亡无畏/三神裔/EDENCOM/新势力船体）
_FACTION_SHIP_MARKET_GROUP_IDS: tuple[int, ...] = (
    1365,
    1366,
    1370,
    1371,
    1379,
    1380,
    1390,
    1392,
    1704,
    2426,
    2428,
    2430,
    2523,
    2525,
    2526,
    3481,
    3483,
    3531,
    3534,
    3536,
    3537,
    3538,
    3577,
    3578,
    3580,
)


#: 势力舰船与势力装备名称特征词（中英文）
_FACTION_NAME_MARKERS: tuple[str, ...] = (
    "海军型",
    "舰队型",
    "共和国舰队",
    "加达里海军",
    "联邦海军",
    "帝国海军",
    "姐妹会",
    "古斯塔斯",
    "天蛇",
    "天使",
    "血袭者",
    "萨沙",
    "莫德团",
    "元帅级",
    "响尾蛇级",
    "毒蜥级",
    "吉拉级",
    "马克瑞级",
    "巴戈龙级",
    "噩梦级",
    "巴盖斯级",
    "奥苏斯级",
    "加姆级",
    "阿斯特罗级",
    "斯特修斯级",
    "涅斯托级",
    "Navy Issue",
    "Fleet Issue",
    "Imperial Navy",
    "Caldari Navy",
    "Federation Navy",
    "Republic Fleet",
    "Sisters",
    "Dread Guristas",
    "Shadow Serpentis",
    "Domination",
    "Dark Blood",
    "True Sansha",
)


#: 宏观晴雨表锚点物品
PLEX_TYPE_ID = 44992


PLEX_REGION_ID = 19000001


SKILL_EXTRACTOR_TYPE_ID = 40519


SKILL_INJECTOR_TYPE_ID = 40520


SMALL_INJECTOR_TYPE_ID = 45635


ALPHA_INJECTOR_TYPE_ID = 46375


#: 单成分权重上限（25%）
_MEMBER_WEIGHT_CAP = 0.25
