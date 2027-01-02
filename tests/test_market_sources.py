"""统一多空间 MarketSource 注册表、流式同步、403/404 熔断、缺货兜底与 API 路由测试。"""

from __future__ import annotations

import asyncio
import sqlite3
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.market_sources import router as market_sources_router
from repositories.market_repository import MarketRepository
from services.infra import schema_migrations
from services.infra.schema_migrations_market_sources import _migrate_user_v31_to_v32
from services.infra.schema_migrations_mkt_bp import _migrate_mkt_v6_to_v7
from services.market import market_source_registry as registry
from services.market import market_source_sync as sync_mod


class _MemTestDb:
    def __init__(self, paths: dict[str, str]) -> None:
        self._paths = paths

    def connect(self, alias: str) -> sqlite3.Connection:
        return sqlite3.connect(self._paths[alias])

    def query_all(self, alias: str, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        conn = sqlite3.connect(self._paths[alias])
        conn.row_factory = sqlite3.Row
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()


@pytest.fixture
def ms_db(tmp_path, monkeypatch: pytest.MonkeyPatch) -> _MemTestDb:
    user_db = str(tmp_path / "user.db")
    mkt_db = str(tmp_path / "market.db")
    ref_db = str(tmp_path / "reference.db")

    _migrate_user_v31_to_v32(user_db)
    _migrate_user_v31_to_v32(user_db)
    _migrate_mkt_v6_to_v7(mkt_db)
    _migrate_mkt_v6_to_v7(mkt_db)

    mconn = sqlite3.connect(mkt_db)
    mconn.execute(
        "CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, "
        "buy_volume INTEGER, sell_volume INTEGER, adjusted_price REAL, fetch_time TEXT)"
    )
    mconn.execute("INSERT INTO market_prices VALUES (34, 10000002, 4.0, 5.0, 1000, 2000, 4.5, '2026-12-30T00:00:00')")
    mconn.commit()
    mconn.close()

    rconn = sqlite3.connect(ref_db)
    rconn.executescript(
        """
        CREATE TABLE region (region_id INTEGER PRIMARY KEY, region_name TEXT, zh_name TEXT);
        CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, region_id INTEGER, security REAL);
        CREATE TABLE station (station_id INTEGER PRIMARY KEY, station_name TEXT, solar_system_id INTEGER);
        INSERT INTO region VALUES (10000002, 'The Forge', '伏尔戈');
        INSERT INTO region VALUES (10000043, 'Domain', '域外');
        INSERT INTO region VALUES (10000042, 'Metropolis', '美特伯里斯');
        INSERT INTO region VALUES (10000032, 'Sinq Laison', '西玛尔');
        INSERT INTO region VALUES (10000030, 'Heimatar', '海姆达尔');
        INSERT INTO region VALUES (10000028, 'Molden Heath', '摩登赫斯');
        INSERT INTO solar_system VALUES (30000142, 'Jita', 10000002, 0.946);
        INSERT INTO solar_system VALUES (30002053, 'Hek', 10000042, 0.512);
        INSERT INTO solar_system VALUES (30002395, 'Aeddin', 10000028, 0.31);
        INSERT INTO station VALUES (60011866, 'Aeddin VII - Lowsec Hub', 30002395);
        """
    )
    rconn.commit()
    rconn.close()

    fake = _MemTestDb({"user": user_db, "mkt": mkt_db, "ref": ref_db})
    monkeypatch.setattr(registry, "get_db", lambda: fake)
    monkeypatch.setattr(sync_mod, "get_db", lambda: fake)
    return fake


def test_migrations_and_builtin_seeding(ms_db: _MemTestDb) -> None:
    assert schema_migrations.DB_SCHEMA_VERSIONS["user"] >= 32
    assert schema_migrations.DB_SCHEMA_VERSIONS["mkt"] >= 7

    items = registry.list_sources()
    ids = {x["source_id"] for x in items}
    assert "region:10000002" in ids
    assert "region:10000043" in ids
    assert len(items) == 5

    with pytest.raises(ValueError, match="禁止删除"):
        registry.delete_source("region:10000002")
    with pytest.raises(ValueError, match="禁止禁用"):
        registry.update_source("region:10000002", {"enabled": False})


def test_resolve_source_id_compat() -> None:
    assert registry.resolve_source_id("Jita") == "region:10000002"
    assert registry.resolve_source_id("jita") == "region:10000002"
    assert registry.resolve_source_id(10000042) == "region:10000042"
    assert registry.resolve_source_id("10000043") == "region:10000043"
    assert registry.resolve_source_id("station:60011866") == "station:60011866"
    assert registry.resolve_source_id("structure:1035466617946") == "structure:1035466617946"
    assert registry.resolve_source_id("") == "region:10000002"


def test_aggregate_orders_page_dedup_and_station_filter() -> None:
    agg: dict[int, list[float]] = {}
    seen: set[int] = set()
    page = [
        {
            "order_id": 1,
            "type_id": 34,
            "location_id": 60011866,
            "price": 5.0,
            "volume_remain": 100,
            "is_buy_order": True,
        },
        {
            "order_id": 1,
            "type_id": 34,
            "location_id": 60011866,
            "price": 5.0,
            "volume_remain": 100,
            "is_buy_order": True,
        },
        {
            "order_id": 2,
            "type_id": 34,
            "location_id": 60099999,
            "price": 9.9,
            "volume_remain": 500,
            "is_buy_order": True,
        },
        {
            "order_id": 3,
            "type_id": 34,
            "location_id": 60011866,
            "price": 6.5,
            "volume_remain": 40,
            "is_buy_order": False,
        },
        {
            "order_id": 4,
            "type_id": 34,
            "location_id": 60011866,
            "price": 6.2,
            "volume_remain": 60,
            "is_buy_order": False,
        },
    ]
    accepted = sync_mod.aggregate_orders_page(agg, page, filter_location_id=60011866, seen_order_ids=seen)
    assert accepted == 3
    assert agg[34] == [5.0, 6.2, 100.0, 100.0]


def test_price_with_meta_fallback_and_broker_fee_override(ms_db: _MemTestDb) -> None:
    created = registry.create_source(
        {
            "kind": "structure",
            "location_id": 1035466617946,
            "region_id": 10000028,
            "short_label": "00 主堡垒",
            "full_name": "Nullsec Keepstar",
            "custom_broker_fee_pct": 1.25,
            "auto_sync": True,
        }
    )
    assert created["source_id"] == "structure:1035466617946"
    assert registry.get_source_broker_fee_pct("structure:1035466617946") == 1.25

    repo = MarketRepository(ms_db)
    fb = repo.get_price_with_meta(34, "sell", "structure:1035466617946", allow_fallback=True)
    assert fb == {
        "price": 5.0,
        "is_fallback": True,
        "fallback_source": "region:10000002",
        "source_id": "structure:1035466617946",
    }

    sync_mod._write_source_prices_tx("structure:1035466617946", {34: [4.8, 5.9, 50, 80]}, "2026-12-30T01:00:00Z")
    direct = repo.get_price_with_meta(34, "sell", "structure:1035466617946", allow_fallback=True)
    assert direct["price"] == 5.9
    assert direct["is_fallback"] is False


def test_sync_circuit_breaker_403_404_and_304(ms_db: _MemTestDb, monkeypatch: pytest.MonkeyPatch) -> None:
    registry.create_source({"kind": "npc_station", "location_id": 60011866, "short_label": "Aeddin", "auto_sync": True})

    async def _fake_403(*_a: Any, **_kw: Any):
        return 403, None, {"X-ESI-Error-Limit-Remain": "100"}

    monkeypatch.setattr(sync_mod, "_fetch_esi_page", _fake_403)
    res403 = asyncio.run(sync_mod.sync_market_source_async("station:60011866", force=True))
    assert res403["status"] == "auth_error"
    src_after = registry.get_source("station:60011866")
    assert src_after is not None and src_after["auto_sync"] is False

    async def _fake_404(*_a: Any, **_kw: Any):
        return 404, None, {"X-ESI-Error-Limit-Remain": "100"}

    monkeypatch.setattr(sync_mod, "_fetch_esi_page", _fake_404)
    res404 = asyncio.run(sync_mod.sync_market_source_async("station:60011866", force=True))
    assert res404["status"] == "not_found"

    async def _fake_304(*_a: Any, **_kw: Any):
        return 304, None, {"X-ESI-Error-Limit-Remain": "100", "Expires": "Wed, 01 Jan 2099 00:00:00 GMT"}

    monkeypatch.setattr(sync_mod, "_fetch_esi_page", _fake_304)
    res304 = asyncio.run(sync_mod.sync_market_source_async("station:60011866", force=True))
    assert res304["ok"] is True and res304["not_modified"] is True


def test_market_sources_api_crud_and_search(ms_db: _MemTestDb) -> None:
    app = FastAPI()
    app.include_router(market_sources_router, prefix="/api/market-sources")
    client = TestClient(app)

    r_list = client.get("/api/market-sources")
    assert r_list.status_code == 200
    assert len(r_list.json()["items"]) == 5

    r_search = client.get("/api/market-sources/search-sde?q=Aeddin")
    assert r_search.status_code == 200
    assert any(x["source_id"] == "station:60011866" for x in r_search.json()["items"])

    r_create = client.post(
        "/api/market-sources",
        json={"kind": "npc_station", "location_id": 60011866, "short_label": "Aeddin Lowsec"},
    )
    assert r_create.status_code == 200
    assert r_create.json()["item"]["region_id"] == 10000028

    r_patch = client.patch(
        "/api/market-sources/station:60011866",
        json={"short_label": "Aeddin Hub"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["item"]["short_label"] == "Aeddin Hub"

    r_del = client.delete("/api/market-sources/station:60011866")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] == "station:60011866"


def test_sync_structure_uses_jwt_scopes_and_publishes_price_updated(
    ms_db: _MemTestDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    import json

    from services.esi import esi_oauth_tokens
    from services.infra.event_bus import EVENT_PRICES_UPDATED, get_event_bus
    from services.market import scoring_service

    def _make_jwt(scopes: list[str]) -> str:
        header = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b"=").decode("ascii")
        payload = base64.urlsafe_b64encode(json.dumps({"scp": scopes}).encode("utf-8")).rstrip(b"=").decode("ascii")
        return f"{header}.{payload}.sig"

    registry.create_source(
        {
            "kind": "structure",
            "location_id": 1035466617999,
            "region_id": 10000028,
            "short_label": "00 Keepstar",
            "full_name": "Nullsec Keepstar",
            "character_id": 1001,
            "auto_sync": True,
        }
    )

    token_missing = _make_jwt(["esi-markets.read_character_orders.v1"])

    async def _fake_tok_missing(_cid: int) -> tuple[str, int, str]:
        return token_missing, 1001, "Pilot Alpha"

    monkeypatch.setattr(esi_oauth_tokens, "get_valid_access_token", _fake_tok_missing)
    res_denied = asyncio.run(sync_mod.sync_market_source_async("structure:1035466617999", force=True))
    assert res_denied["ok"] is False
    assert res_denied["status"] == "auth_error"

    token_ok = _make_jwt([registry.STRUCTURE_MARKET_SCOPE])

    async def _fake_tok_ok(_cid: int) -> tuple[str, int, str]:
        return token_ok, 1001, "Pilot Alpha"

    async def _fake_200(*_a: Any, **_kw: Any):
        orders = [
            {
                "order_id": 101,
                "type_id": 34,
                "location_id": 1035466617999,
                "price": 7.5,
                "volume_remain": 200,
                "is_buy_order": False,
            }
        ]
        return 200, orders, {"X-ESI-Error-Limit-Remain": "100", "X-Pages": "1", "ETag": '"e1"'}

    published: list[dict[str, Any]] = []
    unsub = get_event_bus().subscribe(EVENT_PRICES_UPDATED, lambda payload: published.append(dict(payload or {})))
    invalidated: list[int] = []
    monkeypatch.setattr(esi_oauth_tokens, "get_valid_access_token", _fake_tok_ok)
    monkeypatch.setattr(sync_mod, "_fetch_esi_page", _fake_200)
    monkeypatch.setattr(scoring_service, "invalidate_cache", lambda: invalidated.append(1))
    try:
        res_ok = asyncio.run(sync_mod.sync_market_source_async("structure:1035466617999", force=True))
    finally:
        unsub()

    assert res_ok["ok"] is True
    assert res_ok["rows"] == 1
    assert len(invalidated) == 1
    assert any(p.get("source_id") == "structure:1035466617999" and p.get("rows") == 1 for p in published)
