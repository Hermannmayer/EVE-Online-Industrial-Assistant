"""阶段 4 回归测试：估价/查询/资产挂单/可制造/对比/跨区套利/购物车/合同全闭环（不依赖桌面 UI 框架）。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytestmark = pytest.mark.web_api


def _ensure_contract_tables(db: Any) -> None:
    with db.write_transaction("mkt") as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS public_contracts (
                contract_id INTEGER PRIMARY KEY,
                region_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                title TEXT,
                price REAL DEFAULT 0,
                buyout REAL DEFAULT 0,
                reward REAL DEFAULT 0,
                collateral REAL DEFAULT 0,
                volume REAL DEFAULT 0,
                days_to_complete INTEGER DEFAULT 0,
                issuer_id INTEGER,
                issuer_corporation_id INTEGER,
                date_issued TEXT,
                date_expired TEXT,
                start_location_id INTEGER,
                end_location_id INTEGER,
                for_corporation INTEGER DEFAULT 0,
                fetch_time TEXT NOT NULL,
                items_fetched_at TEXT
            );
            CREATE TABLE IF NOT EXISTS contract_items (
                contract_id INTEGER NOT NULL,
                record_id INTEGER NOT NULL,
                item_id INTEGER,
                type_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                is_blueprint_copy INTEGER DEFAULT 0,
                is_included INTEGER DEFAULT 1,
                material_efficiency INTEGER DEFAULT 0,
                time_efficiency INTEGER DEFAULT 0,
                runs INTEGER DEFAULT 1,
                PRIMARY KEY (contract_id, record_id)
            );
            CREATE TABLE IF NOT EXISTS contract_issuers (
                issuer_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                fetched_at TEXT NOT NULL
            );
            """
        )


def test_estimate_parse_unmatched_row_index_recalc_and_add_hangar(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]

    # 多格式粘贴：重复 Tritanium（自动合并并累计 merged_count）+ 未匹配物品
    text = "Tritanium\t100\nTritanium\t200\nUnknownSuperItem\t5"
    resp = client.post("/api/estimate/parse", json={"text": text, "hub": "Jita", "discount": 0.9})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    items = data["items"]
    assert len(items) == 2, f"重复物品应合并且保留未匹配行: {items}"
    indices = [r["row_index"] for r in items]
    assert len(set(indices)) == 2, "row_index 必须唯一"
    unmatched_rows = [r for r in items if not r["matched"]]
    assert len(unmatched_rows) == 1
    assert "UnknownSuperItem" in data["unmatched"]

    # 验证合并结果与 avg = (sell + buy) / 2 口径
    first = items[0]
    assert first["qty"] == 300
    assert first["merged_count"] == 2
    assert first["avg_unit"] == pytest.approx((first["sell_unit"] + first["buy_unit"]) / 2.0, rel=1e-4)

    # 修改第二行 qty 和 custom_price，调用 /recalc 保留独立编辑不覆盖第一行
    edited = [dict(r) for r in items]
    edited[1]["qty"] = 500
    edited[1]["custom_price"] = 12.0
    edited[1]["me"] = 10
    recalc = client.post("/api/estimate/recalc", json={"items": edited, "hub": "Jita", "discount": 1.0})
    assert recalc.status_code == 200, recalc.text
    r_items = recalc.json()["items"]
    by_idx = {r["row_index"]: r for r in r_items}
    assert by_idx[edited[0]["row_index"]]["qty"] == 300
    assert by_idx[edited[1]["row_index"]]["qty"] == 500
    assert by_idx[edited[1]["row_index"]]["custom_price"] == pytest.approx(12.0)
    assert by_idx[edited[1]["row_index"]]["me"] == 10

    # 入库：默认买价（price_basis='buy'），跳过未匹配行
    hid = int(client.get("/api/inventory/hangars").json()["items"][0]["id"])
    add_resp = client.post("/api/estimate/add-to-hangar", json={"hangar_id": hid, "items": r_items})
    assert add_resp.status_code == 200, add_resp.text
    add_data = add_resp.json()
    assert add_data["price_basis"] == "buy"
    assert add_data["added"] >= 1
    assert add_data["skipped"] >= 1


def test_query_suggest_dashboard_item_panels_market_tree_manufacturable_compare(
    isolated_web_env: dict[str, Any],
) -> None:
    client = isolated_web_env["client"]

    # suggest：前缀命中 + 图标 URL + 排除垃圾类别
    sg = client.get("/api/query/suggest?q=三钛&limit=10")
    assert sg.status_code == 200, sg.text
    sg_items = sg.json()
    assert len(sg_items) >= 1
    assert sg_items[0]["icon_url"] == f"/api/icons/{sg_items[0]['type_id']}.png"

    # dashboard：含 asset_summary (5 行) + occupancy + buy/sell_orders
    db_resp = client.get("/api/query/dashboard?range_key=month")
    assert db_resp.status_code == 200, db_resp.text
    dash = db_resp.json()
    assert "asset_history" in dash
    assert "asset_summary" in dash
    assert len(dash["asset_summary"]) == 5
    keys = {r["key"] for r in dash["asset_summary"]}
    assert "line_value" in keys
    assert "occupancy" in dash
    assert "buy_orders" in dash and "sell_orders" in dash

    # corp-wallet 开关
    cw = client.post("/api/query/dashboard/corp-wallet?enabled=false")
    assert cw.status_code == 200 and cw.json()["include_corp_wallet"] is False

    # 物品详情 / 精炼 / 材料 / 建议
    det = client.get("/api/query/item/587?region=Jita")
    assert det.status_code == 200, det.text
    assert "hub_prices" in det.json()

    ref = client.get("/api/query/item/34/refine?region=Jita&qty=100")
    assert ref.status_code == 200, ref.text
    assert "refinable" in ref.json()

    mat = client.get("/api/query/item/587/materials?region=Jita&qty=2&bp_me=0")
    assert mat.status_code == 200, mat.text
    assert mat.json()["has_recipe"] is True
    assert len(mat.json()["materials"]) == 2

    adv = client.get("/api/query/item/34/advice?region=Jita")
    assert adv.status_code == 200, adv.text
    assert "verdict" in adv.json()

    # market-tree & all-items
    mt = client.get("/api/query/market-tree?manufacturable_only=false")
    assert mt.status_code == 200, mt.text
    assert mt.json()["count"] >= 1

    ai = client.get("/api/query/all-items?region=Jita&limit=50")
    assert ai.status_code == 200, ai.text
    assert "items" in ai.json()

    # manufacturable 12 列
    mfg = client.post("/api/query/manufacturable", json={"limit": 50, "score_params": {"hub": "Jita"}})
    assert mfg.status_code == 200, mfg.text
    assert "items" in mfg.json()

    # compare 3 模式 + CSV
    for mode in ("manufacturing", "trade", "reaction"):
        cmp_resp = client.post("/api/query/compare", json={"items": [34, 587], "mode": mode, "hub": "Jita"})
        assert cmp_resp.status_code == 200, cmp_resp.text
        cdata = cmp_resp.json()
        assert "columns" in cdata and "csv_text" in cdata


def test_trade_rank_market_tree_and_cart_sse(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    sse_events = isolated_web_env["sse_events"]

    mt = client.get("/api/commerce/trade/market-tree")
    assert mt.status_code == 200, mt.text
    assert len(mt.json()["items"]) >= 1

    # 默认 Jita sell -> Amarr buy（587: Jita sell 400000 -> Amarr buy 390000; 34: Jita sell 5 -> Amarr buy 6）
    tr = client.get("/api/commerce/trade/rank?src_region=Jita&dst_region=Amarr&from_side=sell&to_side=buy&limit=500")
    assert tr.status_code == 200, tr.text
    tdata = tr.json()
    assert tdata["from_side"] == "sell" and tdata["to_side"] == "buy"
    assert tdata["min_liquidity"] == 1
    tri_rows = [r for r in tdata["items"] if r["type_id"] == 34]
    assert len(tri_rows) == 1
    tri = tri_rows[0]
    assert tri["icon_url"] == "/api/icons/34.png"
    assert tri["spread"] == pytest.approx(1.0)
    assert tri["pm3"] == pytest.approx(100.0)

    # 购物车增删改清 & SSE 事件
    sse_events.clear()
    add = client.post(
        "/api/commerce/trade/cart/items",
        json={
            "type_id": 34,
            "name": "三钛合金",
            "from_hub": "Jita",
            "from_mode": "sell",
            "to_hub": "Amarr",
            "to_mode": "buy",
            "price_a": 5.0,
            "price_b": 6.0,
            "volume": 0.01,
            "qty": 100,
        },
    )
    assert add.status_code == 200, add.text
    assert any(name == "trade_cart_changed" for name, _ in sse_events)
    cart = client.get("/api/commerce/trade/cart").json()
    item = cart["groups"][0]["rows"][0]
    assert item["icon_url"] == "/api/icons/34.png"

    # 标记已购并清空
    patch = client.patch(
        "/api/commerce/trade/cart/items",
        json={"group_index": 0, "row_index": 0, "purchased": True},
    )
    assert patch.status_code == 200, patch.text
    clr = client.delete("/api/commerce/trade/cart/purchased")
    assert clr.status_code == 200, clr.text


def test_contracts_sql_fixes_regions_items_pricing_and_watchlist(isolated_web_env: dict[str, Any]) -> None:
    client = isolated_web_env["client"]
    db = isolated_web_env["db"]
    _ensure_contract_tables(db)

    now = datetime.now(UTC)
    past = (now - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    soon = (now + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    later = (now + timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ft = now.strftime("%Y-%m-%d %H:%M:%S")

    with db.write_transaction("mkt") as conn:
        # 101: 已过期合同（默认 hide_expired=True 必须隐藏）
        conn.execute(
            """
            INSERT INTO public_contracts (contract_id, region_id, type, title, price, buyout, volume, date_expired, fetch_time)
            VALUES (101, 10000002, 'item_exchange', 'ExpiredBP', 1000, 0, 0.01, ?, ?)
            """,
            (past, ft),
        )
        # 102: 蓝图合同（volume=0.01 <= 0.05），剩 2 小时，price=50000
        conn.execute(
            """
            INSERT INTO public_contracts (contract_id, region_id, type, title, price, buyout, volume, date_expired, fetch_time)
            VALUES (102, 10000002, 'item_exchange', 'RifterBPC', 50000, 0, 0.01, ?, ?)
            """,
            (soon, ft),
        )
        # 103: 非蓝图合同（volume=27500），剩 48 小时，region=10000043 (Amarr)
        conn.execute(
            """
            INSERT INTO public_contracts (contract_id, region_id, type, title, price, buyout, volume, date_expired, fetch_time)
            VALUES (103, 10000043, 'item_exchange', 'AmarrRifter', 300000, 0, 27500, ?, ?)
            """,
            (later, ft),
        )
        # 104: 拍卖合同，buyout=200000 > price=10000（COALESCE(NULLIF(buyout,0),price) 应按 200000 过滤）
        conn.execute(
            """
            INSERT INTO public_contracts (contract_id, region_id, type, title, price, buyout, volume, date_expired, fetch_time)
            VALUES (104, 10000002, 'auction', 'AuctionRifter', 10000, 200000, 27500, ?, ?)
            """,
            (later, ft),
        )
        conn.execute(
            """
            INSERT INTO contract_items (contract_id, record_id, type_id, quantity, is_blueprint_copy, is_included)
            VALUES (103, 1, 587, 1, 0, 1)
            """
        )

    # 修复 1：默认隐藏已过期
    c_all = client.get("/api/commerce/contracts?contract_type=item_exchange")
    assert c_all.status_code == 200, c_all.text
    ids = {r["contract_id"] for r in c_all.json()["items"]}
    assert 101 not in ids, "默认必须隐藏已过期合同"
    assert {102, 103}.issubset(ids)

    # 修复 2：COALESCE(NULLIF(buyout,0), price)
    c_auc = client.get("/api/commerce/contracts?contract_type=auction&min_price=150000")
    assert c_auc.status_code == 200, c_auc.text
    assert [r["contract_id"] for r in c_auc.json()["items"]] == [104]

    # 修复 3：min_hours_left 下推 SQL
    c_hrs = client.get("/api/commerce/contracts?contract_type=item_exchange&min_hours_left=24")
    assert c_hrs.status_code == 200, c_hrs.text
    assert {r["contract_id"] for r in c_hrs.json()["items"]} == {103}

    # 修复 4：blueprint_only 启发式 volume <= 0.05
    c_bp = client.get("/api/commerce/contracts?contract_type=item_exchange&blueprint_only=true")
    assert c_bp.status_code == 200, c_bp.text
    assert {r["contract_id"] for r in c_bp.json()["items"]} == {102}

    # 修复 5：过滤后精确 Tab 计数
    assert c_bp.json()["counts"]["item_exchange"] == 1
    assert c_bp.json()["counts"]["auction"] == 1

    # 合同物品明细按合同所在星域（Amarr 10000043 -> 587 sell = 450000，而非 Jita 400000）计价
    det = client.get("/api/commerce/contracts/103/items")
    assert det.status_code == 200, det.text
    ddata = det.json()
    assert ddata["region_id"] == 10000043
    assert ddata["items"][0]["unit_price"] == pytest.approx(450000.0)

    # task-status & 批量关注
    ts = client.get("/api/commerce/contracts/task-status")
    assert ts.status_code == 200 and ts.json()["busy"] is False

    wb = client.post("/api/commerce/contracts/watchlist-batch", json={"type_ids": [34, 587], "region_id": 10000002})
    assert wb.status_code == 200, wb.text
