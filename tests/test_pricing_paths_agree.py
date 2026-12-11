"""取价的单一定义处 —— 三条调用路径必须给出相同结果。

**为什么值得一条专门的测试**：取价原先有**两份等价 SQL**（`scoring_service` 的模块级
函数直查 market.db，`MarketRepository` 独立一份）。`pricing_service` 的 docstring
曾写着「**改价需两边同步**」—— 那条注释本身就是缺陷的化石：两边真的漏同步过
（`scoring_service._batch_materials` 的注释记录过一次缓存串值）。

2026-09-17 已把两处合一（`MarketRepository` 是唯一定义处，其余为转发）。
这条测试守的就是**合并后不能又裂开**：任何一边被改动而另一边没跟上，这里立刻红。

用**真实数据库**跑（不是 mock）—— 若只在桩上比对，两边同时被同一桩替换就测不出差异。
"""

from __future__ import annotations

import sqlite3

import pytest

pytestmark = pytest.mark.fast


def _create_temp_market_db(db_path) -> None:
    """在临时路径创建包含 Jita/Amarr 多星域价格与成交量的 market.db。"""
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE market_prices (
                type_id INTEGER NOT NULL,
                region_id INTEGER NOT NULL,
                buy_price REAL,
                sell_price REAL,
                adjusted_price REAL DEFAULT 0.0,
                buy_volume BIGINT DEFAULT 0,
                sell_volume BIGINT DEFAULT 0,
                fetch_time TIMESTAMP NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (type_id, region_id)
            )
            """
        )
        conn.executemany(
            """
            INSERT INTO market_prices
                (type_id, region_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (34, 10000002, 4.10, 4.55, 4.30, 12000000, 35000000),
                (34, 10000043, 3.95, 4.80, 4.30, 2500000, 6000000),
                (35, 10000002, 11.20, 12.40, 11.80, 800000, 1900000),
            ],
        )


def _create_temp_reference_db(db_path) -> None:
    """在临时路径创建包含 Jita/Amarr SCI 数据的 reference.db。"""
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE industry_system_costs (
                solar_system_id INTEGER,
                activity TEXT,
                cost_index REAL,
                fetch_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (solar_system_id, activity)
            )
            """
        )
        conn.executemany(
            """
            INSERT INTO industry_system_costs (solar_system_id, activity, cost_index)
            VALUES (?, ?, ?)
            """,
            [
                (30000142, "manufacturing", 0.0412),
                (30000142, "researching_time_efficiency", 0.0234),
                (30002187, "manufacturing", 0.0195),
            ],
        )


@pytest.fixture
def paths(tmp_path, monkeypatch):
    """构造临时 market.db + reference.db 并绑定临时 DatabaseManager。"""
    import services.scoring_service as ss
    from services.database_manager import DB_PATH_MAP, DatabaseManager
    from services.pricing_service import PricingService

    mkt_db = tmp_path / "market.db"
    ref_db = tmp_path / "reference.db"
    _create_temp_market_db(mkt_db)
    _create_temp_reference_db(ref_db)

    monkeypatch.setitem(DB_PATH_MAP, "mkt", str(mkt_db))
    monkeypatch.setitem(DB_PATH_MAP, "ref", str(ref_db))

    db = DatabaseManager()
    monkeypatch.setattr(ss, "_default_db", lambda: db)
    try:
        yield ss, PricingService(db)
    finally:
        db.close_all()


#: 覆盖边界：非法 price_type / 不存在的物品 / 不存在的星系 / hub=None / 未知 hub
_PRICE_CASES = [
    (34, "sell", "Jita"),
    (34, "buy", "Jita"),
    (34, "sell", None),
    (34, "sell", "Amarr"),
    (34, "bogus", "Jita"),  # 非法 price_type → None
    (999999999, "sell", "Jita"),  # 不存在的物品 → None
    (34, "sell", "NotAHub"),  # 未知 hub → 回落 Jita
]

_VOLUME_CASES = [
    (34, "total", "Jita"),
    (34, "buy", "Jita"),
    (34, "sell", "Jita"),
    (34, "total", None),
    (999999999, "total", "Jita"),  # 不存在 → 0
]

_SCI_CASES = [
    (None, "manufacturing", "Jita"),  # system_id=None → 从 hub 推断
    (30000142, "manufacturing", "Jita"),
    (999999, "manufacturing", "Jita"),  # 不存在的星系 → 默认值
    (None, "manufacturing", "Amarr"),
    (None, "manufacturing", "NotAHub"),  # 未知 hub
    (30000142, "researching_time_efficiency", "Jita"),
]


def test_price_paths_agree(paths):
    """两条 get_price 路径必须同值同类型。"""
    ss, ps = paths
    for type_id, price_type, hub in _PRICE_CASES:
        a = ss.get_price(type_id, price_type, hub)
        b = ps.get_price(type_id, price_type, hub)
        assert a == b and type(a) is type(b), f"get_price({type_id}, {price_type!r}, {hub!r}): {a!r} != {b!r}"


def test_volume_paths_agree(paths):
    ss, ps = paths
    for type_id, vol_type, hub in _VOLUME_CASES:
        a = ss.get_volume(type_id, vol_type, hub)
        b = ps.get_volume(type_id, vol_type, hub)
        assert a == b and type(a) is type(b), f"get_volume({type_id}, {vol_type!r}, {hub!r}): {a!r} != {b!r}"


def test_adjusted_price_paths_agree(paths):
    ss, ps = paths
    for type_id in (34, 35, 999999999):
        a = ss.get_adjusted_price(type_id)
        b = ps.get_adjusted_price(type_id)
        assert a == b and type(a) is type(b), f"get_adjusted_price({type_id}): {a!r} != {b!r}"


def test_system_cost_index_paths_agree(paths):
    """SCI 的两条路径同值。

    ⚠️ `scoring_service.get_system_cost_index` 的 **`_db` 在第三位**
    （`(system_id, activity, _db, hub)`，历史签名），而 `PricingService` 的是
    `(system_id, activity, hub)` —— 合并时曾因按位置传参把 hub 传成了 _db，
    直接 `AttributeError`。故此处 scoring 侧**必须用关键字**传 hub。
    """
    ss, ps = paths
    for system_id, activity, hub in _SCI_CASES:
        a = ss.get_system_cost_index(system_id, activity, hub=hub)
        b = ps.get_system_cost_index(system_id, activity, hub)
        assert a == b and type(a) is type(b), f"SCI({system_id}, {activity!r}, {hub!r}): {a!r} != {b!r}"
