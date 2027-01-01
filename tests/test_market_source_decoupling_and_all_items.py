"""回归测试：全物品商贸指标列/自定义市场源、全局默认市场源与工业/建议/对比接口解耦。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.routes.query import items as query_items_route
from api.routes.query.items import _calc_spread_pct
from services.infra import user_settings
from services.market import market_browser_service
from services.market import market_source_registry as ms_reg


def test_calc_spread_pct_semantics() -> None:
    assert _calc_spread_pct(100.0, 125.0) == 20.0
    assert _calc_spread_pct(0.0, 125.0) is None
    assert _calc_spread_pct(100.0, 0.0) is None
    assert _calc_spread_pct(150.0, 100.0) == -50.0


def test_default_market_source_roundtrip(tmp_path, monkeypatch) -> None:
    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(user_settings, "SETTINGS_PATH", str(settings_file))
    monkeypatch.setattr(
        ms_reg,
        "get_source",
        lambda sid: (
            {
                "source_id": sid,
                "region_id": 10000043,
                "short_label": "4-4",
                "full_name": "Test Keepstar",
            }
            if sid == "structure:1030000000001"
            else None
        ),
    )

    assert user_settings.get_default_market_source() == "Jita"
    assert user_settings.set_default_market_source("Amarr") == "Amarr"
    assert user_settings.get_default_market_source() == "Amarr"

    saved = user_settings.set_default_market_source("structure:1030000000001")
    assert saved == "structure:1030000000001"
    assert user_settings.get_default_market_source() == "structure:1030000000001"


def test_market_sources_default_api_and_all_items_fields(monkeypatch) -> None:
    from api.app import create_app

    monkeypatch.setattr(user_settings, "get_default_market_source", lambda: "Amarr")
    monkeypatch.setattr(user_settings, "set_default_market_source", lambda raw: raw)

    class _FakeDb:
        def query_by_ids(self, _alias, _sql, _ids, **_kwargs):
            return [
                {"type_id": 34, "zh_group_name": "矿物", "zh_category_name": "材料"},
                {"type_id": 35, "zh_group_name": "矿物", "zh_category_name": "材料"},
            ]

        def query_all(self, _alias, _sql, _params=()):
            return [{"zh_group_name": "矿物"}]

    monkeypatch.setattr(query_items_route, "get_db", lambda: _FakeDb())
    monkeypatch.setattr(
        market_browser_service,
        "fetch_items",
        lambda _ids, _rid, manufacturable_only=False: [
            {
                "id": 34,
                "mg": 18,
                "z": "三钛合金",
                "e": "Tritanium",
                "v": 0.01,
                "bp": 100.0,
                "sp": 125.0,
                "ap": 112.5,
                "bv": 1000,
                "sv": 500,
            },
            {
                "id": 35,
                "mg": 18,
                "z": "类晶体胶矿",
                "e": "Pyerite",
                "v": 0.01,
                "bp": 0.0,
                "sp": 50.0,
                "ap": 50.0,
                "bv": 0,
                "sv": 200,
            },
        ],
    )
    monkeypatch.setattr(query_items_route, "_batch_daily_isk", lambda _db, _tids, _rid: {34: 123456.78})

    client = TestClient(create_app())
    r_list = client.get("/api/market-sources")
    assert r_list.status_code == 200
    assert r_list.json().get("default_source") == "Amarr"

    r_patch = client.patch("/api/market-sources/default", json={"source_id": "Dodixie"})
    assert r_patch.status_code == 200
    assert r_patch.json() == {"ok": True, "default_source": "Dodixie"}

    r_all = client.get("/api/query/all-items?region=Jita&limit=5")
    assert r_all.status_code == 200
    body = r_all.json()
    assert body.get("source_id") == "region:10000002"
    assert len(body["items"]) == 2
    assert body["items"][0]["spread_pct"] == 20.0
    assert body["items"][0]["daily_isk"] == 123456.78
    assert body["items"][1]["spread_pct"] is None
