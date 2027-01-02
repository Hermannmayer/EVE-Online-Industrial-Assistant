"""演示数据集自检与估价剪贴板样本辅助。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .common import (
    _MARKER_FILE,
    _SOURCE_USER_ROWS_READ,
    ASSET_DAYS,
    DEMO_ROOT,
    HUB_REGIONS,
    SOURCE_DB_DIR,
)

#  10. 自检（逐项 PASS/FAIL；能用真实服务的就用真实服务）
# ════════════════════════════════════════════════════════════════


class Checker:
    def __init__(self) -> None:
        self.rows: list[tuple[bool, str]] = []

    def check(self, ok: bool, label: str, detail: str = "") -> bool:
        self.rows.append((bool(ok), label if not detail else f"{label}  ·  {detail}"))
        return bool(ok)

    def report(self) -> int:
        width = max((len(r[1]) for r in self.rows), default=0)
        for ok, label in self.rows:
            print(f"[自检] {'PASS' if ok else 'FAIL'}  {label.ljust(width)}")
        passed = sum(1 for ok, _ in self.rows if ok)
        print(f"[自检] {passed}/{len(self.rows)} 项通过")
        return 0 if passed == len(self.rows) else 1


def run_self_check(market: dict, stats_meta: dict) -> int:
    """逐项验证「每个页面所需的数据都在」。"""
    import sqlite3 as _sq

    from services.industry import plan_service
    from services.industry.plan_execution import check_materials
    from services.infra.init_check import (
        check_blueprint_names,
        check_blueprints,
        check_dogma_attrs,
        check_icons,
        check_implants,
        check_industry,
        check_item_names_ratio,
        check_items,
        check_market_tree,
        check_prices,
        check_schema,
        check_stations,
        check_structure_rigs,
        check_type_materials,
        check_universe,
    )
    from services.infra.schema_migrations import DB_SCHEMA_VERSIONS, get_db_version
    from services.market import watchlist_manager
    from services.market.market_browser_service import fetch_cross_region_spread
    from services.market.market_index_service import INDEX_KEYS, get_index_cards
    from services.market.market_movers_service import get_movers
    from services.storage import asset_snapshot_service, inventory_manager

    c = Checker()
    db_dir = DEMO_ROOT / "database"

    # ── 数据来源：schema 与真实库同形 + 版本号正确 ──
    for alias in ("ref", "mkt", "user", "bp"):
        version = get_db_version(alias)
        c.check(
            version == DB_SCHEMA_VERSIONS[alias],
            f"schema 版本 {alias}",
            f"v{version} / 期望 v{DB_SCHEMA_VERSIONS[alias]}",
        )
    c.check(check_schema(), "init_check.check_schema() 全库版本一致")

    # ── reference.db（整文件复制公共 SDE 派生库） ──
    named = check_items()
    c.check(named >= 50_000, "reference.item 带名行数 ≥50000", f"{named:,} 行")
    c.check(check_item_names_ratio() < 0.05, "reference.item 缺名比例 <5%", f"{check_item_names_ratio():.4f}")
    c.check(check_market_tree() > 500, "reference.market_tree >500", f"{check_market_tree()} 行")
    c.check(check_implants() > 30, "reference.item_dogma >30", f"{check_implants()} 行")
    c.check(check_industry() > 100, "reference.industry_system_costs >100", f"{check_industry()} 行")
    c.check(check_structure_rigs() > 80, "reference.structure_rigs >80", f"{check_structure_rigs()} 行")
    c.check(check_type_materials() > 0, "reference.reprocessing_materials >0", f"{check_type_materials()} 行")
    c.check(check_dogma_attrs() > 0, "reference.dogma_attribute >0", f"{check_dogma_attrs()} 行")
    c.check(check_stations() > 0, "reference.station >0", f"{check_stations()} 行")
    c.check(check_universe() > 0, "reference.solar_system >0", f"{check_universe()} 行")
    c.check(check_blueprint_names() < 100, "蓝图名称缺失 <100", f"{check_blueprint_names()} 行")

    # ── blueprint.db ──
    bp_rows = check_blueprints()
    c.check(bp_rows > 1_000, "blueprint_activities >1000", f"{bp_rows:,} 行")

    # ── market.db ──
    c.check(check_prices() > 0, "market_prices 有行", f"{check_prices():,} 行")
    conn = _sq.connect(f"file:{(db_dir / 'market.db').as_posix()}?mode=ro", uri=True)
    try:
        hub_regions = int(conn.execute("SELECT COUNT(DISTINCT region_id) FROM market_prices").fetchone()[0])
        history_days = int(conn.execute("SELECT COUNT(DISTINCT date) FROM price_history").fetchone()[0])
        history_types = int(conn.execute("SELECT COUNT(DISTINCT type_id) FROM price_history").fetchone()[0])
        index_days = int(conn.execute("SELECT COUNT(DISTINCT date) FROM market_index_daily").fetchone()[0])
        index_keys = int(conn.execute("SELECT COUNT(DISTINCT type_id) FROM market_index_daily").fetchone()[0])
        snap_days = int(conn.execute("SELECT COUNT(DISTINCT date) FROM market_volume_snapshots").fetchone()[0])
        contracts = {
            row[0]: int(row[1])
            for row in conn.execute("SELECT type, COUNT(*) FROM public_contracts GROUP BY type").fetchall()
        }
        contract_items = int(conn.execute("SELECT COUNT(*) FROM contract_items").fetchone()[0])
        issuers = int(conn.execute("SELECT COUNT(*) FROM contract_issuers").fetchone()[0])
        spread_types = int(
            conn.execute(
                "SELECT COUNT(DISTINCT type_id) FROM market_prices WHERE region_id IN (10000002, 10000043)"
            ).fetchone()[0]
        )
    finally:
        conn.close()
    c.check(hub_regions == len(HUB_REGIONS), "物品查询 · 五中心买卖价", f"{hub_regions} 个贸易中心")
    c.check(
        history_days >= 30 and history_types >= 10,
        "市场监控 · 逐日成交历史",
        f"{history_days} 天 / {history_types} 个物品",
    )
    c.check(
        index_days >= 30 and index_keys == len(INDEX_KEYS),
        "市场监控 · 大盘指数序列",
        f"{index_keys} 条 × {index_days} 天",
    )
    c.check(snap_days >= 2, "市场贸易 · 挂单量快照", f"{snap_days} 天")
    c.check(contracts.get("courier", 0) >= 2, "合同市场 · 运输合同", f"{contracts.get('courier', 0)} 条")
    c.check(
        contracts.get("item_exchange", 0) >= 2, "合同市场 · 物品交换合同", f"{contracts.get('item_exchange', 0)} 条"
    )
    c.check(
        contract_items > 0 and issuers > 0,
        "合同市场 · 内容物与发行方",
        f"{contract_items} 行内容物 / {issuers} 个发行方",
    )
    c.check(spread_types > 0, "市场贸易 · A→B 跨区价差候选", f"{spread_types} 个物品有两个中心的价格")

    # 真实服务实测：指数卡 / 异动榜 / 跨区排行
    cards = get_index_cards()
    with_value = [card for card in cards if card.get("value") is not None]
    c.check(
        len(with_value) == len(INDEX_KEYS), "get_index_cards() 五条指数都有点位", f"{len(with_value)}/{len(INDEX_KEYS)}"
    )
    movers = get_movers(days=3, limit=50)
    c.check(len(movers) > 0, "get_movers(days=3) 异动榜有行", f"{len(movers)} 行")
    rank = fetch_cross_region_spread(10000002, 10000043)
    c.check(len(rank) > 0, "fetch_cross_region_spread(Jita→Amarr) 有行", f"{len(rank)} 行")
    rank_filtered = fetch_cross_region_spread(
        10000002, 10000043, group_ids=_first_market_group(int(market["thick_type"]))
    )
    c.check(len(rank_filtered) > 0, "跨区排行 · 按分类筛选可用", f"{len(rank_filtered)} 行")

    # ── 离群价 / 正常厚盘的实测判定（新版「⚠ 市价不可信」） ──
    from domain.market_depth import sell_price_reliable

    outlier_row = _market_row(db_dir / "market.db", int(market["outlier_type"]), 10000002)
    thick_row = _market_row(db_dir / "market.db", int(market["thick_type"]), 10000002)
    outlier_ok = sell_price_reliable(outlier_row) is False
    thick_ok = sell_price_reliable(thick_row) is True
    c.check(
        outlier_ok,
        "domain.market_depth.sell_price_reliable(离群价) is False",
        f"type {market['outlier_type']} 卖价 {outlier_row['sell_price']:,.0f} / 卖量 {outlier_row['sell_volume']:,}",
    )
    c.check(
        thick_ok,
        "domain.market_depth.sell_price_reliable(厚盘) is True",
        f"type {market['thick_type']} 卖量 {thick_row['sell_volume']:,}",
    )

    # ── user.db ──
    conn = _sq.connect(f"file:{(db_dir / 'user.db').as_posix()}?mode=ro", uri=True)
    try:
        counts = {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in (
                "hangars",
                "inventory_items",
                "user_blueprints",
                "production_plans",
                "asset_snapshots",
                "open_orders",
                "watchlist_items",
                "order_events",
            )
        }
        plan_statuses = {str(r[0]) for r in conn.execute("SELECT DISTINCT status FROM production_plans").fetchall()}
    finally:
        conn.close()
    for table, label, minimum in (
        ("hangars", "user.hangars", 4),
        ("inventory_items", "user.inventory_items（仓库行数）", 20),
        ("user_blueprints", "user.user_blueprints（蓝图张数）", 6),
        ("production_plans", "user.production_plans（计划条数）", 8),
        ("asset_snapshots", "user.asset_snapshots（资产折线）", 14),
        ("open_orders", "user.open_orders（挂单列表）", 2),
        ("watchlist_items", "user.watchlist_items（关注列表）", 3),
    ):
        c.check(counts[table] >= minimum, f"{label} ≥{minimum}", f"{counts[table]} 行")
    c.check(
        {"pending", "in_progress", "ready"} <= plan_statuses,
        "工业制造 · 覆盖 pending/in_progress/ready",
        "、".join(sorted(plan_statuses)),
    )

    # 蓝图：原图 + 拷贝并存
    blueprints = inventory_manager.get_blueprints(None)
    c.check(len(blueprints) >= 6, "仓库管理 · 蓝图行数 ≥6", f"{len(blueprints)} 张")
    c.check(
        any(b.get("is_bpo") for b in blueprints) and any(not b.get("is_bpo") for b in blueprints),
        "仓库管理 · 原图与拷贝并存",
    )

    # 库存：图标 / 计划占用 / 缺口 / 占用资金 / 不可信市价
    items_rows = inventory_manager.get_items(1, include_derived=True)
    c.check(len(items_rows) >= 1, "仓库管理 · 机库 1 有库存行", f"{len(items_rows)} 行")
    icons_ok = sum(
        1 for row in items_rows if (DEMO_ROOT / "data" / "caches" / "icons" / f"{row['type_id']}.png").is_file()
    )
    c.check(icons_ok >= 10, "仓库管理 · 库存行有图标", f"{icons_ok}/{len(items_rows)} 行有 PNG")
    all_hangar_items = [row for hid in (1, 2, 3, 4) for row in inventory_manager.get_items(hid, include_derived=True)]
    c.check(any(int(row.get("plan_usage") or 0) > 0 for row in all_hangar_items), "仓库管理 · 「规划占用」列有数")
    c.check(
        any(int(row.get("plan_usage") or 0) - int(row.get("quantity") or 0) > 0 for row in all_hangar_items),
        "仓库管理 · 「缺口」列有数",
    )
    c.check(
        all(float(row.get("cost_price") or 0) > 0 for row in items_rows),
        "仓库管理 · 「占用资金」列有数（成本价非 0）",
    )
    total_value = inventory_manager.get_total_value(1, price_type="sell")
    c.check(
        int(total_value.get("unreliable_count") or 0) >= 1 and float(total_value.get("unreliable_total") or 0) > 0,
        "仓库管理 · 「N 项市价不可信未计入」有数",
        f"{total_value.get('unreliable_count')} 项 / {float(total_value.get('unreliable_total') or 0):,.0f} ISK",
    )

    # 计划：类别覆盖 + 子项拆解 + 待启动小助手缺口
    plans = plan_service.load_plans("全部")
    wizard_plans = plan_service.load_plans_for_wizard()
    categories = {str(p.get("category") or "") for p in plans}
    c.check(
        {"manufacturing", "research", "reaction"} <= categories,
        "工业制造 · 覆盖制造+科研+反应三类活动",
        "、".join(sorted(c for c in categories if c)),
    )
    c.check(
        any(int(p.get("sub_level") or 0) > 0 for p in plans)
        and any(str(p.get("source_mother_ids") or "").strip() for p in plans),
        "工业制造 · 子项拆解（sub_level + source_mother_ids）",
    )
    c.check(len(wizard_plans) >= 8, "工业制造 · 待启动小助手数据源 ≥8 条", f"{len(wizard_plans)} 条")
    pending = next((p for p in plans if p.get("status") == "pending" and p.get("mat_hangar_id")), None)
    shortfalls = check_materials(pending, pending.get("mat_hangar_id")) if pending else []
    c.check(len(shortfalls) > 0, "工业制造 · 「待启动小助手」材料缺口 >0", f"{len(shortfalls)} 种缺料")

    # 关注列表：阈值触发
    watch = watchlist_manager.get_watchlist()
    conn = _sq.connect(f"file:{(db_dir / 'user.db').as_posix()}?mode=ro", uri=True)
    conn.execute(f"ATTACH DATABASE '{(db_dir / 'market.db').as_posix()}' AS mkt")
    try:
        triggered = int(
            conn.execute(
                "SELECT COUNT(*) FROM watchlist_items wi JOIN mkt.market_prices mp "
                " ON mp.type_id = wi.type_id AND mp.region_id = wi.region_id "
                "WHERE wi.price_threshold_sell IS NOT NULL AND mp.sell_price >= wi.price_threshold_sell"
            ).fetchone()[0]
        )
    finally:
        conn.close()
    c.check(len(watch) >= 3, "市场监控 · 关注列表 3~5 个物品", f"{len(watch)} 个")
    c.check(triggered >= 1, "市场监控 · 有 1 个关注触发价格阈值", f"{triggered} 个触发")

    # 资产折线：≥14 天且五条线都有值
    series = asset_snapshot_service.load_series(ASSET_DAYS)
    non_zero = {
        key: sum(1 for row in series if float(row.get(key) or 0) > 0)
        for key in ("total", "orders", "inventory", "line_value", "wallet")
    }
    c.check(len(series) >= 14, "物品查询 · 资产折线 ≥14 天快照", f"{len(series)} 天")
    c.check(all(count == len(series) for count in non_zero.values()), "物品查询 · 资产折线 5 条线都有值", str(non_zero))

    # 挂单列表：买 + 卖各有行
    conn = _sq.connect(f"file:{(db_dir / 'user.db').as_posix()}?mode=ro", uri=True)
    try:
        buy_orders = int(conn.execute("SELECT COUNT(*) FROM open_orders WHERE is_buy = 1").fetchone()[0])
        sell_orders = int(conn.execute("SELECT COUNT(*) FROM open_orders WHERE is_buy = 0").fetchone()[0])
        type_name_missing = int(
            conn.execute("SELECT COUNT(*) FROM open_orders WHERE COALESCE(type_name, '') = ''").fetchone()[0]
        )
    finally:
        conn.close()
    c.check(
        buy_orders > 0 and sell_orders > 0 and type_name_missing == 0,
        "物品查询 · 挂单列表（买单/卖单分表）",
        f"买 {buy_orders} / 卖 {sell_orders}",
    )

    # 估价页：物品搜索 + 买/卖价 + 体积 + 精炼价值
    from core.container import get_container
    from services.infra.name_resolver import resolve_item_name

    pricing = get_container().pricing_service
    refining = get_container().refining_service
    clipboard_items = _estimate_clipboard_types()
    price_ok = all(pricing.get_price(tid, "sell", "Jita") for tid in clipboard_items)
    buy_ok = all(pricing.get_price(tid, "buy", "Jita") for tid in clipboard_items)
    c.check(price_ok and buy_ok, "估价页 · 剪贴板物品的买/卖单价都有数", f"{len(clipboard_items)} 个物品")
    ore_type = _first_refinable_ore()
    refine = refining.calc_value(ore_type, quantity=1_000, price_hub="Jita")
    c.check(
        len(refine.get("output") or []) > 0 and refine.get("total_value", 0) > 0,
        "估价页 · 精炼价值可算",
        f"矿石 type {ore_type}",
    )
    c.check(all(_item_volume(tid) > 0 for tid in clipboard_items), "估价页 · 体积列有数")
    _ = resolve_item_name

    # 图标缓存与离线开关
    cached, total = check_icons()
    c.check(cached >= 30, "data/caches/icons 至少几十个图标", f"{cached} 个 PNG（全集 {total}）")
    settings = json.loads((DEMO_ROOT / "data" / "settings.json").read_text(encoding="utf-8"))
    c.check(settings.get("auto_update_enabled") is False, "settings.json auto_update_enabled=false（离线演示）")
    c.check((DEMO_ROOT / "data" / "char_config.json").is_file(), "data/char_config.json（虚构角色）")
    c.check((DEMO_ROOT / "data" / "terminology.json").is_file(), "data/terminology.json 已就位")

    # ── 红线证据：从未读过 user.db 的数据行 ──
    c.check(
        _SOURCE_USER_ROWS_READ == 0,
        "红线：未对 user.db 执行任何数据行查询",
        f"非 schema 查询 {_SOURCE_USER_ROWS_READ} 次",
    )
    c.check(
        SOURCE_DB_DIR / "user.db" != db_dir / "user.db" and (db_dir / "user.db").stat().st_size < 5_000_000,
        "红线：演示 user.db 是新建文件（不是真实库的拷贝）",
        f"{(db_dir / 'user.db').stat().st_size:,} 字节",
    )
    c.check((DEMO_ROOT / _MARKER_FILE).is_file(), "演示根标记文件存在（防误用）")
    return c.report()


def _market_row(db_path: Path, type_id: int, region_id: int) -> dict:
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT type_id, region_id, buy_price, sell_price, buy_volume, sell_volume FROM market_prices "
            "WHERE type_id = ? AND region_id = ?",
            (int(type_id), int(region_id)),
        ).fetchone()
    finally:
        conn.close()
    return {
        "type_id": row[0],
        "region_id": row[1],
        "buy_price": row[2],
        "sell_price": row[3],
        "buy_volume": row[4],
        "sell_volume": row[5],
    }


def _demo_product_type_id() -> int:
    """演示用「第一个可制造品」的 type_id（与 `pick_demo_items` 同一排序口径）。"""
    conn = sqlite3.connect(f"file:{(DEMO_ROOT / 'database' / 'reference.db').as_posix()}?mode=ro", uri=True)
    conn.execute(f"ATTACH DATABASE '{(DEMO_ROOT / 'database' / 'blueprint.db').as_posix()}' AS bp")
    try:
        row = conn.execute(
            """
            SELECT bp.product_type_id
              FROM bp.blueprint_products bp
              JOIN item i ON i.type_id = bp.product_type_id
             WHERE bp.activity = 'manufacturing'
               AND i.market_group_id IS NOT NULL
               AND COALESCE(i.zh_name, '') <> ''
               AND bp.product_type_id > 0
             GROUP BY bp.product_type_id
             ORDER BY bp.product_type_id
             LIMIT 1
            """
        ).fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def _first_market_group(type_id: int) -> list[int]:
    """某个演示物品所属的市场分类 id（「按分类筛选」要能筛出至少一行）。"""
    conn = sqlite3.connect(f"file:{(DEMO_ROOT / 'database' / 'reference.db').as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT market_group_id FROM item WHERE type_id = ? AND market_group_id IS NOT NULL",
            (int(type_id),),
        ).fetchone()
        return [int(row[0])] if row else []
    finally:
        conn.close()


def _estimate_clipboard_types() -> list[int]:
    """估价页剪贴板演示条目对应的 type_id（价格/体积/精炼都得有数）。"""
    return [type_id for type_id, _qty in ESTIMATE_ITEMS]


def _item_volume(type_id: int) -> float:
    conn = sqlite3.connect(f"file:{(DEMO_ROOT / 'database' / 'reference.db').as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT COALESCE(volume, 0) FROM item WHERE type_id = ?", (int(type_id),)).fetchone()
        return float(row[0] or 0.0)
    finally:
        conn.close()


def _first_refinable_ore() -> int:
    conn = sqlite3.connect(f"file:{(DEMO_ROOT / 'database' / 'reference.db').as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT i.type_id FROM item i WHERE i.category_id = 25 "
            "AND EXISTS (SELECT 1 FROM reprocessing_materials rm WHERE rm.type_id = i.type_id) "
            "AND COALESCE(i.en_group_name, '') <> '' ORDER BY i.type_id LIMIT 1"
        ).fetchone()
        return int(row[0])
    finally:
        conn.close()


# ════════════════════════════════════════════════════════════════
#  11. 逐页截图（可选；README 配图用）
# ════════════════════════════════════════════════════════════════

#: 估价页演示剪贴板条目：`(type_id, 数量)`。名称从演示 reference.db 现查（就是 SDE 中文名）。
ESTIMATE_ITEMS: tuple[tuple[int, int], ...] = ((34, 120_000), (35, 48_000), (36, 12_500), (38, 3_200), (39, 900))


def estimate_item_name(type_id: int) -> str:
    """演示物品的中文名（查演示 reference.db；查不到退回 `演示矿物 #id`）。"""
    conn = sqlite3.connect(f"file:{(DEMO_ROOT / 'database' / 'reference.db').as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT zh_name, en_name FROM item WHERE type_id = ?", (int(type_id),)).fetchone()
    finally:
        conn.close()
    if not row:
        return f"演示矿物 #{type_id}"
    return str(row[0] or row[1] or f"演示矿物 #{type_id}")


def build_estimate_clipboard_text() -> str:
    """游戏「物品」窗口 Ctrl+A/C 的制表符格式：名称 / 数量 / 分组 / 体积 / 估价。"""
    return "\n".join(f"{estimate_item_name(type_id)}\t{qty}\t演示分组\t0 m³\t0 ISK" for type_id, qty in ESTIMATE_ITEMS)


# ════════════════════════════════════════════════════════════════
