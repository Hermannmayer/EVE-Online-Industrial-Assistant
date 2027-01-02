"""演示数据集 market.db 构建器。"""

from __future__ import annotations

import hashlib
import random
import sqlite3
from datetime import date, timedelta

from .common import (
    BASE_PRICES,
    DEMO_ISSUERS,
    DEMO_ROOT,
    HISTORY_DAYS,
    HUB_REGIONS,
    INDEX_KEYS,
    INDEX_TYPE_IDS,
    IS_DEMO_EN,
    MINERAL_TYPES,
    OUTLIER_BUY_VOLUME,
    OUTLIER_SELL_VOLUME,
    PLEX_TYPE_ID,
    SNAPSHOT_DAYS,
    SOURCE_DB_DIR,
    THICK_BUY_VOLUME,
    THICK_SELL_VOLUME,
    DemoPrices,
    _apply_ddl,
    _round_price,
    _set_user_version,
    pick_stations,
    read_source_schema,
)

#  5. 建 market.db
# ════════════════════════════════════════════════════════════════


def build_market_db(
    conn_ref: sqlite3.Connection, items: dict, prices: DemoPrices, rng: random.Random, anchor: date
) -> dict:
    """建演示 market.db：价格快照 / 逐日成交 / 挂单量快照 / 指数 / 合同。"""
    ddl = read_source_schema(SOURCE_DB_DIR / "market.db")
    target = DEMO_ROOT / "database" / "market.db"
    _apply_ddl(target, ddl)

    hist_types = sorted(
        set(MINERAL_TYPES)
        | {int(p[0]) for p in items["products"]}
        | {int(r[0]) for r in items["reactions"]}
        | {int(t) for t in items["index_sample"]}
        | {int(t) for t in items["ores"]}
        | {int(t) for t in items["materials"]}
    )
    # 薄盘离群价 / 正常厚盘 两个「教材行」：从历史集合里取（必须在 market_prices 里）
    outlier_type = hist_types[7]
    thick_type = hist_types[8]

    conn = sqlite3.connect(target)
    try:
        fetch_time = f"{anchor.isoformat()} 12:00:00"

        # ── market_prices：5 个贸易中心 × 全部演示物品 ──
        price_rows = []
        book: dict[tuple[int, int], tuple[float, float, int, int]] = {}
        jita_id = HUB_REGIONS["Jita"]
        amarr_id = HUB_REGIONS["Amarr"]

        def _det_unit(type_id: int, region_id: int) -> float:
            digest = hashlib.blake2b(f"{type_id}:{region_id}".encode(), digest_size=4).digest()
            return (int.from_bytes(digest, "big") % 1000) / 1000.0

        for idx_t, type_id in enumerate(hist_types):
            base = prices.price.get(type_id) or 1000.0
            for region_id in HUB_REGIONS.values():
                if region_id == amarr_id and idx_t % 3 != 0:
                    # 让大部分演示物品在 Amarr 相对 Jita 有清晰正向价差，保证跨区跑商示例饱满
                    hub_factor = 1.14 + _det_unit(type_id, region_id) * 0.16
                elif region_id == jita_id:
                    hub_factor = 0.96 + _det_unit(type_id, region_id) * 0.05
                else:
                    hub_factor = 1.0 + _det_unit(type_id, region_id) * 0.14 - 0.07
                sell = _round_price(max(base * hub_factor, 0.01))
                buy = _round_price(max(sell * rng.uniform(0.86, 0.975), 0.01))
                sell_volume = rng.randint(1_200, 90_000)
                buy_volume = rng.randint(1_200, 90_000)
                price_rows.append((type_id, region_id, buy, sell, buy_volume, sell_volume, fetch_time))
                book[(type_id, region_id)] = (buy, sell, buy_volume, sell_volume)

        # 「卖侧极薄 + 买卖价差千倍级」的离群行（展示新版「⚠ 市价不可信」）
        for region_id in HUB_REGIONS.values():
            buy, sell, _bv, _sv = book[(outlier_type, region_id)]
            price_rows = [r for r in price_rows if not (r[0] == outlier_type and r[1] == region_id)]
            price_rows.append(
                (
                    outlier_type,
                    region_id,
                    buy,
                    _round_price(sell * 1500.0),
                    OUTLIER_BUY_VOLUME,
                    OUTLIER_SELL_VOLUME,
                    fetch_time,
                )
            )
        # 对照：正常厚盘
        for region_id in HUB_REGIONS.values():
            buy, sell, _bv, _sv = book[(thick_type, region_id)]
            price_rows = [r for r in price_rows if not (r[0] == thick_type and r[1] == region_id)]
            price_rows.append((thick_type, region_id, buy, sell, THICK_BUY_VOLUME, THICK_SELL_VOLUME, fetch_time))

        conn.executemany(
            "INSERT OR REPLACE INTO market_prices "
            "(type_id, region_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume, fetch_time) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [(t, r, b, s, (b + s) / 2, bv, sv, ft) for t, r, b, s, bv, sv, ft in price_rows],
        )

        # ── price_history：Jita（200 天）+ Amarr（30 天）逐日成交，支撑跨区跑商示例 ──
        history_rows = []
        for type_id in hist_types:
            if type_id == PLEX_TYPE_ID:
                continue
            base = prices.price.get(type_id) or 1000.0
            drift = rng.uniform(-0.0009, 0.0016)
            level = base * rng.uniform(0.90, 1.10)
            for offset in range(HISTORY_DAYS - 1, -1, -1):
                day = (anchor - timedelta(days=offset)).isoformat()
                level = max(level * (1.0 + drift + rng.uniform(-0.012, 0.012)), 0.02)
                volume = rng.randint(400, 26_000)
                history_rows.append(
                    (
                        type_id,
                        jita_id,
                        day,
                        _round_price(level),
                        _round_price(level * rng.uniform(1.0, 1.05)),
                        _round_price(level * rng.uniform(0.95, 1.0)),
                        volume,
                        rng.randint(20, 400),
                        fetch_time,
                    )
                )
            # Amarr 最近 30 天（锚定盘口卖价，确保满足跑商默认日成交额 >= 10M 与日单数 >= 3）
            amarr_entry = book.get((type_id, amarr_id))
            amarr_level = max(amarr_entry[1] if amarr_entry else base * 1.18, 0.02)
            min_vol_for_15m = max(1, int(15_000_000.0 / amarr_level))
            for offset in range(29, -1, -1):
                day = (anchor - timedelta(days=offset)).isoformat()
                amarr_level = max(amarr_level * (1.0 + rng.uniform(-0.01, 0.01)), 0.02)
                volume = rng.randint(max(400, min_vol_for_15m), max(26_000, min_vol_for_15m * 3))
                history_rows.append(
                    (
                        type_id,
                        amarr_id,
                        day,
                        _round_price(amarr_level),
                        _round_price(amarr_level * rng.uniform(1.0, 1.05)),
                        _round_price(amarr_level * rng.uniform(0.95, 1.0)),
                        volume,
                        rng.randint(15, 220),
                        fetch_time,
                    )
                )
        conn.executemany(
            "INSERT OR REPLACE INTO price_history "
            "(type_id, region_id, date, average, highest, lowest, volume, order_count, fetched_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            history_rows,
        )

        # ── market_volume_snapshots：5 个中心 × 60 天挂单量快照 ──
        snapshot_rows = []
        for type_id in hist_types:
            base = prices.price.get(type_id) or 1000.0
            for region_id in HUB_REGIONS.values():
                for offset in range(SNAPSHOT_DAYS - 1, -1, -1):
                    day = (anchor - timedelta(days=offset)).isoformat()
                    jitter = 1.0 + rng.uniform(-0.08, 0.08)
                    sell = _round_price(base * jitter)
                    snapshot_rows.append(
                        (
                            type_id,
                            region_id,
                            day,
                            _round_price(sell * rng.uniform(0.88, 0.97)),
                            sell,
                            rng.randint(1_000, 70_000),
                            rng.randint(1_000, 70_000),
                        )
                    )
        conn.executemany(
            "INSERT OR REPLACE INTO market_volume_snapshots "
            "(type_id, region_id, date, buy_price, sell_price, buy_volume, sell_volume) VALUES (?,?,?,?,?,?,?)",
            snapshot_rows,
        )

        # ── global_price_daily：PLEX 全服统一价 ──
        plex_rows = []
        level = BASE_PRICES[PLEX_TYPE_ID]
        for offset in range(HISTORY_DAYS - 1, -1, -1):
            day = (anchor - timedelta(days=offset)).isoformat()
            level = max(level * (1.0 + rng.uniform(-0.006, 0.007)), 1.0)
            plex_rows.append((PLEX_TYPE_ID, day, _round_price(level), _round_price(level * 1.02), fetch_time))
        conn.executemany(
            "INSERT OR REPLACE INTO global_price_daily (type_id, date, average_price, adjusted_price, fetched_at) "
            "VALUES (?,?,?,?,?)",
            plex_rows,
        )

        # ── market_index_daily：5 条指数逐日点位（≥30 天，实际 200 天） ──
        index_rows = []
        for key in INDEX_KEYS:
            level = 100.0
            drift = {"mpi": 0.0006, "pppi": 0.0004, "sppi": 0.0003, "cpi": 0.0002, "plex": 0.0008}[key]
            for offset in range(HISTORY_DAYS - 1, -1, -1):
                day = (anchor - timedelta(days=offset)).isoformat()
                level = max(level * (1.0 + drift + rng.uniform(-0.011, 0.011)), 10.0)
                index_rows.append(
                    (INDEX_TYPE_IDS[key], HUB_REGIONS["Jita"], day, round(level, 4), rng.randint(10**9, 9 * 10**9))
                )
        conn.executemany(
            "INSERT OR REPLACE INTO market_index_daily (type_id, region_id, date, price, volume) VALUES (?,?,?,?,?)",
            index_rows,
        )

        # ── 合同：3 运输 + 4 物品交换 + 2 拍卖（发行人/标题全部虚构） ──
        stations = pick_stations(conn_ref)
        routes = (("Jita", "Amarr"), ("Amarr", "Dodixie"), ("Dodixie", "Jita"))
        contract_rows = []
        item_rows = []
        issuer_rows = [(iid, name, fetch_time) for iid, name in DEMO_ISSUERS]
        item_pool = [int(p[0]) for p in items["products"]] + list(MINERAL_TYPES)

        contract_id = 910000001
        for index, (src, dst) in enumerate(routes):
            reward = 6_500_000.0 + index * 1_750_000.0
            collateral = 120_000_000.0 + index * 35_000_000.0
            contract_rows.append(
                (
                    contract_id,
                    HUB_REGIONS["Jita"],
                    "courier",
                    f"Demo Courier Contract #{index + 1} ({src} -> {dst})"
                    if IS_DEMO_EN
                    else f"演示运输合同 #{index + 1}（{src} → {dst}）",
                    0.0,
                    0.0,
                    reward,
                    collateral,
                    9_500.0 + index * 4_000.0,
                    3 + index,
                    DEMO_ISSUERS[index % len(DEMO_ISSUERS)][0],
                    1_000_000 + index,
                    f"{anchor.isoformat()}T08:15:00Z",
                    f"{(anchor + timedelta(days=7)).isoformat()}T08:15:00Z",
                    stations[src],
                    stations[dst],
                    0,
                    fetch_time,
                    fetch_time,
                )
            )
            contract_id += 1

        for index in range(4):
            price = 45_000_000.0 + index * 28_000_000.0
            contract_rows.append(
                (
                    contract_id,
                    HUB_REGIONS["Jita"],
                    "item_exchange",
                    f"Demo Item Exchange #{index + 1}" if IS_DEMO_EN else f"演示物品交换合同 #{index + 1}",
                    price,
                    price * 1.1,
                    0.0,
                    0.0,
                    12_500.0 + index * 8_000.0,
                    7,
                    DEMO_ISSUERS[(index + 1) % len(DEMO_ISSUERS)][0],
                    1_000_000 + index,
                    f"{anchor.isoformat()}T09:30:00Z",
                    f"{(anchor + timedelta(days=14)).isoformat()}T09:30:00Z",
                    stations["Jita"],
                    stations["Jita"],
                    0,
                    fetch_time,
                    fetch_time,
                )
            )
            for record_id in range(3):
                type_id = item_pool[(index * 3 + record_id) % len(item_pool)]
                item_rows.append(
                    (
                        contract_id,
                        record_id + 1,
                        5_000_000 + index * 100 + record_id,
                        type_id,
                        500 + record_id * 250,
                        0,
                        1,
                        10,
                        20,
                        1,
                    )
                )
            contract_id += 1

        for index in range(2):
            bid = 18_000_000.0 + index * 9_000_000.0
            contract_rows.append(
                (
                    contract_id,
                    HUB_REGIONS["Jita"],
                    "auction",
                    f"Demo Auction #{index + 1}" if IS_DEMO_EN else f"演示拍卖合同 #{index + 1}",
                    bid,
                    bid * 1.35,
                    0.0,
                    0.0,
                    4_200.0 + index * 1_500.0,
                    5,
                    DEMO_ISSUERS[(index + 2) % len(DEMO_ISSUERS)][0],
                    1_000_000 + index,
                    f"{anchor.isoformat()}T10:45:00Z",
                    f"{(anchor + timedelta(days=10)).isoformat()}T10:45:00Z",
                    stations["Jita"],
                    stations["Jita"],
                    0,
                    fetch_time,
                    fetch_time,
                )
            )
            for record_id in range(2):
                type_id = item_pool[(index * 5 + record_id + 4) % len(item_pool)]
                item_rows.append(
                    (
                        contract_id,
                        record_id + 1,
                        5_000_000 + index * 200 + record_id,
                        type_id,
                        1_200 + record_id * 400,
                        0,
                        1,
                        0,
                        0,
                        1,
                    )
                )
            contract_id += 1

        conn.executemany(
            "INSERT OR REPLACE INTO public_contracts "
            "(contract_id, region_id, type, title, price, buyout, reward, collateral, volume, days_to_complete, "
            " issuer_id, issuer_corporation_id, date_issued, date_expired, start_location_id, end_location_id, "
            " for_corporation, fetch_time, items_fetched_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            contract_rows,
        )
        conn.executemany(
            "INSERT OR REPLACE INTO contract_items "
            "(contract_id, record_id, item_id, type_id, quantity, is_blueprint_copy, is_included, "
            " material_efficiency, time_efficiency, runs) VALUES (?,?,?,?,?,?,?,?,?,?)",
            item_rows,
        )
        conn.executemany(
            "INSERT OR REPLACE INTO contract_issuers (issuer_id, name, fetched_at) VALUES (?,?,?)",
            issuer_rows,
        )

        conn.execute("ANALYZE market_volume_snapshots")
        conn.commit()
    finally:
        conn.close()

    _set_user_version(target, _expected_version("mkt"))
    return {"outlier_type": outlier_type, "thick_type": thick_type, "history_types": hist_types}


def _expected_version(alias: str) -> int:
    """取代码里声明的 schema 版本（不硬编码，避免与 schema_migrations 漂移）。"""
    from services.infra.schema_migrations import DB_SCHEMA_VERSIONS

    return int(DB_SCHEMA_VERSIONS[alias])


# ════════════════════════════════════════════════════════════════
