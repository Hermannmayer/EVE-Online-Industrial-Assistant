"""回归测试：全物品商贸指标列/自定义市场源、全局默认市场源与工业/建议/对比接口解耦。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.routes.query.items import _calc_spread_pct
from services.infra import user_settings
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
    if body.get("items"):
        first = body["items"][0]
        assert "spread_pct" in first
        assert "daily_isk" in first
