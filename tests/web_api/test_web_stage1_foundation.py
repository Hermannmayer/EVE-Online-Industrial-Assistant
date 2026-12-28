"""阶段 1 止血与地基回归测试（Web/FastAPI 专属，不依赖桌面 UI 框架）。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from api import scheduler
from services.ai import ai_providers
from services.esi import data_sync_service
from services.infra import user_settings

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
        assert len(tables) > 0, "导出库不应为空库"
        assert "hangars" in tables or "production_plans" in tables, f"导出库缺少核心业务表: {sorted(tables)}"
        assert b"SUPER_SECRET_TOKEN" not in exp_resp.content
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


def test_spa_index_injects_light_theme_first_frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from api import app as app_mod

    index_file = tmp_path / "index.html"
    index_file.write_text(
        '<!doctype html><html lang="zh-CN" data-theme="rhine-lab-dark" data-accent="orange">'
        "<head></head><body></body></html>",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        app_mod,
        "load_settings",
        lambda: {"theme": "rhine-lab-light", "rhine": {"accent": "blue"}},
    )
    test_app = app_mod.create_app(web_dist=tmp_path)
    client = TestClient(test_app)
    resp = client.get("/window/launcher")
    assert resp.status_code == 200
    assert 'data-theme="rhine-lab-light"' in resp.text
    assert 'data-accent="blue"' in resp.text
    assert "#f3f0e8" in resp.text
    assert resp.headers.get("cache-control") == "no-store"


def test_add_blueprints_to_plan_respects_quantity_and_stacked_total_runs(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    db = isolated_web_env["db"]

    hid = client.post("/api/system/hangars", json={"name": "蓝图测试仓", "system_id": 30000142}).json()["id"]
    with db.write_transaction("user") as conn:
        cur1 = conn.execute(
            "INSERT INTO user_blueprints (hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity) "
            "VALUES (?, 787, 0, 0, 6, 19, 6)",
            (hid,),
        )
        cur2 = conn.execute(
            "INSERT INTO user_blueprints (hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity) "
            "VALUES (?, 787, 0, 0, 6, 190, 10)",
            (hid,),
        )
        bp_ids = [cur1.lastrowid, cur2.lastrowid]

    resp = client.post("/api/inventory/blueprints/add-to-plan", json={"blueprint_ids": bp_ids})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["groups"] == 1
    assert len(data["plan_ids"]) == 1

    with db.connect("user") as conn:
        row = conn.execute(
            "SELECT runs, parallels FROM production_plans WHERE id = ?",
            (data["plan_ids"][0],),
        ).fetchone()
    assert row is not None
    assert int(row[0]) == 19
    assert int(row[1]) == 16


def test_cost_breakdown_uses_price_settings_and_returns_raw_penetration(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    user_settings.save_settings(
        {"price_settings": {"mat_hub": "Jita", "prod_hub": "Jita", "mat_price_type": "buy", "prod_price_type": "sell"}}
    )
    create_resp = client.post(
        "/api/industry/plans",
        json={
            "product_type_id": 587,
            "activity": "manufacturing",
            "runs": 2,
            "parallels": 1,
            "me_level": 10,
            "te_level": 20,
        },
    )
    assert create_resp.status_code == 200, create_resp.text
    plan_id = create_resp.json()["id"]

    resp = client.get(f"/api/industry/plans/{plan_id}/cost-breakdown")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["price_context"]["price_type_mat"] == "buy"
    assert "job_cost" in data
    assert "market_fee" in data
    assert "total_cost" in data
    rp = data.get("raw_penetration")
    assert rp is not None
    assert isinstance(rp.get("materials"), list) and len(rp["materials"]) > 0
    assert "profit_buy" in rp


def test_tiered_pricing_override_decision_tree_and_procurement_split(isolated_web_env: dict[str, Any]) -> None:
    from services.market import tiered_pricing

    client = isolated_web_env["client"]
    assert tiered_pricing.classify_default_order_type(4, 18) == ("buy", "大宗原料")
    assert tiered_pricing.classify_default_order_type(43, 1040) == ("buy", "大宗原料")
    assert tiered_pricing.classify_default_order_type(17, 334) == ("sell", "非标/组件")

    ov_set = client.patch("/api/industry/pricing/override", json={"type_id": 34, "order_type": "sell"})
    assert ov_set.status_code == 200, ov_set.text
    assert ov_set.json()["overrides"].get("34") == "sell"
    ov_clr = client.patch("/api/industry/pricing/override", json={"type_id": 34, "order_type": "auto"})
    assert ov_clr.status_code == 200, ov_clr.text
    assert "34" not in ov_clr.json()["overrides"]

    ps_resp = client.patch("/api/industry/price-settings", json={"mat_price_type": "tiered", "recalculate": False})
    assert ps_resp.status_code == 200, ps_resp.text
    assert ps_resp.json()["mat_price_type"] == "tiered"

    proc_resp = client.get("/api/industry/procurement?hub=Jita&price_type=tiered")
    assert proc_resp.status_code == 200, proc_resp.text
    proc = proc_resp.json()
    for key in (
        "buy_order_items",
        "sell_order_items",
        "missing_blueprints",
        "buy_clipboard_text",
        "sell_clipboard_text",
    ):
        assert key in proc

    create_resp = client.post(
        "/api/industry/plans",
        json={
            "product_type_id": 587,
            "activity": "manufacturing",
            "runs": 1,
            "parallels": 1,
            "me_level": 10,
            "te_level": 20,
        },
    )
    assert create_resp.status_code == 200, create_resp.text
    plan_id = create_resp.json()["id"]

    dt_resp = client.get(f"/api/industry/plans/{plan_id}/decision-tree?price_mode=tiered")
    assert dt_resp.status_code == 200, dt_resp.text
    dt = dt_resp.json()
    assert dt["price_mode"] == "tiered"
    assert set(dt["scenarios"].keys()) == {"all_outsource", "current_plan", "optimal_plan"}
    assert "tree" in dt and "leaf_materials" in dt
    assert "shared_make_ids" in dt

    db = isolated_web_env["db"]
    with db.write_transaction("user") as conn:
        child_tid = int(dt["tree"]["children"][0]["type_id"]) if dt["tree"]["children"] else 34
        conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, group_number, sub_level, status, runs, parallels, source_mother_ids) "
            "VALUES (?, '共享测试组件', -1, 1, 'pending', 1, 1, ?)",
            (child_tid, f"{plan_id},999999"),
        )
    dt_shared = client.get(f"/api/industry/plans/{plan_id}/decision-tree?price_mode=tiered").json()
    shared_nodes = [c for c in dt_shared["tree"]["children"] if c.get("is_shared")]
    assert len(shared_nodes) >= 1, f"应识别出共享组件节点，实际 children={dt_shared['tree']['children']}"
    assert shared_nodes[0]["child_plan_id"] is not None
    assert shared_nodes[0]["shared_mother_count"] == 2
    assert isinstance(shared_nodes[0]["makeable"], bool)
    assert shared_nodes[0]["current_mode"] in ("make", "buy")

    cb_resp = client.get(f"/api/industry/plans/{plan_id}/cost-breakdown?price_type_mat=tiered")
    assert cb_resp.status_code == 200, cb_resp.text
    assert cb_resp.json()["price_context"]["price_type_mat"] == "tiered"

    bp_resp = client.get("/api/inventory/blueprints")
    assert bp_resp.status_code == 200, bp_resp.text

    mfg_resp = client.post(
        "/api/query/manufacturable",
        json={"limit": 10, "score_params": {"hub": "Jita", "price_type_mat": "tiered", "price_type_prod": "sell"}},
    )
    assert mfg_resp.status_code == 200, mfg_resp.text

    pct_resp = client.patch("/api/industry/pricing/min-save-pct", json={"min_save_pct": 10})
    assert pct_resp.status_code == 200, pct_resp.text
    assert pct_resp.json()["min_save_pct"] == pytest.approx(10.0)
    dt_pct = client.get(f"/api/industry/plans/{plan_id}/decision-tree?price_mode=tiered&min_save_pct=12")
    assert dt_pct.status_code == 200, dt_pct.text
    assert dt_pct.json()["min_save_pct"] == pytest.approx(12.0)

    with db.write_transaction("user") as conn:
        conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, group_number, sub_level, status, runs, parallels, source_mother_ids) "
            "VALUES (34, '正数共享组件测试', 99, 1, 'pending', 1, 1, ?)",
            (f"{plan_id},888888",),
        )
    list_resp = client.get("/api/industry/plans")
    assert list_resp.status_code == 200, list_resp.text
    listed_items = list_resp.json().get("items") or []
    shared_row = next((x for x in listed_items if x.get("product_name") == "正数共享组件测试"), None)
    assert shared_row is not None
    assert shared_row["group_id"] == -1
    assert shared_row["is_shared"] is True

    # 校验 market_margin 为 0 但 margin 非 0 时自动回落
    with db.write_transaction("user") as conn:
        conn.execute(
            "UPDATE production_plans SET margin = 23.4, market_margin = 0.0 WHERE id = ?",
            (plan_id,),
        )
    listed2 = client.get("/api/industry/plans").json().get("items") or []
    target_row = next((x for x in listed2 if x.get("id") == plan_id), None)
    assert target_row is not None
    assert target_row["market_margin"] == pytest.approx(23.4)

    # 卖单主导判定（规则 A 日内主导度 >= 78% / 规则 B 7日均价贴近卖单 / 双向活跃不误判）
    dom_a, reason_a = tiered_pricing.evaluate_sell_dominant(3114, 3297, avg_price=3280, sell_dominance=0.81)
    assert dom_a is True and "81%" in reason_a
    dom_b, reason_b = tiered_pricing.evaluate_sell_dominant(372.4, 697.9, avg_price=805.3, sell_dominance=0.69)
    assert dom_b is True and "均价" in reason_b
    dom_c, _ = tiered_pricing.evaluate_sell_dominant(16970, 17800, avg_price=17400, sell_dominance=0.56)
    assert dom_c is False

    # 手调标记与全表一键最优跳过验证
    apply_man = client.post(
        f"/api/industry/plans/{plan_id}/decision-apply",
        json={"make_type_ids": [], "is_manual": True},
    )
    assert apply_man.status_code == 200, apply_man.text
    assert apply_man.json()["is_manual_decision"] is True
    dt_man = client.get(f"/api/industry/plans/{plan_id}/decision-tree?price_mode=tiered").json()
    assert dt_man["is_manual_decision"] is True

    opt_all = client.post("/api/industry/plans/apply-optimal-all")
    assert opt_all.status_code == 200, opt_all.text
    assert opt_all.json()["skipped_manual"] >= 1

    bind_all = client.post("/api/industry/plans/auto-bind-all")
    assert bind_all.status_code == 200, bind_all.text
    assert bind_all.json()["ok"] is True


def test_blueprint_audit_schedule_lines_reclaim_and_makespan(isolated_web_env: dict[str, Any]) -> None:
    """回归：蓝图齐套检查、目标工期配置、内联排线守恒、pending 抢占改绑与 Makespan 最优并行。"""
    client = isolated_web_env["client"]
    db = isolated_web_env["db"]

    tch = client.patch("/api/industry/pricing/target-child-hours", json={"target_child_hours": 72})
    assert tch.status_code == 200, tch.text
    assert tch.json()["target_child_hours"] == pytest.approx(72.0)
    ps = client.get("/api/industry/price-settings")
    assert ps.status_code == 200
    assert ps.json()["target_child_hours"] == pytest.approx(72.0)

    hid = client.post("/api/system/hangars", json={"name": "排线测试仓", "system_id": 30000142}).json()["id"]
    with db.write_transaction("user") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(production_plans)").fetchall()}
        extra_col = ", calculated_time" if "calculated_time" in cols else ""
        extra_val = ", ?" if "calculated_time" in cols else ""
        p_long = conn.execute(
            f"INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity{extra_col}) "
            f"VALUES (990001, '长周期瓶颈组件', 10, 1, 'pending', 0, 91, 'manufacturing'{extra_val})",
            ((864000,) if extra_col else ()),
        ).lastrowid
        p_short = conn.execute(
            f"INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity{extra_col}) "
            f"VALUES (990002, '短周期普通组件', 50, 1, 'pending', 0, 92, 'manufacturing'{extra_val})",
            ((3600,) if extra_col else ()),
        ).lastrowid
        bp_id = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (990003, 0, 2, 4, 20, 1, ?)",
            (hid,),
        ).lastrowid
        conn.execute(
            "INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?, ?, 10)",
            (p_long, bp_id),
        )

    audit = client.get("/api/industry/plans/blueprint-audit")
    assert audit.status_code == 200, audit.text
    audit_body = audit.json()
    assert audit_body["total_plans"] >= 2
    assert "short_count" in audit_body and "items" in audit_body

    sched = client.post(
        f"/api/industry/plans/{p_long}/schedule-lines",
        json={"mode": "manual", "parallels": 4, "auto_bind": False},
    )
    assert sched.status_code == 200, sched.text
    s_body = sched.json()
    assert s_body["parallels"] == 4
    assert s_body["parallels"] * s_body["runs"] >= 10

    reclaim = client.put(
        f"/api/industry/plans/{p_short}/blueprints",
        json={"blueprint_ids": [bp_id], "force_reclaim": True},
    )
    assert reclaim.status_code == 200, reclaim.text
    assert bp_id in reclaim.json()["bound_ids"]
    assert p_long in reclaim.json()["reclaimed_from"]

    mp = client.post(
        "/api/industry/plans/mass-parallel/preview",
        json={"plan_ids": [p_long, p_short], "scope": "mothers", "mode": "lines", "param": 8},
    )
    assert mp.status_code == 200, mp.text
    mp_body = mp.json()
    rows = {r["plan_id"]: r for r in mp_body["rows"]}
    assert rows[p_long]["parallels"] > rows[p_short]["parallels"]
    assert mp_body["after_max_sec"] < mp_body["before_max_sec"]


def test_bp_flow_planner_heterogeneous_runs_max_limit_and_slots(isolated_web_env: dict[str, Any]) -> None:
    """回归：方案 A 异构 runs_used、max_production_limit 硬约束、极小残图过滤、首页透出与槽位汇总。"""
    from services.industry import bp_flow_planner

    client = isolated_web_env["client"]
    db = isolated_web_env["db"]

    st_resp = client.patch(
        "/api/industry/pricing/bp-strategy",
        json={"bp_reuse_strategy": "slot_saver", "ignore_tiny_scraps": True},
    )
    assert st_resp.status_code == 200, st_resp.text
    assert st_resp.json()["bp_reuse_strategy"] == "slot_saver"

    hid = client.post("/api/system/hangars", json={"name": "流程池仓", "system_id": 30000142}).json()["id"]
    with db.write_transaction("ref") as rconn:
        rcols = {str(r[1]) for r in rconn.execute("PRAGMA table_info(item)").fetchall()}
        if "type_id" in rcols and "zh_group_name" in rcols:
            name_col = "zh_name" if "zh_name" in rcols else None
            if name_col:
                rconn.execute(
                    f"INSERT OR REPLACE INTO item (type_id, {name_col}, zh_group_name, en_group_name) "
                    "VALUES (980101, '受限T1蓝图', '蓝图', 'Blueprint')"
                )
                rconn.execute(
                    f"INSERT OR REPLACE INTO item (type_id, {name_col}, zh_group_name, en_group_name) "
                    "VALUES (980102, '残图测试蓝图', '蓝图', 'Blueprint')"
                )
            else:
                rconn.execute(
                    "INSERT OR REPLACE INTO item (type_id, zh_group_name, en_group_name) "
                    "VALUES (980101, '蓝图', 'Blueprint')"
                )
                rconn.execute(
                    "INSERT OR REPLACE INTO item (type_id, zh_group_name, en_group_name) "
                    "VALUES (980102, '蓝图', 'Blueprint')"
                )
    with db.write_transaction("bp") as bconn:
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_products (blueprint_type_id, activity, product_type_id, quantity) "
            "VALUES (980101, 'manufacturing', 980201, 1)"
        )
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_activities (blueprint_type_id, activity, time, max_production_limit) "
            "VALUES (980101, 'manufacturing', 60, 20)"
        )
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_products (blueprint_type_id, activity, product_type_id, quantity) "
            "VALUES (980102, 'manufacturing', 980202, 1)"
        )
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_activities (blueprint_type_id, activity, time, max_production_limit) "
            "VALUES (980102, 'manufacturing', 60, 5000)"
        )

    with db.write_transaction("user") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(production_plans)").fetchall()}
        extra_c = ", source_mother_ids" if "source_mother_ids" in cols else ""
        extra_v = ", ?" if "source_mother_ids" in cols else ""
        m_id = conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity) "
            "VALUES (980300, '测试母项', 1, 1, 'pending', 0, 77, 'manufacturing')"
        ).lastrowid
        c_id = conn.execute(
            f"INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity{extra_c}) "
            f"VALUES (980201, '受限T1子项', 50, 1, 'pending', 1, 77, 'manufacturing'{extra_v})",
            ((str(m_id),) if extra_c else ()),
        ).lastrowid
        c_big = conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity) "
            "VALUES (980202, '残图测试子项', 500, 1, 'pending', 0, 78, 'manufacturing')"
        ).lastrowid
        bp_a = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (980101, 0, 10, 20, 20, 1, ?)",
            (hid,),
        ).lastrowid
        bp_b = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (980101, 0, 10, 20, 18, 1, ?)",
            (hid,),
        ).lastrowid
        bp_c = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (980101, 0, 10, 20, 12, 1, ?)",
            (hid,),
        ).lastrowid
        bp_tiny = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (980102, 0, 10, 20, 2, 1, ?)",
            (hid,),
        ).lastrowid
        bp_large = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (980102, 0, 10, 20, 5000, 1, ?)",
            (hid,),
        ).lastrowid

    # 1. 首页折叠态透出子项缺图
    listed = client.get("/api/industry/plans").json().get("items") or []
    m_row = next((x for x in listed if x.get("id") == m_id), None)
    assert m_row is not None
    assert m_row["children_bp_short_count"] >= 1
    assert m_row["children_bp_missing_runs"] >= 50

    audit_m = client.get(f"/api/industry/plans/blueprint-audit?mother_plan_id={m_id}").json()
    assert audit_m["short_count"] >= 1

    # 2. 按库存图拆线：max_production_limit=20 且异构拼凑 20+18+12=50
    sched = client.post(
        f"/api/industry/plans/{c_id}/schedule-lines",
        json={"mode": "by_blueprints", "auto_bind": True},
    )
    assert sched.status_code == 200, sched.text
    assert sched.json()["max_production_limit"] == 20
    assert sched.json()["runs"] <= 20
    assert sched.json()["parallels"] == 3
    assert sched.json()["bound_runs"] == 50

    opts_resp = client.get(f"/api/industry/plans/{c_id}/blueprints").json()
    used_map = {o["id"]: o["runs_used"] for o in opts_resp["options"] if o["bound"]}
    assert used_map == {bp_a: 20, bp_b: 18, bp_c: 12}

    # 3. slot_saver 忽略 2 流程极小残图，优先单张 5000 流程大 BPC 省槽位
    plan_big = {"id": c_big, "product_type_id": 980202, "activity": "manufacturing"}
    alloc_saver = bp_flow_planner.plan_blueprint_flow_allocation(
        db,
        plan_big,
        total_runs=500,
        unit_sec=60.0,
        target_hours=0.0,
        strategy="slot_saver",
        ignore_tiny_scraps=True,
    )
    assert alloc_saver["skipped_tiny_count"] == 1
    assert alloc_saver["parallels"] == 1
    assert list(alloc_saver["runs_by_bp"].keys()) == [bp_large]

    alloc_clear = bp_flow_planner.plan_blueprint_flow_allocation(
        db,
        plan_big,
        total_runs=500,
        unit_sec=60.0,
        target_hours=0.0,
        strategy="clear_scraps",
        ignore_tiny_scraps=False,
    )
    assert bp_tiny in alloc_clear["runs_by_bp"]

    # 4. 角色槽位汇总与自动分人路由
    slots = client.get("/api/industry/plans/slot-summary")
    assert slots.status_code == 200, slots.text
    assert slots.json()["lines"]["manufacturing"]["total"] >= 1
    assign = client.post("/api/industry/plans/auto-assign-chars", json={"only_unassigned": True})
    assert assign.status_code == 200, assign.text
    assert assign.json()["ok"] is True

    # 5. BPO + BPC 混合并行池与 sync_parallels=True 勾选 K 张自动拆 K 线不截断
    with db.write_transaction("user") as conn:
        bp_bpo = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (980102, 1, 10, 20, -1, 1, ?)",
            (hid,),
        ).lastrowid
        mix_id = conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity) "
            "VALUES (980202, '混合并行测试', 12699, 1, 'pending', 0, 79, 'manufacturing')"
        ).lastrowid
    alloc_mix = bp_flow_planner.plan_blueprint_flow_allocation(
        db,
        {"id": mix_id, "product_type_id": 980202, "activity": "manufacturing"},
        total_runs=12699,
        unit_sec=60.0,
        target_hours=120.0,
        strategy="slot_saver",
        ignore_tiny_scraps=True,
    )
    assert alloc_mix["parallels"] >= 2
    assert bp_bpo in alloc_mix["runs_by_bp"]
    assert bp_large in alloc_mix["runs_by_bp"]
    assert alloc_mix["bound_runs"] == 12699

    sync_resp = client.put(
        f"/api/industry/plans/{mix_id}/blueprints",
        json={"blueprint_ids": [bp_bpo, bp_large], "sync_parallels": True},
    )
    assert sync_resp.status_code == 200, sync_resp.text
    assert sync_resp.json()["need"] == 2
    assert set(sync_resp.json()["bound_ids"]) == {bp_bpo, bp_large}


def test_blueprint_total_runs_shortfall_not_bypassed(isolated_web_env: dict[str, Any]) -> None:
    """回归：3线×5（需15流程）绑3张BPC（3+5+5=13流程）时，严禁因张数3/3而判定为蓝图就绪。"""
    client = isolated_web_env["client"]
    db = isolated_web_env["db"]

    hid = client.post("/api/system/hangars", json={"name": "流程缺口测试仓", "system_id": 30000142}).json()["id"]
    with db.write_transaction("bp") as bconn:
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_products (blueprint_type_id, activity, product_type_id, quantity) "
            "VALUES (981101, 'manufacturing', 981201, 1)"
        )
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_activities (blueprint_type_id, activity, time, max_production_limit) "
            "VALUES (981101, 'manufacturing', 60, 5)"
        )
    with db.write_transaction("user") as conn:
        pid = conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity) "
            "VALUES (981201, '缺流程子项测试', 5, 3, 'pending', 0, 88, 'manufacturing')"
        ).lastrowid
        bp1 = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (981101, 0, 5, 10, 3, 1, ?)",
            (hid,),
        ).lastrowid
        bp2 = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (981101, 0, 5, 10, 5, 1, ?)",
            (hid,),
        ).lastrowid
        bp3 = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (981101, 0, 5, 10, 5, 1, ?)",
            (hid,),
        ).lastrowid
        conn.execute(
            "INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?, ?, 3)",
            (pid, bp1),
        )
        conn.execute(
            "INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?, ?, 5)",
            (pid, bp2),
        )
        conn.execute(
            "INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?, ?, 5)",
            (pid, bp3),
        )

    listed = client.get("/api/industry/plans").json().get("items") or []
    row = next((x for x in listed if x.get("id") == pid), None)
    assert row is not None
    assert row["bp_missing_runs"] == 2
    assert row["bp_bound_runs"] == 13
    assert row["bp_total_runs_needed"] == 15

    bp_resp = client.get(f"/api/industry/plans/{pid}/blueprints")
    assert bp_resp.status_code == 200, bp_resp.text
    bp_body = bp_resp.json()
    assert bp_body["missing_runs"] == 2
    assert bp_body["bp_ready"] is False

    dt_resp = client.get(f"/api/industry/plans/{pid}/decision-tree?price_mode=tiered")
    assert dt_resp.status_code == 200, dt_resp.text
    dt_body = dt_resp.json()
    assert dt_body["root_bp_ready"] is False
    assert dt_body["root_missing_runs"] == 2

    audit_resp = client.get("/api/industry/plans/blueprint-audit")
    assert audit_resp.status_code == 200, audit_resp.text
    hit = next((x for x in audit_resp.json()["items"] if x["plan_id"] == pid), None)
    assert hit is not None
    assert hit["missing_runs"] == 2


def test_heterogeneous_blueprint_binding_does_not_inflate_total_runs(isolated_web_env: dict[str, Any]) -> None:
    """回归：异构 BPC 绑定（14,90,90,100）时总需求保持 200 不得膨胀为 4×86=344，且启动预检放行合法异构绑定。"""
    from services.industry import plan_bp_binding

    client = isolated_web_env["client"]
    db = isolated_web_env["db"]

    hid = client.post("/api/system/hangars", json={"name": "异构水位测试仓", "system_id": 30000142}).json()["id"]
    with db.write_transaction("ref") as rconn:
        rconn.execute(
            "INSERT OR REPLACE INTO item (type_id, en_name, zh_name, zh_group_name, en_group_name) "
            "VALUES (982101, 'Test BPC', '测试蓝图', '蓝图', 'Blueprint')"
        )
    with db.write_transaction("bp") as bconn:
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_products (blueprint_type_id, activity, product_type_id, quantity) "
            "VALUES (982101, 'manufacturing', 982201, 1)"
        )
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_activities (blueprint_type_id, activity, time, max_production_limit) "
            "VALUES (982101, 'manufacturing', 60, 100)"
        )
    with db.write_transaction("user") as conn:
        pid = conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity, calculated_time) "
            "VALUES (982201, '异构总流程守恒测试', 100, 2, 'pending', 0, 89, 'manufacturing', 6000)"
        ).lastrowid
        bp14 = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (982101, 0, 10, 20, 14, 1, ?)",
            (hid,),
        ).lastrowid
        bp90a = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (982101, 0, 10, 20, 90, 1, ?)",
            (hid,),
        ).lastrowid
        bp90b = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (982101, 0, 10, 20, 90, 1, ?)",
            (hid,),
        ).lastrowid
        bp100 = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (982101, 0, 10, 20, 100, 1, ?)",
            (hid,),
        ).lastrowid

    # 1. 先绑 2 张不足蓝图（14 + 90 = 104 < 200），张数未变不膨胀
    r1 = client.put(
        f"/api/industry/plans/{pid}/blueprints",
        json={"blueprint_ids": [bp14, bp90a], "sync_parallels": False},
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["plan"]["parallels"] == 2
    assert r1.json()["plan"]["runs"] == 100
    opts1 = client.get(f"/api/industry/plans/{pid}/blueprints").json()
    assert opts1["total_runs_needed"] == 200
    assert opts1["missing_runs"] == 96
    assert opts1["bp_ready"] is False

    # 2. 绑全部 4 张异构蓝图（sync_parallels=True），总需求守恒 4×50=200，水位均衡 14/62/62/62
    r2 = client.put(
        f"/api/industry/plans/{pid}/blueprints",
        json={"blueprint_ids": [bp14, bp90a, bp90b, bp100], "sync_parallels": True},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["plan"]["parallels"] == 4
    assert r2.json()["plan"]["runs"] == 50
    opts2 = client.get(f"/api/industry/plans/{pid}/blueprints").json()
    assert opts2["total_runs_needed"] == 200
    assert opts2["missing_runs"] == 0
    assert opts2["bp_ready"] is True
    used_map = {o["id"]: o["runs_used"] for o in opts2["options"] if o["bound"]}
    assert used_map == {bp14: 14, bp90a: 62, bp90b: 62, bp100: 62}
    assert plan_bp_binding.binding_shortfall(pid) is None


def test_heterogeneous_blueprint_plan_start_and_complete_end_to_end(isolated_web_env: dict[str, Any]) -> None:
    """回归：异构 BPC（3线×4 绑 2/3, 5/5, 5/5）必须能正常启动与完成，且按各自 runs_used 精确扣减。"""
    client = isolated_web_env["client"]
    db = isolated_web_env["db"]

    hid = client.post("/api/system/hangars", json={"name": "异构启停测试仓", "system_id": 30000142}).json()["id"]
    with db.write_transaction("ref") as rconn:
        rconn.execute(
            "INSERT OR REPLACE INTO item (type_id, en_name, zh_name, zh_group_name, en_group_name) "
            "VALUES (983101, 'Hetero Start BPC', '异构启停蓝图', '蓝图', 'Blueprint')"
        )
    with db.write_transaction("bp") as bconn:
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_products (blueprint_type_id, activity, product_type_id, quantity) "
            "VALUES (983101, 'manufacturing', 983201, 1)"
        )
        bconn.execute(
            "INSERT OR REPLACE INTO blueprint_activities (blueprint_type_id, activity, time, max_production_limit) "
            "VALUES (983101, 'manufacturing', 60, 5)"
        )
    with db.write_transaction("user") as conn:
        pid = conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity, mat_hangar_id, calculated_time) "
            "VALUES (983201, '旗舰级弯曲装甲增强器 I 回归', 4, 3, 'pending', 1, 90, 'manufacturing', ?, 240)",
            (hid,),
        ).lastrowid
        bp3 = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (983101, 0, 5, 10, 3, 1, ?)",
            (hid,),
        ).lastrowid
        bp5a = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (983101, 0, 5, 10, 5, 1, ?)",
            (hid,),
        ).lastrowid
        bp5b = conn.execute(
            "INSERT INTO user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, hangar_id) "
            "VALUES (983101, 0, 5, 10, 5, 1, ?)",
            (hid,),
        ).lastrowid
        conn.execute(
            "INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?, ?, 2)",
            (pid, bp3),
        )
        conn.execute(
            "INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?, ?, 5)",
            (pid, bp5a),
        )
        conn.execute(
            "INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id, runs_used) VALUES (?, ?, 5)",
            (pid, bp5b),
        )

    start_resp = client.post(
        f"/api/industry/plans/{pid}/status",
        json={"action": "start", "allow_short": True},
    )
    assert start_resp.status_code == 200, start_resp.text
    assert start_resp.json()["ok"] is True, start_resp.json()
    assert start_resp.json()["plan"]["status"] == "in_progress"

    done_resp = client.post(
        f"/api/industry/plans/{pid}/status",
        json={"action": "complete"},
    )
    assert done_resp.status_code == 200, done_resp.text
    assert done_resp.json()["ok"] is True, done_resp.json()
    assert done_resp.json()["plan"]["status"] == "completed"

    with db.connect("user") as conn:
        rows = dict(
            conn.execute(
                "SELECT id, runs FROM user_blueprints WHERE id IN (?, ?, ?)",
                (bp3, bp5a, bp5b),
            ).fetchall()
        )
    assert rows == {bp3: 1}


def test_sub_plan_blocked_by_pending_grandchild_in_launcher_and_start(isolated_web_env: dict[str, Any]) -> None:
    """回归：子项存在未完成孙项时，启动台必须拦截且 start_plan 返回 children_pending。"""
    client = isolated_web_env["client"]
    db = isolated_web_env["db"]

    hid = client.post("/api/system/hangars", json={"name": "孙项依赖测试仓", "system_id": 30000142}).json()["id"]
    with db.write_transaction("user") as conn:
        mother_id = conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, activity, mat_hangar_id) "
            "VALUES (984001, '母项测试', 1, 1, 'pending', 0, 91, 'manufacturing', ?)",
            (hid,),
        ).lastrowid
        child_id = conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, component_parent_type_id, source_mother_ids, activity, mat_hangar_id) "
            "VALUES (984002, '子项测试', 1, 1, 'pending', 1, 91, 984001, ?, 'manufacturing', ?)",
            (str(mother_id), hid),
        ).lastrowid
        conn.execute(
            "INSERT INTO production_plans (product_type_id, product_name, runs, parallels, status, sub_level, group_number, component_parent_type_id, source_mother_ids, activity, mat_hangar_id) "
            "VALUES (984003, '孙项测试', 1, 1, 'pending', 2, 91, 984002, ?, 'manufacturing', ?)",
            (str(mother_id), hid),
        )

    launcher_resp = client.get("/api/industry/launcher")
    assert launcher_resp.status_code == 200, launcher_resp.text
    child_row = next((x for x in launcher_resp.json().get("plans") or [] if x.get("id") == child_id), None)
    assert child_row is not None
    assert child_row["action_kind"] == "blocked"
    assert child_row["block_code"] == "waiting_children"

    start_resp = client.post(
        f"/api/industry/plans/{child_id}/status",
        json={"action": "start"},
    )
    assert start_resp.status_code == 200, start_resp.text
    assert start_resp.json()["ok"] is False
    assert start_resp.json()["code"] == "children_pending"
