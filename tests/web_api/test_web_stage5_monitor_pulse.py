"""阶段 5 回归测试：市场监测 Watchlist 与 MarketPulse 全部子面板后端契约（零 PySide6 依赖）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from api.routes import pulse as pulse_route

pytestmark = pytest.mark.web_api


def _seed_history(db: Any) -> None:
    with db.write_transaction("mkt") as conn:
        dates = [
            "2026-12-10",
            "2026-12-15",
            "2026-12-18",
            "2026-12-20",
            "2026-12-22",
            "2026-12-24",
        ]
        for idx, d in enumerate(dates):
            tri = 4.0 + idx * 0.2
            pye = 8.0 + idx * 0.3
            rif = 380000.0 + idx * 5000.0
            plex = 5000000.0 + idx * 20000.0
            conn.execute(
                "INSERT OR REPLACE INTO price_history VALUES (34, 10000002, ?, ?, ?, ?, 100000, 10, ?, '')",
                (d, tri, tri + 0.5, tri - 0.5, d),
            )
            conn.execute(
                "INSERT OR REPLACE INTO price_history VALUES (35, 10000002, ?, ?, ?, ?, 50000, 8, ?, '')",
                (d, pye, pye + 0.5, pye - 0.5, d),
            )
            conn.execute(
                "INSERT OR REPLACE INTO price_history VALUES (587, 10000002, ?, ?, ?, ?, 100, 5, ?, '')",
                (d, rif, rif + 10000.0, rif - 10000.0, d),
            )
            conn.execute(
                "INSERT OR REPLACE INTO price_history VALUES (44992, 10000002, ?, ?, ?, ?, 5000, 20, ?, '')",
                (d, plex, plex + 50000.0, plex - 50000.0, d),
            )
        conn.execute(
            "INSERT OR REPLACE INTO market_prices VALUES (44992, 10000002, 5050000, 5100000, 5080000, 10000, 10000, '2026-12-24 04:50:00')"
        )


def test_watchlist_alerts_detail_notes_and_events(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    db = isolated_web_env["db"]
    bus_events = isolated_web_env["bus_events"]
    _seed_history(db)

    # 新增关注（带买卖触发阈值，使卖价 400000 <= 500000 触发卖出/买入提醒）
    add = client.post(
        "/api/pulse/watchlist",
        json={
            "type_id": 587,
            "region_id": 10000002,
            "price_threshold_buy": 450000.0,
            "price_threshold_sell": 390000.0,
            "note": "测试裂谷关注",
        },
    )
    assert add.status_code == 200, add.text
    wid = int(add.json()["id"])
    assert any(name == "watchlist_changed" for name, _ in bus_events)

    # 列表包含 5 枢纽 hubs、added_price、距触发距离与 icon_url
    wl = client.get("/api/pulse/watchlist?region=Jita")
    assert wl.status_code == 200, wl.text
    wdata = wl.json()
    assert len(wdata["hubs"]) >= 5
    row = next(r for r in wdata["items"] if r["id"] == wid)
    assert row["icon_url"] == "/api/icons/587.png"
    assert "added_price" in row
    assert "buy_dist_pct" in row and "sell_dist_pct" in row
    assert row["note"] == "测试裂谷关注"

    # 告警轮询
    alerts = client.get("/api/pulse/watchlist/alerts?cooldown_minutes=0")
    assert alerts.status_code == 200, alerts.text
    adata = alerts.json()
    assert "alerts" in adata and "summary" in adata

    # 详情含 5 周期对比 + 2 级 BOM
    det = client.get(f"/api/pulse/watchlist/{wid}/detail?days=90&include_materials=true")
    assert det.status_code == 200, det.text
    ddata = det.json()
    periods = {c["period"] for c in ddata["comparisons"]}
    for p in ("1d", "7d", "14d", "30d", "90d"):
        assert p in periods
    assert "bom_rows" in ddata and "bom_series" in ddata

    # 更新笔记 & 主键删除
    upd = client.patch(f"/api/pulse/watchlist/{wid}", json={"note": "已更新笔记"})
    assert upd.status_code == 200, upd.text
    wl2 = client.get("/api/pulse/watchlist").json()["items"]
    assert next(r for r in wl2 if r["id"] == wid)["note"] == "已更新笔记"

    rm = client.delete(f"/api/pulse/watchlist/{wid}")
    assert rm.status_code == 200, rm.text


def test_pulse_overview_movers_kline_detail_macro_and_mer(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    _seed_history(isolated_web_env["db"])

    ov = client.get("/api/pulse/overview?region_id=10000002&days=90")
    assert ov.status_code == 200, ov.text
    odata = ov.json()
    assert "index_cards" in odata and "chains" in odata and "catalog" in odata

    mv = client.get("/api/pulse/movers?region_id=10000002")
    assert mv.status_code == 200, mv.text
    mdata = mv.json()
    assert "signals" in mdata and "plan_cost_impacts" in mdata

    kl = client.get("/api/pulse/item/587/kline?days=90&region_id=10000002")
    assert kl.status_code == 200, kl.text

    det = client.get("/api/pulse/item/587/detail?region_id=10000002&days=90")
    assert det.status_code == 200, det.text
    ddata = det.json()
    assert "advice" in ddata and "transmission_chain" in ddata
    assert "*" not in str(ddata.get("multibuy_text") or ""), "Multibuy 严禁带尾部星号 *"

    mac = client.get("/api/pulse/macro?region_id=10000002&include_components=true")
    assert mac.status_code == 200, mac.text
    assert "sectors" in mac.json()

    mer = client.get("/api/pulse/mer?region_id=10000002&days=90&key=cpi&show_ma7=true")
    assert mer.status_code == 200, mer.text
    mer_data = mer.json()
    assert "cards" in mer_data and "breadth" in mer_data and "hubs" in mer_data


def test_pulse_plex_holdings_lp_and_ai_brief(isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    client = isolated_web_env["client"]
    tmp_path: Path = isolated_web_env["tmp_path"]
    _seed_history(isolated_web_env["db"])

    # 隔离持仓成本文件路径，绝不碰用户真实的 data/sp_holdings_cost.json
    iso_holdings = tmp_path / "sp_holdings_cost.json"
    monkeypatch.setattr(pulse_route, "_sp_holdings_path", lambda: iso_holdings)

    plex = client.get("/api/pulse/plex?region_id=10000002&use_accounting_tax=true")
    assert plex.status_code == 200, plex.text
    pdata = plex.json()
    assert pdata["use_accounting_tax"] is True
    assert "percentiles" in pdata and "account_curves" in pdata and "sp_cost_table" in pdata

    save = client.post(
        "/api/pulse/plex/holdings",
        json={"plexQty": 500, "plexCost": 4900000, "extQty": 2, "extCost": 500000000, "injQty": 0, "injCost": 0},
    )
    assert save.status_code == 200, save.text
    assert iso_holdings.exists()

    # LP 商店 12 列契约与降级兼容性（无 lp_store 表也不抛 500）
    lp = client.get("/api/pulse/lp?region_id=10000002")
    assert lp.status_code == 200, lp.text
    assert "items" in lp.json() and "synced" in lp.json()

    # AI 投资简报 0-token alerts / preview / profile / history / generate 优雅降级
    al = client.get("/api/pulse/ai-brief/alerts?region_id=10000002")
    assert al.status_code == 200, al.text
    assert "triggers" in al.json()

    for scope in ("market", "watchlist", "inventory"):
        pv = client.get(f"/api/pulse/ai-brief/preview?scope={scope}&region_id=10000002")
        assert pv.status_code == 200, pv.text

    pf_get = client.get("/api/pulse/ai-brief/profile")
    assert pf_get.status_code == 200, pf_get.text
    pf_patch = client.patch(
        "/api/pulse/ai-brief/profile",
        json={"capital": "50亿 ISK", "focus": "T2制造", "risk": "稳健"},
    )
    assert pf_patch.status_code == 200, pf_patch.text

    hist = client.get("/api/pulse/ai-brief/history?limit=10")
    assert hist.status_code == 200, hist.text
    assert "stats" in hist.json()

    gen = client.post("/api/pulse/ai-brief/generate", json={"scope": "market"})
    assert gen.status_code == 200, gen.text
    assert "cards" in gen.json()
