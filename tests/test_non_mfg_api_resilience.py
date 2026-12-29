"""非制造高频模块的边界容错与空库防 500 测试网（estimate / market / commerce / inventory / query）。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from services.infra import schema_migrations


def _init_empty_schemas(db_dir: Path) -> None:
    """构造表结构齐全但零业务数据行的空 4 库，模拟已初始化但未拉取数据的场景。"""
    ref_conn = sqlite3.connect(str(db_dir / "reference.db"), timeout=30.0)
    try:
        ref_conn.executescript(
            """
            PRAGMA user_version = 1;
            CREATE TABLE IF NOT EXISTS item (
                type_id INTEGER PRIMARY KEY,
                zh_name TEXT,
                en_name TEXT,
                name TEXT,
                description TEXT DEFAULT '',
                volume REAL DEFAULT 1.0,
                packaged_volume REAL DEFAULT 1.0,
                base_price REAL DEFAULT 0.0,
                market_group_id INTEGER,
                group_id INTEGER DEFAULT 18,
                zh_group_name TEXT DEFAULT '',
                en_group_name TEXT DEFAULT '',
                category_id INTEGER DEFAULT 4,
                meta_group_id INTEGER DEFAULT 1,
                iconID INTEGER DEFAULT NULL,
                published INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS region (
                region_id INTEGER PRIMARY KEY,
                region_name TEXT DEFAULT '',
                zh_name TEXT DEFAULT '',
                en_name TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS solar_system (
                solar_system_id INTEGER PRIMARY KEY,
                solar_system_name TEXT DEFAULT '',
                zh_name TEXT DEFAULT '',
                en_name TEXT DEFAULT '',
                region_id INTEGER,
                constellation_id INTEGER,
                security REAL DEFAULT 0.9
            );
            CREATE TABLE IF NOT EXISTS stargate (
                stargate_id INTEGER PRIMARY KEY,
                solar_system_id INTEGER,
                destination_system_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS station (
                station_id INTEGER PRIMARY KEY,
                station_name TEXT DEFAULT '',
                corporation_id INTEGER DEFAULT NULL,
                solar_system_id INTEGER,
                region_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS market_tree (
                market_group_id INTEGER PRIMARY KEY,
                parent_group_id INTEGER,
                zh_name TEXT,
                en_name TEXT
            );
            CREATE TABLE IF NOT EXISTS structure_rigs (
                type_id INTEGER PRIMARY KEY,
                zh_name TEXT,
                en_name TEXT
            );
            CREATE TABLE IF NOT EXISTS refining_materials (
                type_id INTEGER,
                material_type_id INTEGER,
                quantity INTEGER
            );
            """
        )
        ref_conn.commit()
    finally:
        ref_conn.close()

    bp_conn = sqlite3.connect(str(db_dir / "blueprint.db"), timeout=30.0)
    try:
        bp_conn.executescript(
            """
            PRAGMA user_version = 3;
            CREATE TABLE IF NOT EXISTS blueprint_products (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                product_type_id INTEGER,
                quantity INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS blueprint_activities (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                time INTEGER DEFAULT 600
            );
            CREATE TABLE IF NOT EXISTS blueprint_materials (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                material_type_id INTEGER,
                quantity INTEGER DEFAULT 1,
                wastefactor REAL DEFAULT 0.1
            );
            CREATE TABLE IF NOT EXISTS blueprint_skills (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                skill_id INTEGER,
                level INTEGER DEFAULT 1
            );
            """
        )
        bp_conn.commit()
    finally:
        bp_conn.close()

    mkt_conn = sqlite3.connect(str(db_dir / "market.db"), timeout=30.0)
    try:
        mkt_conn.executescript(
            """
            PRAGMA user_version = 1;
            CREATE TABLE IF NOT EXISTS market_prices (
                region_id INTEGER,
                type_id INTEGER,
                sell_price REAL DEFAULT 0,
                buy_price REAL DEFAULT 0,
                sell_volume INTEGER DEFAULT 0,
                buy_volume INTEGER DEFAULT 0,
                adjusted_price REAL DEFAULT 0,
                fetch_time TEXT
            );
            CREATE TABLE IF NOT EXISTS contracts (
                contract_id INTEGER PRIMARY KEY,
                region_id INTEGER,
                type TEXT,
                price REAL DEFAULT 0,
                reward REAL DEFAULT 0,
                collateral REAL DEFAULT 0,
                volume REAL DEFAULT 0,
                status TEXT DEFAULT 'outstanding'
            );
            CREATE TABLE IF NOT EXISTS contract_items (
                record_id INTEGER PRIMARY KEY,
                contract_id INTEGER,
                type_id INTEGER,
                quantity INTEGER DEFAULT 1,
                is_included INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS price_history (
                region_id INTEGER,
                type_id INTEGER,
                date TEXT,
                average REAL DEFAULT 0,
                highest REAL DEFAULT 0,
                lowest REAL DEFAULT 0,
                volume INTEGER DEFAULT 0,
                order_count INTEGER DEFAULT 0
            );
            """
        )
        mkt_conn.commit()
    finally:
        mkt_conn.close()


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """构造完全隔离的空数据目录与 TestClient，避免污染开发仓库数据库。"""
    app_root = tmp_path / "resilience_root"
    db_dir = app_root / "database"
    db_dir.mkdir(parents=True, exist_ok=True)
    _init_empty_schemas(db_dir)
    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(app_root))
    for alias, filename in (
        ("ref", "reference.db"),
        ("mkt", "market.db"),
        ("user", "user.db"),
        ("bp", "blueprint.db"),
    ):
        target = str(db_dir / filename)
        monkeypatch.setitem(schema_migrations._DB_PATH_MAP, alias, target)
    schema_migrations.ensure_all_schemas()

    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as client:
        app.state.ensure_deferred_routes()
        yield client


def _assert_no_500(client: TestClient, cases: list[tuple[str, str, dict | None]]) -> None:
    """批量执行 (method, url, json_body) 请求，断言全部返回 < 500。"""
    failures: list[str] = []
    for method, url, payload in cases:
        if method == "GET":
            resp = client.get(url)
        elif method == "POST":
            resp = client.post(url, json=payload)
        elif method == "DELETE":
            resp = client.delete(url)
        else:
            raise ValueError(f"Unsupported method: {method}")
        if resp.status_code >= 500:
            failures.append(f"{method} {url} -> {resp.status_code}: {resp.text[:240]}")
    assert failures == [], "检测到未捕获 500：\n" + "\n".join(failures)


def test_estimate_resilience(isolated_client: TestClient) -> None:
    """估值接口在空文本、乱码、负数数量与空库场景下不得返回 500。"""
    _assert_no_500(
        isolated_client,
        [
            ("POST", "/api/estimate/parse", {"text": "", "region": "Jita"}),
            ("POST", "/api/estimate/parse", {"text": "!!!@@@###\n' OR 1=1 --\t-999", "region": "NoSuchHub"}),
            ("POST", "/api/estimate/parse", {"text": "A" * 5000, "region": "Jita"}),
            ("POST", "/api/estimate/recalc", {"items": [], "region": "Jita", "discount": -1.5}),
            (
                "POST",
                "/api/estimate/recalc",
                {"items": [{"type_id": -1, "qty": -100, "name": "ghost"}], "region": "Jita"},
            ),
            ("POST", "/api/estimate/add-to-hangar", {"hangar_id": 999999, "items": []}),
            ("POST", "/api/estimate/to-plan", {"items": [], "region": "Jita"}),
        ],
    )


def test_market_and_station_trading_resilience(isolated_client: TestClient) -> None:
    """市场行情与站内倒卖接口在空库、非法 ID 与极值参数下不得返回 500。"""
    _assert_no_500(
        isolated_client,
        [
            ("GET", "/api/market/prices", None),
            ("GET", "/api/market/prices?region_id=-1&type_id=0", None),
            ("GET", "/api/market/history/0", None),
            ("GET", "/api/market/history/-999?region_id=999999999", None),
            ("GET", "/api/market/index", None),
            ("POST", "/api/market/estimate", {"items": []}),
            ("GET", "/api/market/cart", None),
            ("GET", "/api/commerce/trade/profile", None),
            ("GET", "/api/commerce/station-trading/scan", None),
            (
                "GET",
                "/api/commerce/station-trading/scan?region_id=-1&min_daily_isk=-100&sort_by=__bad__&limit=999999",
                None,
            ),
            ("GET", "/api/commerce/station-trading/orderbook/0/0", None),
            ("GET", "/api/commerce/station-trading/orderbook/-1/-999", None),
            ("GET", "/api/commerce/trade/market-tree", None),
            ("GET", "/api/commerce/trade/rank?src_region=NoHub&dst_region=AlsoNone&limit=-5", None),
            ("GET", "/api/commerce/trade/liquidation?hangar_id=999999", None),
            ("GET", "/api/commerce/trade/cart", None),
        ],
    )


def test_contract_and_courier_resilience(isolated_client: TestClient) -> None:
    """合同、跑商与快递路由在空库、非法星系/合同 ID 与无 ESI 授权下不得返回 500。"""
    _assert_no_500(
        isolated_client,
        [
            ("GET", "/api/commerce/contracts/regions", None),
            ("GET", "/api/commerce/contracts/categories", None),
            ("GET", "/api/commerce/contracts", None),
            ("GET", "/api/commerce/contracts?region_id=-1&q=';DROP TABLE contracts;--&limit=-1", None),
            ("GET", "/api/commerce/contracts/personal", None),
            ("GET", "/api/commerce/contracts/-1/items", None),
            ("GET", "/api/commerce/contracts/999999999/bids", None),
            ("GET", "/api/commerce/contracts/task-status", None),
            ("GET", "/api/commerce/contracts/courier/scan", None),
            ("GET", "/api/commerce/contracts/courier/scan?max_jumps=-5&min_reward=-100", None),
            ("GET", "/api/commerce/contracts/courier/systems/search?q=' OR '1'='1", None),
            ("GET", "/api/commerce/contracts/courier/risk-presets", None),
            ("GET", "/api/commerce/contracts/courier/character-location", None),
            ("GET", "/api/commerce/hauling/scan?src_region=Jita&dst_region=Amarr&max_collateral=-10", None),
            ("POST", "/api/commerce/hauling/verify-depth", {"items": []}),
        ],
    )


def test_inventory_resilience(isolated_client: TestClient) -> None:
    """仓储接口在空库、不存在机库 ID 与未授权 ESI 预览下不得返回 500。"""
    _assert_no_500(
        isolated_client,
        [
            ("GET", "/api/inventory/hangars", None),
            ("GET", "/api/inventory/hangars/999999/stock", None),
            ("GET", "/api/inventory/hangars/-1/stock", None),
            ("GET", "/api/inventory/items", None),
            ("GET", "/api/inventory/items?hangar_id=999999", None),
            ("GET", "/api/inventory/items?hangar_id=-1", None),
            ("GET", "/api/inventory/blueprints", None),
            ("GET", "/api/inventory/blueprints?hangar_id=999999&q=' OR 1=1 --", None),
            ("GET", "/api/inventory/blueprints/categories", None),
            ("GET", "/api/inventory/esi/preview?character_id=0", None),
            ("POST", "/api/inventory/import/preview", {"text": "!!!bad!!!", "hangar_id": 999999}),
        ],
    )


def test_query_and_pulse_resilience(isolated_client: TestClient) -> None:
    """物品查询、看板与行情监测接口在空库、特殊字符与非法 type_id 下不得返回 500。"""
    _assert_no_500(
        isolated_client,
        [
            ("GET", "/api/query/suggest?q=", None),
            ("GET", "/api/query/suggest?q='; SELECT * FROM sqlite_master; --&limit=-1", None),
            ("GET", "/api/query/market-tree?manufacturable_only=false", None),
            ("GET", "/api/query/all-items?q=&limit=500", None),
            ("GET", "/api/query/all-items?group_id=-1&q=%%%___", None),
            ("GET", "/api/query/dashboard?range_key=invalid_range", None),
            ("GET", "/api/query/item/0?region=Jita", None),
            ("GET", "/api/query/item/-1?region=NoHub", None),
            ("GET", "/api/query/item/999999999/orders?region=Jita&force=false", None),
            ("GET", "/api/query/item/999999999/refine?qty=-10&region=Jita", None),
            ("GET", "/api/query/item/999999999/materials?qty=-5&bp_me=99", None),
            ("GET", "/api/query/item/999999999/advice?region=Jita", None),
            ("POST", "/api/query/compare", {"type_ids": [-1, 0, 999999999]}),
            ("GET", "/api/query/manufacturable?limit=10", None),
            ("GET", "/api/pulse/watchlist", None),
        ],
    )
