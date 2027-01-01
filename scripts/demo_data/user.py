"""演示数据集 user.db / items.db / data/*.json / 图标构建器。"""

from __future__ import annotations

import json
import random
import shutil
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from .common import (
    ASSET_DAYS,
    CHAR_ALT,
    CHAR_MAIN,
    CHAR_NAMES,
    DEMO_ROOT,
    HANGAR_LINE,
    HANGAR_MAIN,
    HANGAR_REACTOR,
    HANGAR_TRADE,
    HUB_REGIONS,
    IS_DEMO_EN,
    MINERAL_TYPES,
    PLEX_TYPE_ID,
    SOURCE_DATA_DIR,
    SOURCE_DB_DIR,
    DemoPrices,
    _apply_ddl,
    _set_user_version,
    read_source_schema,
)
from .market import _expected_version
from .self_check import estimate_item_name

#  6. 建 user.db（内容全部虚构）
# ════════════════════════════════════════════════════════════════


def build_user_db(
    conn_ref: sqlite3.Connection, items: dict, prices: DemoPrices, market: dict, rng: random.Random, anchor: date
) -> dict:
    """建演示 user.db：机库 / 库存 / 蓝图 / 计划 / 快照 / 挂单 / 关注。"""
    ddl = read_source_schema(SOURCE_DB_DIR / "user.db")
    target = DEMO_ROOT / "database" / "user.db"
    _apply_ddl(target, ddl)

    outlier_type = int(market["outlier_type"])
    thick_type = int(market["thick_type"])
    price_of = lambda tid: float(prices.price.get(int(tid)) or 1000.0)  # noqa: E731

    conn = sqlite3.connect(target)
    try:
        # 旧 items.db 拆分迁移的完成标记（Main.py 见到它就早退；演示根不跑迁移）
        conn.execute(
            "INSERT OR REPLACE INTO _split_migration_complete (id, completed_at) VALUES (1, ?)",
            (f"{anchor.isoformat()} 09:00:00",),
        )

        # ── 机库（名字全部虚构） ──
        hangars = [
            (
                1,
                HANGAR_MAIN,
                "Demo Main Hangar (synthetic)" if IS_DEMO_EN else "演示用总仓（合成数据）",
                30000142,
                "npc_station",
                0.0,
                None,
            ),
            (
                2,
                HANGAR_LINE,
                "Demo Production Line (synthetic)" if IS_DEMO_EN else "演示用生产线（合成数据）",
                30000142,
                "engineering_complex",
                0.03,
                None,
            ),
            (
                3,
                HANGAR_REACTOR,
                "Demo Reactor (synthetic)" if IS_DEMO_EN else "演示用反应堆（合成数据）",
                30002187,
                "refinery",
                0.05,
                None,
            ),
            (
                4,
                HANGAR_TRADE,
                "Demo Trade Hub (synthetic)" if IS_DEMO_EN else "演示用贸易仓（合成数据）",
                30000142,
                "npc_station",
                0.0,
                None,
            ),
        ]
        conn.executemany(
            "INSERT OR REPLACE INTO hangars (id, name, notes, solar_system_id, facility_type, facility_tax, rigs) "
            "VALUES (?,?,?,?,?,?,?)",
            hangars,
        )

        # ── 库存：≥20 行，含图标、含 1 行薄盘离群 + 1 行正常厚盘 ──
        inventory_ids: list[int] = [outlier_type, thick_type]
        inventory_ids += [int(t) for t in MINERAL_TYPES]
        inventory_ids += [int(t) for t in items["plan_materials"][:30]]
        inventory_ids += [int(t) for t in items["materials"][:12]]
        inventory_ids += [int(t) for t in items["index_sample"][:6]]
        inventory_ids += [int(p[0]) for p in items["products"][:6]]
        seen: set[int] = set()
        ordered_ids = []
        for type_id in inventory_ids:
            if type_id and type_id not in seen and type_id not in (PLEX_TYPE_ID,):
                seen.add(type_id)
                ordered_ids.append(type_id)
        ordered_ids = ordered_ids[:52]

        inventory_rows = []
        for index, type_id in enumerate(ordered_ids):
            # 「市价不可信」的两行必须落在**仓库页默认机库（1 = 演示总仓）**里，
            # 否则底部那句「N 项市价不可信未计入」永远是 0（对照行同理）。
            if type_id in (outlier_type, thick_type):
                hangar_id = 1
            else:
                hangar_id = 1 if index % 3 else 2
            if type_id == outlier_type:
                quantity, cost = 120, price_of(thick_type)
            elif type_id == thick_type:
                quantity, cost = 2_400_000, price_of(type_id) * 0.9
            elif type_id in MINERAL_TYPES:
                quantity, cost = rng.randint(50_000, 4_000_000), price_of(type_id) * rng.uniform(0.85, 1.0)
            else:
                quantity, cost = rng.randint(2_000, 90_000), price_of(type_id) * rng.uniform(0.85, 1.0)
            inventory_rows.append((hangar_id, type_id, quantity, round(cost, 2), f"{anchor.isoformat()} 09:05:00"))
        conn.executemany(
            "INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price, created_at) VALUES (?,?,?,?,?)",
            inventory_rows,
        )

        # ── 蓝图：原图 + 拷贝混合，≥6 张 ──
        bp_plan_sources: list[int] = [int(p[1]) for p in items["products"][:6]]
        bp_plan_sources += [int(items["copy_bps"][index]) for index in range(3)]
        bp_plan_sources += [int(items["invention_bps"][0]), int(items["reactions"][0][1])]
        bp_rows = []
        for index, bp_type_id in enumerate(dict.fromkeys(bp_plan_sources)):
            is_bpo = 1 if index % 3 else 0
            runs = 0 if is_bpo else rng.randint(8, 40)
            bp_rows.append(
                (
                    index + 1,
                    1 if index % 2 else 2,
                    bp_type_id,
                    is_bpo,
                    rng.choice([0, 6, 8, 10]),
                    rng.choice([0, 12, 16, 20]),
                    runs,
                    1 if is_bpo else rng.randint(1, 4),
                    "Demo blueprint (synthetic)" if IS_DEMO_EN else "演示蓝图（合成数据）",
                    round(price_of(bp_type_id) * 0.02, 2),
                )
            )
        conn.executemany(
            "INSERT OR REPLACE INTO user_blueprints "
            "(id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, cost_per_run) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            bp_rows,
        )
        bpo_by_type = {int(row[2]): int(row[0]) for row in bp_rows if row[3] == 1}
        any_bp_by_type: dict[int, int] = {}
        for row in bp_rows:
            any_bp_by_type.setdefault(int(row[2]), int(row[0]))

        # ── 技能（角色设置页 / 精炼产率 / 产线容量都读它） ──
        conn.executemany(
            "INSERT OR REPLACE INTO user_skills (skill_type_id, level) VALUES (?,?)",
            [(skill_id, 5) for skill_id in (3380, 3388, 11450, 24268, 45746, 45748)],
        )

        # ── 生产计划：≥8 条，覆盖三种状态 × 制造/科研/反应，含子项拆解 ──
        plan_rows = _build_plan_rows(items, prices, any_bp_by_type, bpo_by_type, rng, anchor)
        columns = (
            "id, product_type_id, product_name, blueprint_type_id, runs, parallels, me_level, te_level, "
            "mat_hub, sell_hub, facility, char_name, status, profit, margin, score, material_cost, created_at, "
            "started_at, completed_at, iskph, notes, group_number, sub_level, output_location, market_margin, "
            "personal_margin, daily_output, materials_ready, calculated_time, facility_cost_mult, deposit_hangar_id, "
            "deposited, assigned_blueprint_id, mat_hangar_id, material_short, solar_system_id, deducted_materials, "
            "source_mother_ids, component_parent_type_id, demand, material_cost_snapshot, activity, decryptor_type_id, "
            "success_rate, research_target_level, actual_output_runs"
        )
        placeholders = ",".join("?" * len(columns.split(",")))
        conn.executemany(f"INSERT OR REPLACE INTO production_plans ({columns}) VALUES ({placeholders})", plan_rows)

        bindings = []
        for row in plan_rows:
            plan_id = int(row[0])
            assigned = row[columns.split(", ").index("assigned_blueprint_id")]
            if assigned:
                bindings.append((plan_id, int(assigned), int(row[4])))
        conn.executemany(
            "INSERT OR REPLACE INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?,?,?)",
            bindings,
        )

        # ── 资产快照：≥14 天（实际 120 天），总资产 = 库存 + 挂单 + 产线 + 钱包 ──
        wallet = 3_184_502_915.44
        inventory_value = 1_842_300_000.0
        line_value = 486_500_000.0
        snapshot_rows = []
        for offset in range(ASSET_DAYS - 1, -1, -1):
            day = (anchor - timedelta(days=offset)).isoformat()
            wobble = 1.0 + rng.uniform(-0.012, 0.016) + (ASSET_DAYS - offset) * 0.0004
            inv = round(inventory_value * wobble, 2)
            orders = round(820_000_000.0 * (1.0 + rng.uniform(-0.06, 0.08)), 2)
            line = round(line_value * (1.0 + rng.uniform(-0.05, 0.06)), 2)
            cash = round(wallet * (1.0 + rng.uniform(-0.02, 0.03)), 2)
            snapshot_rows.append(
                (day, round(inv + orders + line + cash, 2), orders, inv, line, cash, f"{day} 23:50:00")
            )
        conn.executemany(
            "INSERT OR REPLACE INTO asset_snapshots (snap_date, total, orders, inventory, line_value, wallet, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            snapshot_rows,
        )

        # ── 挂单：买单 + 卖单各若干（交易中心价格取自演示 market.db） ──
        order_types = ordered_ids[:12]
        order_rows = []
        for index, type_id in enumerate(order_types):
            is_buy = index % 2
            qty_total = rng.randint(5_000, 60_000)
            remain = int(qty_total * rng.uniform(0.35, 1.0))
            price = price_of(type_id) * (rng.uniform(0.90, 0.985) if is_buy else rng.uniform(1.02, 1.15))
            order_rows.append(
                (
                    880000000 + index,
                    is_buy,
                    round(price, 2),
                    qty_total,
                    remain,
                    60003760,
                    f"Demo Hub Station {index % 4 + 1}" if IS_DEMO_EN else f"演示枢纽空间站 {index % 4 + 1}",
                    type_id,
                    _item_name(conn_ref, type_id),
                    f"{(anchor - timedelta(days=index)).isoformat()}T11:20:00Z",
                    90,
                    900000000 + (index % 2),
                    0,
                    f"{anchor.isoformat()} 12:30:00",
                )
            )
        conn.executemany(
            "INSERT OR REPLACE INTO open_orders "
            "(order_id, is_buy, price, volume_total, volume_remain, location_id, location_name, type_id, type_name, "
            " issued, duration, char_id, is_corp, imported_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            order_rows,
        )

        conn.executemany(
            "INSERT OR REPLACE INTO order_events (order_id, applied_at, outcome, is_buy, price, volume, delta) "
            "VALUES (?,?,?,?,?,?,?)",
            [
                (880000000, f"{anchor.isoformat()} 10:05:00", "filled", 0, 1_250_000.0, 400, 500_000_000.0),
                (880000001, f"{anchor.isoformat()} 10:12:00", "filled", 1, 980_000.0, 250, -245_000_000.0),
                (880000002, f"{anchor.isoformat()} 10:31:00", "cancelled", 0, 640_000.0, 120, 0.0),
            ],
        )

        # ── 关注列表：4 个物品，其中 1 个触发价格阈值 ──
        watch_ids = [int(t) for t in [items["products"][0][0], items["products"][1][0], MINERAL_TYPES[0], outlier_type]]
        watch_rows = []
        for index, type_id in enumerate(watch_ids):
            sell_now = price_of(type_id) * 1.04
            if index == 2:  # 这一行触发：卖价 ≥ 阈值
                threshold_sell = round(sell_now * 0.95, 2)
                note = "Demo: sell alert triggered (synthetic)" if IS_DEMO_EN else "演示：已触发卖价提醒（合成数据）"
            else:
                threshold_sell = round(sell_now * 1.35, 2)
                note = "Demo watchlist (synthetic)" if IS_DEMO_EN else "演示关注（合成数据）"
            watch_rows.append(
                (
                    type_id,
                    HUB_REGIONS["Jita"],
                    note,
                    round(price_of(type_id) * 0.95, 2),
                    threshold_sell,
                    round(price_of(type_id) * 1.03, 2),
                    round(sell_now, 2),
                    round(price_of(type_id) * 0.98, 2),
                    f"{(anchor - timedelta(days=index + 2)).isoformat()} 08:00:00",
                    f"{anchor.isoformat()} 08:30:00",
                )
            )
        conn.executemany(
            "INSERT INTO watchlist_items "
            "(type_id, region_id, note, price_threshold_buy, price_threshold_sell, last_buy_price, last_sell_price, "
            " added_price, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            watch_rows,
        )

        # ── 采购清单 / 价格快照（页面次级区块） ──
        conn.executemany(
            "INSERT INTO procurement_items (type_id, item_name, quantity, hub, priority, status, notes, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [
                (
                    int(items["materials"][index]),
                    _item_name(conn_ref, int(items["materials"][index])),
                    50_000 + index * 8_000,
                    "Jita",
                    "normal",
                    "pending",
                    "Demo procurement item (synthetic)" if IS_DEMO_EN else "演示采购项（合成数据）",
                    f"{anchor.isoformat()} 09:20:00",
                )
                for index in range(6)
            ],
        )
        conn.executemany(
            "INSERT OR REPLACE INTO price_snapshots (type_id, region_id, sell_price, buy_price, snapshot_time) "
            "VALUES (?,?,?,?,?)",
            [
                (
                    int(t),
                    HUB_REGIONS["Jita"],
                    round(price_of(t) * 1.03, 2),
                    round(price_of(t) * 0.97, 2),
                    f"{(anchor - timedelta(days=offset)).isoformat()} 12:00:00",
                )
                for offset in range(5)
                for t in [items["products"][0][0], MINERAL_TYPES[0]]
            ],
        )

        # ── ESI 令牌：**只放明显不可用的演示占位**（不是任何真实凭据） ──
        conn.executemany(
            "INSERT OR REPLACE INTO esi_tokens "
            "(character_id, character_name, refresh_token, access_token, access_expires_at, updated_at) "
            "VALUES (?,?,?,?,?,?)",
            [
                (
                    900000001,
                    CHAR_MAIN,
                    "DEMO-PLACEHOLDER-TOKEN-NOT-A-REAL-CREDENTIAL",
                    None,
                    None,
                    f"{anchor.isoformat()} 08:00:00",
                ),
                (
                    900000002,
                    CHAR_ALT,
                    "DEMO-PLACEHOLDER-TOKEN-NOT-A-REAL-CREDENTIAL",
                    None,
                    None,
                    f"{anchor.isoformat()} 08:00:00",
                ),
            ],
        )

        conn.commit()
        stats = {
            "hangars": _count(conn, "hangars"),
            "inventory_items": _count(conn, "inventory_items"),
            "user_blueprints": _count(conn, "user_blueprints"),
            "production_plans": _count(conn, "production_plans"),
            "asset_snapshots": _count(conn, "asset_snapshots"),
            "open_orders": _count(conn, "open_orders"),
            "watchlist_items": _count(conn, "watchlist_items"),
            "plan_blueprint_bindings": _count(conn, "plan_blueprint_bindings"),
            "procurement_items": _count(conn, "procurement_items"),
            "price_snapshots": _count(conn, "price_snapshots"),
            "order_events": _count(conn, "order_events"),
            "esi_tokens": _count(conn, "esi_tokens"),
        }
    finally:
        conn.close()

    _set_user_version(target, _expected_version("user"))
    return stats


def _count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _item_name(conn_ref: sqlite3.Connection, type_id: int) -> str:
    row = conn_ref.execute("SELECT zh_name, en_name FROM item WHERE type_id = ?", (int(type_id),)).fetchone()
    fallback = f"Demo Item #{type_id}" if IS_DEMO_EN else f"演示物品 #{type_id}"
    if not row:
        return fallback
    primary, secondary = (row[1], row[0]) if IS_DEMO_EN else (row[0], row[1])
    return str(primary or secondary or fallback)


def _build_plan_rows(
    items: dict,
    prices: DemoPrices,
    any_bp: dict[int, int],
    bpo_by_type: dict[int, int],
    rng: random.Random,
    anchor: date,
) -> list[tuple]:
    """构造 ≥8 条演示计划：覆盖 pending/in_progress/ready、制造+科研+反应、含子项拆解。"""
    created = f"{anchor.isoformat()} 09:30:00"
    started = f"{anchor.isoformat()} 10:05:00"
    main_char, alt_char = CHAR_NAMES

    products = items["products"]
    reactions = items["reactions"]

    def product_plan(product_type_id: int, bp_type_id: int, _name: str = "") -> dict:
        bp_row_id = any_bp.get(int(bp_type_id))
        bound_id = bpo_by_type.get(int(bp_type_id))
        cost = float(prices.price.get(int(product_type_id)) or 1000.0) * 120
        return {
            "blueprint_type_id": int(bp_type_id),
            "assigned_blueprint_id": bound_id,
            "profit": round(cost * 0.22, 2),
            "margin": 22.0,
            "score": round(rng.uniform(60.0, 95.0), 1),
            "material_cost": round(cost, 2),
            "bound_id": bp_row_id,
        }

    # 计划 1（母项，pending，待启动 → 展示材料缺口）
    mother = product_plan(*products[0])
    row1 = _spec(
        id=1,
        product_type_id=int(products[0][0]),
        product_name=products[0][2],
        status="pending",
        char_name=main_char,
        runs=12,
        parallels=2,
        me_level=10,
        te_level=20,
        group_number=1,
        sub_level=0,
        mat_hangar_id=2,
        deposit_hangar_id=1,
        solar_system_id=30000142,
        demand=int(products[0][0]),
        source_mother_ids="",
        component_parent_type_id=None,
        output_location=HANGAR_MAIN,
        materials_ready=0,
        material_short="",
        notes="Demo: ready to start, shortage tracked" if IS_DEMO_EN else "演示：待启动，材料缺口由小助手显示",
        activity="manufacturing",
        **mother,
    )
    # 计划 2 / 3（子项，pending，引用母项 1）
    child_a = product_plan(*products[1])
    row2 = _spec(
        id=2,
        product_type_id=int(products[1][0]),
        product_name=products[1][2],
        status="pending",
        char_name=main_char,
        runs=6,
        parallels=1,
        me_level=8,
        te_level=16,
        group_number=1,
        sub_level=1,
        mat_hangar_id=2,
        deposit_hangar_id=1,
        solar_system_id=30000142,
        demand=48,
        source_mother_ids="1",
        component_parent_type_id=int(products[0][0]),
        output_location=HANGAR_MAIN,
        materials_ready=1,
        notes="Demo: sub-component of plan 1" if IS_DEMO_EN else "演示：母项 1 的自制件",
        activity="manufacturing",
        **child_a,
    )
    child_b = product_plan(*products[2])
    row3 = _spec(
        id=3,
        product_type_id=int(products[2][0]),
        product_name=products[2][2],
        status="pending",
        char_name=alt_char,
        runs=4,
        parallels=1,
        me_level=6,
        te_level=12,
        group_number=1,
        sub_level=1,
        mat_hangar_id=3,
        deposit_hangar_id=1,
        solar_system_id=30002187,
        demand=24,
        source_mother_ids="1",
        component_parent_type_id=int(products[0][0]),
        output_location=HANGAR_MAIN,
        materials_ready=1,
        notes="Demo: sub-component #2 of plan 1" if IS_DEMO_EN else "演示：母项 1 的自制件（第二张）",
        activity="manufacturing",
        **child_b,
    )
    # 计划 4（in_progress 制造）
    prod4 = product_plan(*products[3])
    row4 = _spec(
        id=4,
        product_type_id=int(products[3][0]),
        product_name=products[3][2],
        status="in_progress",
        char_name=main_char,
        runs=20,
        parallels=3,
        me_level=10,
        te_level=18,
        mat_hangar_id=2,
        deposit_hangar_id=1,
        solar_system_id=30000142,
        demand=0,
        output_location=HANGAR_MAIN,
        materials_ready=1,
        deducted_materials=json.dumps({str(int(products[4][0])): 1200}, ensure_ascii=False),
        material_cost_snapshot=json.dumps(
            {
                "total": 812_500_000.0,
                "unit": {str(int(products[4][0])): round(float(prices.price.get(int(products[4][0])) or 100.0), 2)},
            },
            ensure_ascii=False,
        ),
        notes="Demo: in production" if IS_DEMO_EN else "演示：生产中",
        activity="manufacturing",
        **prod4,
    )
    # 计划 5（in_progress 反应）
    reaction_product = reactions[0]
    reaction_bp_id = int(reaction_product[1])
    row5 = _spec(
        id=5,
        product_type_id=int(reaction_product[0]),
        product_name=reaction_product[2],
        blueprint_type_id=reaction_bp_id,
        assigned_blueprint_id=any_bp.get(reaction_bp_id),
        status="in_progress",
        char_name=alt_char,
        runs=30,
        parallels=2,
        me_level=0,
        te_level=0,
        mat_hangar_id=3,
        deposit_hangar_id=3,
        solar_system_id=30002187,
        demand=0,
        output_location=HANGAR_REACTOR,
        materials_ready=1,
        notes="Demo: reaction in progress" if IS_DEMO_EN else "演示：反应作业进行中",
        activity="reaction",
        profit=round(float(prices.price.get(int(reaction_product[0])) or 1000.0) * 90, 2),
        margin=18.5,
        score=78.0,
        material_cost=round(float(prices.price.get(int(reaction_product[0])) or 1000.0) * 130, 2),
    )
    # 计划 6（ready 制造，待下线）
    prod6 = product_plan(*products[5])
    row6 = _spec(
        id=6,
        product_type_id=int(products[5][0]),
        product_name=products[5][2],
        status="ready",
        char_name=main_char,
        runs=15,
        parallels=2,
        me_level=10,
        te_level=20,
        mat_hangar_id=2,
        deposit_hangar_id=1,
        solar_system_id=30000142,
        demand=0,
        output_location=HANGAR_MAIN,
        materials_ready=1,
        deposited=0,
        notes="Demo: ready to deliver" if IS_DEMO_EN else "演示：成品待下线",
        activity="manufacturing",
        **prod6,
    )
    # 计划 7（拷贝，pending）
    copy_bp = int(items["copy_bps"][0])
    row7 = _spec(
        id=7,
        product_type_id=copy_bp,
        product_name=_bp_display_name(bp_label="Demo Copy" if IS_DEMO_EN else "演示拷贝"),
        blueprint_type_id=copy_bp,
        assigned_blueprint_id=bpo_by_type.get(copy_bp),
        status="pending",
        char_name=main_char,
        runs=5,
        parallels=1,
        me_level=0,
        te_level=0,
        mat_hangar_id=1,
        solar_system_id=30000142,
        output_location=HANGAR_MAIN,
        materials_ready=1,
        notes="Demo: copying job (science)" if IS_DEMO_EN else "演示：拷贝作业（科研）",
        activity="copying",
        profit=0.0,
        margin=0.0,
        score=0.0,
        material_cost=round(float(prices.price.get(copy_bp) or 1000.0) * 0.5, 2),
    )
    # 计划 8（发明，pending，带解码器）
    invention_bp = int(items["invention_bps"][0])
    row8 = _spec(
        id=8,
        product_type_id=invention_bp,
        product_name=_bp_display_name(bp_label="Demo Invention" if IS_DEMO_EN else "演示发明"),
        blueprint_type_id=invention_bp,
        assigned_blueprint_id=any_bp.get(invention_bp),
        status="pending",
        char_name=alt_char,
        runs=4,
        parallels=1,
        me_level=0,
        te_level=0,
        mat_hangar_id=1,
        solar_system_id=30000142,
        output_location=HANGAR_MAIN,
        materials_ready=1,
        notes="Demo: invention job (science)" if IS_DEMO_EN else "演示：发明作业（科研）",
        activity="invention",
        decryptor_type_id=34268,
        success_rate=0.52,
        profit=0.0,
        margin=0.0,
        score=0.0,
        material_cost=round(float(prices.price.get(invention_bp) or 1000.0) * 0.35, 2),
    )
    # 计划 9 / 10（ME / TE 研究，pending）
    research_bp = int(items["copy_bps"][1])
    row9 = _spec(
        id=9,
        product_type_id=research_bp,
        product_name=_bp_display_name(bp_label="Demo ME Research" if IS_DEMO_EN else "演示材料效率研究"),
        blueprint_type_id=research_bp,
        assigned_blueprint_id=bpo_by_type.get(research_bp),
        status="pending",
        char_name=main_char,
        runs=1,
        parallels=1,
        me_level=8,
        te_level=0,
        mat_hangar_id=1,
        solar_system_id=30000142,
        output_location=HANGAR_MAIN,
        materials_ready=1,
        notes="Demo: ME research (science)" if IS_DEMO_EN else "演示：材料效率研究（科研）",
        activity="researching_material_efficiency",
        research_target_level=10,
        profit=0.0,
        margin=0.0,
        score=0.0,
        material_cost=round(float(prices.price.get(research_bp) or 1000.0) * 0.12, 2),
    )
    research_bp2 = int(items["copy_bps"][2])
    row10 = _spec(
        id=10,
        product_type_id=research_bp2,
        product_name=_bp_display_name(bp_label="Demo TE Research" if IS_DEMO_EN else "演示生产效率研究"),
        blueprint_type_id=research_bp2,
        assigned_blueprint_id=bpo_by_type.get(research_bp2),
        status="pending",
        char_name=alt_char,
        runs=1,
        parallels=1,
        me_level=0,
        te_level=10,
        mat_hangar_id=1,
        solar_system_id=30000142,
        output_location=HANGAR_MAIN,
        materials_ready=1,
        notes="Demo: TE research (science)" if IS_DEMO_EN else "演示：生产效率研究（科研）",
        activity="researching_time_efficiency",
        research_target_level=10,
        profit=0.0,
        margin=0.0,
        score=0.0,
        material_cost=round(float(prices.price.get(research_bp2) or 1000.0) * 0.12, 2),
    )
    # 计划 11（已完成） + 12（in_progress，第二个人物）
    prod11 = product_plan(*products[6])
    row11 = _spec(
        id=11,
        product_type_id=int(products[6][0]),
        product_name=products[6][2],
        status="completed",
        char_name=main_char,
        runs=8,
        parallels=1,
        me_level=10,
        te_level=20,
        mat_hangar_id=2,
        deposit_hangar_id=1,
        solar_system_id=30000142,
        output_location=HANGAR_MAIN,
        materials_ready=1,
        deposited=1,
        notes="Demo: completed" if IS_DEMO_EN else "演示：已完成",
        activity="manufacturing",
        **prod11,
    )
    prod12 = product_plan(*products[7])
    row12 = _spec(
        id=12,
        product_type_id=int(products[7][0]),
        product_name=products[7][2],
        status="in_progress",
        char_name=alt_char,
        runs=25,
        parallels=2,
        me_level=8,
        te_level=14,
        mat_hangar_id=3,
        deposit_hangar_id=3,
        solar_system_id=30002187,
        output_location=HANGAR_REACTOR,
        materials_ready=1,
        notes="Demo: second character line" if IS_DEMO_EN else "演示：第二个人物的产线",
        activity="manufacturing",
        **prod12,
    )

    rows = []
    for spec in (row1, row2, row3, row4, row5, row6, row7, row8, row9, row10, row11, row12):
        started_at = started if spec["status"] in ("in_progress", "running", "ready", "completed") else None
        completed_at = f"{anchor.isoformat()} 18:40:00" if spec["status"] == "completed" else None
        calculated_time = float(rng.randint(3_600, 96_000))
        rows.append(
            (
                spec["id"],
                spec["product_type_id"],
                spec["product_name"],
                spec["blueprint_type_id"],
                spec["runs"],
                spec["parallels"],
                spec["me_level"],
                spec["te_level"],
                "Jita",
                "Jita",
                HANGAR_LINE,
                spec["char_name"],
                spec["status"],
                spec["profit"],
                spec["margin"],
                spec["score"],
                spec["material_cost"],
                created,
                started_at,
                completed_at,
                round(spec["profit"] / max(calculated_time / 3600.0, 0.5), 2),
                spec["notes"],
                spec.get("group_number", 0),
                spec.get("sub_level", 0),
                spec["output_location"],
                round(spec["margin"] * 0.6, 2),
                round(spec["margin"] * 0.9, 2),
                round(max(spec["runs"] * spec["parallels"] / 12.0, 1.0), 2),
                spec.get("materials_ready", 1),
                calculated_time,
                1.0,
                spec.get("deposit_hangar_id"),
                spec.get("deposited", 0),
                spec.get("assigned_blueprint_id"),
                spec["mat_hangar_id"],
                spec.get("material_short", ""),
                spec["solar_system_id"],
                spec.get("deducted_materials", ""),
                spec.get("source_mother_ids", ""),
                spec.get("component_parent_type_id"),
                spec.get("demand", 0),
                spec.get("material_cost_snapshot", ""),
                spec["activity"],
                spec.get("decryptor_type_id"),
                spec.get("success_rate"),
                spec.get("research_target_level", 0),
                spec.get("actual_output_runs"),
            )
        )
    return rows


def _spec(**fields) -> dict:
    """把一堆关键字收成计划行的字段字典（便于与 `**base` 合并的 `dict(...)` 同义写法）。"""
    return fields


def _bp_display_name(bp_label: str) -> str:
    """科研计划的 `product_name`（产物是蓝图）—— 名字明显是演示数据。"""
    return f"{bp_label} (Demo Blueprint)" if IS_DEMO_EN else f"{bp_label}（演示蓝图）"


# ════════════════════════════════════════════════════════════════
#  7. 建 items.db（旧兼容单库：只要存在、有表、无数据）
# ════════════════════════════════════════════════════════════════


def build_items_db() -> int:
    """旧版 `items.db`：建表但**不写数据**。

    它的唯一作用是让 `core.paths.database_path()` 指得到东西、并让演示根与真实安装
    同形。真正防止 `Main._migrate_split_db()` 动演示库的是 user.db 里那条
    `_split_migration_complete` 标记（见 `build_user_db`）。
    """
    source = SOURCE_DB_DIR / "items.db"
    ddl = read_source_schema(source) if source.exists() else []
    target = DEMO_ROOT / "database" / "items.db"
    _apply_ddl(target, ddl)
    return len(ddl)


# ════════════════════════════════════════════════════════════════
#  8. data/*.json（全部合成）
# ════════════════════════════════════════════════════════════════


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_data_dir(anchor: date, market: dict) -> dict:
    """写演示根的 `data/` 配置：关掉一切需要联网/真实账号的东西。"""
    data_dir = DEMO_ROOT / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    # settings.json：**auto_update_enabled=False**（离线演示的关键开关）
    _write_json(
        data_dir / "settings.json",
        {
            "update_regions": list(HUB_REGIONS.keys()),
            "theme": "rhine-lab-dark",
            "language": "en-US" if IS_DEMO_EN else "zh-CN",
            "settings_version": 1,
            "default_mat_hangar_id": 2,
            "price_settings": {
                "mat_hub": "Jita",
                "mat_price_type": "sell",
                "mat_mult": 1.0,
                "prod_hub": "Jita",
                "prod_price_type": "sell",
                "prod_mult": 1.0,
            },
            "procurement_pin": True,
            "update_interval": 30,
            "auto_update_enabled": False,
            "window_pin": False,
            "font_size": 14,
            "production_launcher_pin": False,
            "default_research_hangar_id": 1,
            "default_deposit_hangar_id": 1,
            "default_trade_hangar_id": 4,
            "wallet_balance": 3_184_502_915.44,
            "esi_include_corp_wallet": False,
            "backup_enabled": False,
            "backup_keep": 5,
            "last_backup_date": "",
        },
    )

    # char_config.json：角色名与技能全部虚构
    _write_json(
        data_dir / "char_config.json",
        {
            "current": CHAR_MAIN,
            "characters": {
                CHAR_MAIN: {
                    "skills": _demo_skills(level=5),
                    "market": {hub.lower(): {"faction_standing": 5.0, "corp_standing": 5.0} for hub in HUB_REGIONS},
                    "implants": [None, None, None],
                },
                CHAR_ALT: {
                    "skills": _demo_skills(level=4),
                    "market": {hub.lower(): {"faction_standing": 4.0, "corp_standing": 4.0} for hub in HUB_REGIONS},
                    "implants": [None, None, None],
                },
            },
        },
    )

    # score_settings.json / 大盘页设置 / 制造浏览器设置
    _write_json(
        data_dir / "score_settings.json",
        {
            "mfg": {"hub": "Jita", "char": CHAR_MAIN, "tax": 0.0},
            "trade": {"bh": "Amarr", "sh": "Jita", "bs": "sell", "ss": "sell", "char": CHAR_ALT},
        },
    )
    _write_json(data_dir / "market_monitor_settings.json", {"guide_dismissed": True, "range_index": 2})
    _write_json(data_dir / "mfg_browser_settings.json", {"hub": "Jita", "category": 0, "search": ""})

    # 搜索历史（虚构关键词，全是演示物品名）
    _write_json(
        data_dir / "search_history.json",
        [
            {"query": estimate_item_name(34), "time": _epoch(anchor, 0)},
            {"query": estimate_item_name(39), "time": _epoch(anchor, 1)},
            {"query": "PLEX", "time": _epoch(anchor, 2)},
        ],
    )
    # 贸易购物车（A→B 价差排行的候选）
    _write_json(
        data_dir / "trade_cart.json",
        {
            "items": [
                {
                    "type_id": int(market["history_types"][3]),
                    "name": "Demo Candidate 1" if IS_DEMO_EN else "演示候选物品 1",
                    "from_hub": "Jita",
                    "to_hub": "Amarr",
                    "qty": 500,
                },
                {
                    "type_id": int(market["history_types"][9]),
                    "name": "Demo Candidate 2" if IS_DEMO_EN else "演示候选物品 2",
                    "from_hub": "Amarr",
                    "to_hub": "Dodixie",
                    "qty": 1200,
                },
            ]
        },
    )
    _write_json(data_dir / "window_geometry.json", {"x": 120, "y": 80, "width": 1600, "height": 1000})
    _write_json(data_dir / "update_progress.json", {"stage": "idle", "percent": 100})

    # 公共项目文件：terminology（术语/基础矿物覆盖名）从仓库复制，不是账号数据
    terminology = SOURCE_DATA_DIR / "terminology.json"
    if terminology.exists():
        shutil.copy2(terminology, data_dir / "terminology.json")

    (data_dir / "caches" / "icons").mkdir(parents=True, exist_ok=True)
    return {"data_dir": str(data_dir)}


def _demo_skills(level: int) -> dict:
    """演示角色技能表 —— 覆盖产线容量/精炼/发明/时间与材料效率用到的键。"""
    names = [
        "工业理论",
        "高级工业理论",
        "工业配置学",
        "高级工业配置学",
        "批量生产学",
        "高级量产技术",
        "实验室运作理论",
        "高级实验室运作理论",
        "大规模反应理论",
        "高级大规模反应理论",
        "提炼学概论",
        "提炼效率理论",
        "凡晶石处理技术",
        "科学原理",
        "研究概论",
        "冶金学",
        "高级量产技术",
    ]
    return dict.fromkeys(dict.fromkeys(names), level)


def _epoch(anchor: date, days_ago: int) -> float:
    return datetime(anchor.year, anchor.month, anchor.day, 12, 0, 0).timestamp() - days_ago * 86_400


# ════════════════════════════════════════════════════════════════
#  9. 图标（只复制被演示数据用到的几十个）
# ════════════════════════════════════════════════════════════════


def copy_icons(type_ids: list[int]) -> int:
    """从公共图标缓存里挑对应 type_id 的 PNG 复制（**不整目录复制**）。"""
    src_dir = SOURCE_DATA_DIR / "caches" / "icons"
    dst_dir = DEMO_ROOT / "data" / "caches" / "icons"
    dst_dir.mkdir(parents=True, exist_ok=True)
    if not src_dir.is_dir():
        return 0
    copied = 0
    for type_id in type_ids:
        src = src_dir / f"{int(type_id)}.png"
        if src.is_file():
            shutil.copy2(src, dst_dir / src.name)
            copied += 1
    return copied


# ════════════════════════════════════════════════════════════════
