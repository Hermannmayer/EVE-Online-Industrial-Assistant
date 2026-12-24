"""阶段 1 止血与地基回归测试（Web/FastAPI 专属，零 PySide6 依赖）。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from api import scheduler
from services import ai_providers, data_sync_service, user_settings

pytestmark = pytest.mark.web_api


def test_icon_route_serves_png_and_404(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    ok_resp = client.get("/api/icons/34.png")
    assert ok_resp.status_code == 200
    assert ok_resp.headers["content-type"].startswith("image/png")
    assert ok_resp.content.startswith(b"\x89PNG")

    miss_resp = client.get("/api/icons/99999999.png")
    assert miss_resp.status_code == 404


def test_price_freshness_parses_utc_timestamps(isolated_web_env: dict[str, Any]) -> None:
    db = isolated_web_env["db"]
    # 5 分钟前 UTC
    ts_5m = (datetime.now(UTC) - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
    with db.write_transaction("mkt") as conn:
        conn.execute("UPDATE market_prices SET fetch_time = ?", (ts_5m,))
    info = scheduler.get_price_freshness()
    assert info["minutes_ago"] is not None
    assert 4 <= info["minutes_ago"] <= 7
    assert info["color"] == "green"

    # 45 分钟前 UTC
    ts_45m = (datetime.now(UTC) - timedelta(minutes=45)).strftime("%Y-%m-%d %H:%M:%S")
    with db.write_transaction("mkt") as conn:
        conn.execute("UPDATE market_prices SET fetch_time = ?", (ts_45m,))
    stale = scheduler.get_price_freshness()
    assert stale["minutes_ago"] is not None
    assert 44 <= stale["minutes_ago"] <= 47
    assert stale["color"] == "red"

    # 无数据
    with db.write_transaction("mkt") as conn:
        conn.execute("DELETE FROM market_prices")
    empty = scheduler.get_price_freshness()
    assert empty["level"] == "none"
    assert empty["color"] == "gray"
    assert "暂无数据" in empty["label"]


def test_data_sync_smart_passes_none_domains_and_compat_fields(
    isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = isolated_web_env["client"]
    captured: list[tuple[Any, bool]] = []

    def _fake_run_data_sync(domains: Any = None, *, force: bool = False, **_kwargs: Any) -> dict[str, Any]:
        captured.append((domains, force))
        return {"ok": True, "executed": ["prices"]}

    monkeypatch.setattr(data_sync_service, "run_data_sync", _fake_run_data_sync)
    resp = client.post("/api/system/data-sync/smart?force=false")
    assert resp.status_code == 200
    assert captured, "data-sync/smart 未调用 run_data_sync"
    assert captured[0][0] is None

    status_resp = client.get("/api/system/data-sync/status")
    assert status_resp.status_code == 200
    payload = status_resp.json()
    items = payload if isinstance(payload, list) else payload.get("items") or payload.get("domains") or []
    assert isinstance(items, list)
    for row in items:
        assert "ageText" in row
        assert "last_updated" in row


def test_backups_structured_list_and_sanitized_export(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    db = isolated_web_env["db"]
    tmp_path: Path = isolated_web_env["tmp_path"]

    # 写入敏感 ESI 令牌（模拟真实 user.db）
    with db.write_transaction("user") as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO esi_tokens (character_id, character_name, refresh_token, access_token, access_expires_at)
            VALUES (123456, 'SecretPilot', 'SUPER_SECRET_TOKEN', 'ACCESS_SECRET', '2026-12-25T00:00:00Z')
            """
        )

    create_resp = client.post("/api/system/backups/create")
    assert create_resp.status_code == 200

    list_resp = client.get("/api/system/backups")
    assert list_resp.status_code == 200
    items = list_resp.json()["items"]
    assert len(items) >= 1
    first = items[0]
    assert isinstance(first, dict)
    assert first.get("filename")
    assert first.get("path")

    exp_resp = client.get("/api/system/backups/export")
    assert exp_resp.status_code == 200
    exported_path = tmp_path / "exported_user.db"
    exported_path.write_bytes(exp_resp.content)
    conn = sqlite3.connect(str(exported_path))
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "esi_tokens" in tables:
            count = conn.execute("SELECT COUNT(*) FROM esi_tokens").fetchone()[0]
            assert count == 0, "导出库不应包含 esi_tokens 明文凭证"
    finally:
        conn.close()


def test_hangars_facility_tax_and_default_deposit_key(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    create_resp = client.post(
        "/api/system/hangars",
        json={"name": "主制造库", "system_id": 30000142, "facility_tax": 1.25},
    )
    assert create_resp.status_code == 200
    hid = create_resp.json()["id"]

    put_resp = client.put("/api/system/hangars/defaults", json={"output": hid, "mat": hid})
    assert put_resp.status_code == 200
    settings = user_settings.load_settings()
    assert settings.get("default_deposit_hangar_id") == hid
    assert settings.get("default_mat_hangar_id") == hid

    list_resp = client.get("/api/system/hangars")
    assert list_resp.status_code == 200
    assert list_resp.json()["defaults"]["output"] == hid
    created = next(h for h in list_resp.json()["hangars"] if h["id"] == hid)
    assert created.get("facility_tax") == pytest.approx(1.25)


def test_ai_config_exposes_providers_and_persists_fast_model_protocol(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    get_resp = client.get("/api/ai/config")
    assert get_resp.status_code == 200
    cfg = get_resp.json()
    presets = cfg.get("presets") or cfg.get("providers") or []
    assert len(presets) == len(ai_providers.AI_PROVIDERS)
    assert len(presets) > 0

    patch_resp = client.patch(
        "/api/ai/config",
        json={"fast_model": "gpt-4o-mini", "protocol": "openai"},
    )
    assert patch_resp.status_code == 200
    after = client.get("/api/ai/config").json()
    assert after.get("fast_model") == "gpt-4o-mini"
    assert after.get("protocol") == "openai"


def test_industry_plan_crud_events_and_summary_nonzero(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    bus_events: list[tuple[str, dict[str, Any]]] = isolated_web_env["bus_events"]
    db = isolated_web_env["db"]

    # 先注册角色 PilotA（保证 char_usage 能匹配真实角色配置）
    char_resp = client.put(
        "/api/system/characters",
        json={"data": {"current": "PilotA", "characters": {"PilotA": {"skills": {"工业": 5}}}}},
    )
    assert char_resp.status_code == 200, char_resp.text

    # 创建机库并存入少量材料 + 蓝图
    hid = client.post("/api/system/hangars", json={"name": "工业仓", "system_id": 30000142}).json()["id"]
    with db.write_transaction("user") as conn:
        conn.execute(
            "INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (?, 34, 5000, 4.0)",
            (hid,),
        )
        conn.execute(
            """
            INSERT INTO user_blueprints (hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs)
            VALUES (?, 787, 1, 10, 20, 0)
            """,
            (hid,),
        )

    # 1. 新建制造计划（带非空 notes）不应再抛 update_fields 500
    create_resp = client.post(
        "/api/industry/plans",
        json={
            "product_type_id": 587,
            "activity": "manufacturing",
            "runs": 2,
            "parallels": 1,
            "me_level": 10,
            "te_level": 20,
            "char_name": "PilotA",
            "notes": "阶段1备注测试",
            "mat_hangar_id": hid,
            "deposit_hangar_id": hid,
        },
    )
    assert create_resp.status_code == 200, create_resp.text
    plan_id = create_resp.json()["id"]
    assert create_resp.json()["plan"]["notes"] == "阶段1备注测试"
    assert any(evt == "plans_changed" for evt, _ in bus_events)

    # 2. PATCH 编辑计划不应再抛 update_fields 500
    patch_resp = client.patch(
        f"/api/industry/plans/{plan_id}",
        json={"runs": 3, "notes": "已更新备注"},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert patch_resp.json()["plan"]["runs"] == 3
    assert patch_resp.json()["plan"]["notes"] == "已更新备注"

    # 3. 汇总接口应返回真实非零值
    mat_resp = client.get("/api/industry/summary/materials")
    assert mat_resp.status_code == 200
    mat_items = mat_resp.json()["items"]
    assert any(item["needed"] > 0 and item["unit_price"] > 0 for item in mat_items)

    bp_resp = client.get("/api/industry/summary/blueprints")
    assert bp_resp.status_code == 200
    bp_items = bp_resp.json()["items"]
    assert len(bp_items) >= 1
    assert bp_items[0].get("needed_runs", 0) > 0 or bp_items[0].get("runs", 0) > 0

    out_resp = client.get("/api/industry/summary/outputs")
    assert out_resp.status_code == 200
    assert len(out_resp.json()["items"]) >= 1

    usage_resp = client.get("/api/industry/summary/char_usage")
    assert usage_resp.status_code == 200
    usage_data = usage_resp.json()
    usage_rows = usage_data.get("rows") or []
    assert isinstance(usage_rows, list) and len(usage_rows) >= 1
    assert isinstance(usage_rows[0]["lines"], list)
    assert any(int(ln.get("active", 0)) > 0 for row in usage_rows for ln in row["lines"])

    # 4. 新建非制造活动（copying）应真实写入 copying 而非 manufacturing
    copy_resp = client.post(
        "/api/industry/plans",
        json={
            "product_type_id": 787,
            "blueprint_type_id": 787,
            "activity": "copying",
            "runs": 5,
            "parallels": 1,
            "char_name": "PilotA",
            "mat_hangar_id": hid,
            "deposit_hangar_id": hid,
        },
    )
    assert copy_resp.status_code == 200, copy_resp.text
    assert copy_resp.json()["plan"].get("activity") == "copying"


def test_trade_cart_five_tuple_and_event(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    sse_events: list[tuple[str, dict[str, Any]]] = isolated_web_env["sse_events"]

    r1 = client.post(
        "/api/commerce/trade/cart/items",
        json={
            "type_id": 587,
            "name": "裂谷级",
            "from_hub": "Jita",
            "to_hub": "Amarr",
            "from_mode": "sell",
            "to_mode": "buy",
            "price_a": 400000,
            "price_b": 450000,
            "volume": 27500,
            "qty": 2,
        },
    )
    assert r1.status_code == 200, r1.text

    r2 = client.post(
        "/api/commerce/trade/cart/items",
        json={
            "type_id": 587,
            "name": "裂谷级",
            "from_hub": "Jita",
            "to_hub": "Amarr",
            "from_mode": "buy",
            "to_mode": "sell",
            "price_a": 350000,
            "price_b": 460000,
            "volume": 27500,
            "qty": 3,
        },
    )
    assert r2.status_code == 200, r2.text

    cart = client.get("/api/commerce/trade/cart").json()
    groups = cart.get("groups") or []
    items = [r for g in groups for r in (g.get("rows") or [])]
    if not items:
        items = cart.get("items") or []
    assert len(items) == 2
    by_mode = {(it["from_mode"], it["to_mode"]): it["qty"] for it in items}
    assert by_mode[("sell", "buy")] == 2
    assert by_mode[("buy", "sell")] == 3
    assert any(evt == "trade_cart_changed" for evt, _ in sse_events)


def test_watchlist_region_pricing_added_price_and_id_ops(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    bus_events: list[tuple[str, dict[str, Any]]] = isolated_web_env["bus_events"]

    add_jita = client.post(
        "/api/pulse/watchlist",
        json={"type_id": 587, "region_id": 10000002, "note": "Jita监控"},
    )
    assert add_jita.status_code == 200, add_jita.text
    add_amarr = client.post(
        "/api/pulse/watchlist",
        json={"type_id": 587, "region_id": 10000043, "note": "Amarr监控"},
    )
    assert add_amarr.status_code == 200, add_amarr.text
    assert any(evt == "watchlist_changed" for evt, _ in bus_events)

    rows = client.get("/api/pulse/watchlist").json()
    items = rows if isinstance(rows, list) else rows.get("items") or []
    assert len(items) == 2
    jita_row = next(r for r in items if int(r["region_id"]) == 10000002)
    amarr_row = next(r for r in items if int(r["region_id"]) == 10000043)

    # 价格必须按各自 region_id 查询，不都被 Jita 覆盖
    assert jita_row["last_sell_price"] == pytest.approx(400000)
    assert amarr_row["last_sell_price"] == pytest.approx(450000)
    # POST 时应写入 added_price
    assert jita_row.get("added_price") is not None

    # 按主键 id 删除只删除一条，不误伤另一星域同物品
    del_resp = client.delete(f"/api/pulse/watchlist/{jita_row['id']}")
    assert del_resp.status_code == 200
    remaining = client.get("/api/pulse/watchlist").json()
    rem_items = remaining if isinstance(remaining, list) else remaining.get("items") or []
    assert len(rem_items) == 1
    assert rem_items[0]["id"] == amarr_row["id"]
