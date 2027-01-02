"""v1.2.0 回归测试：私有单物品合同 3 项必检过滤、工业多级级联补录、产出倍率、原料扣减与去重。"""

from __future__ import annotations

from services.market.financial_ledger_enrichment import (
    compute_industrial_backfill_lots,
    parse_single_item_contract,
)


def test_parse_single_item_contract_mandatory_filters():
    """验证单物品合同 3 项必检过滤：内部互转、BPC、混合 is_included、反向收购 reward。"""
    owned = {101, 102}

    # 1. 正向卖出合同（发单方=101，收 price）
    c_sell = {
        "contract_id": 1,
        "type": "item_exchange",
        "status": "finished",
        "issuer_id": 101,
        "acceptor_id": 999,
        "price": 1000.0,
        "reward": 0.0,
        "date_completed": "2026-12-20T00:00:00Z",
    }
    res_sell = parse_single_item_contract(
        c_sell,
        [{"type_id": 34, "quantity": 100, "is_included": True}],
        owner_type="character",
        owner_id=101,
        owned_entity_ids=owned,
    )
    assert res_sell is not None
    assert res_sell["direction"] == "sell"
    assert res_sell["unit_price"] == 10.0

    # 2. 反向收购合同（发单方=101，付 reward 收购）
    c_buy = {
        "contract_id": 2,
        "type": "item_exchange",
        "status": "finished",
        "issuer_id": 101,
        "acceptor_id": 888,
        "price": 0.0,
        "reward": 500.0,
        "date_completed": "2026-12-21T00:00:00Z",
    }
    res_buy = parse_single_item_contract(
        c_buy,
        [{"type_id": 34, "quantity": 50, "is_included": False}],
        owner_type="character",
        owner_id=101,
        owned_entity_ids=owned,
    )
    assert res_buy is not None
    assert res_buy["direction"] == "buy"
    assert res_buy["unit_price"] == 10.0

    # 3. 拒绝内部互转（101 ↔ 102）
    c_internal = {**c_sell, "contract_id": 3, "acceptor_id": 102}
    assert (
        parse_single_item_contract(
            c_internal,
            [{"type_id": 34, "quantity": 10, "is_included": True}],
            owner_type="character",
            owner_id=101,
            owned_entity_ids=owned,
        )
        is None
    )

    # 4. 拒绝 BPC（is_blueprint_copy=True）
    assert (
        parse_single_item_contract(
            c_sell,
            [{"type_id": 588, "quantity": 1, "is_included": True, "is_blueprint_copy": True}],
            owner_type="character",
            owner_id=101,
            owned_entity_ids=owned,
        )
        is None
    )

    # 5. 拒绝混合 is_included（同时包含给出项和索要项）
    assert (
        parse_single_item_contract(
            c_sell,
            [
                {"type_id": 34, "quantity": 10, "is_included": True},
                {"type_id": 34, "quantity": 5, "is_included": False},
            ],
            owner_type="character",
            owner_id=101,
            owned_entity_ids=owned,
        )
        is None
    )


def test_industrial_backfill_yield_cascade_dedup_and_skip_research():
    """验证产出倍率、end_date 正序级联（组件→成品船）、原料扣减、绑定去重及跳过科研。"""
    jobs = [
        # 成品船（时间晚于组件，但故意放在列表前面测试拓扑排序）
        {
            "job_id": 2002,
            "blueprint_type_id": 700,
            "product_type_id": 701,
            "activity_id": 1,
            "runs": 1,
            "status": "delivered",
            "end_date": "2026-12-22T12:00:00Z",
            "owner_type": "character",
            "owner_id": 101,
        },
        # 前置组件：1 run 产出 40 个（验证 blueprint_products.quantity * runs 倍率）
        {
            "job_id": 2001,
            "blueprint_type_id": 600,
            "product_type_id": 601,
            "activity_id": 1,
            "runs": 1,
            "status": "delivered",
            "end_date": "2026-12-22T08:00:00Z",
            "owner_type": "character",
            "owner_id": 101,
        },
        # 已绑定到本地计划 → 必须去重跳过
        {
            "job_id": 2003,
            "blueprint_type_id": 600,
            "product_type_id": 601,
            "activity_id": 1,
            "runs": 2,
            "status": "delivered",
            "end_date": "2026-12-22T09:00:00Z",
            "owner_type": "character",
            "owner_id": 101,
        },
        # 科研任务（activity_id=3）→ 不入成品池
        {
            "job_id": 2004,
            "blueprint_type_id": 600,
            "product_type_id": 601,
            "activity_id": 3,
            "runs": 1,
            "status": "delivered",
            "end_date": "2026-12-22T09:30:00Z",
            "owner_type": "character",
            "owner_id": 101,
        },
    ]

    bp_products = {
        (600, "manufacturing"): (601, 40),
        (700, "manufacturing"): (701, 1),
    }
    bp_materials = {
        (600, "manufacturing"): [(34, 100)],  # 100 * 10 = 1000
        (700, "manufacturing"): [(601, 10)],  # 消费 10 个组件 601
    }
    rows = compute_industrial_backfill_lots(
        jobs,
        bound_job_ids={2003},
        bp_products=bp_products,
        bp_materials=bp_materials,
        bp_me_map={600: 0, 700: 0},
        job_tax_map={2001: 200.0, 2002: 50.0},
        ref_prices={34: 10.0},
    )

    # 预期：job 2001 产生 1 扣料(34) + 1 产出(601 qty=40, total=1200, unit=30)
    #       job 2002 产生 1 扣料(601 qty=-10, unit=30) + 1 产出(701 qty=1, total=350, unit=350)
    assert len(rows) == 4
    job_ids = {r[6] for r in rows}
    assert job_ids == {2001, 2002}

    comp_out = next(r for r in rows if r[6] == 2001 and r[5] == "esi_job_bom_backfill")
    assert comp_out[3] == 40.0
    assert comp_out[4] == 30.0
    assert comp_out[7] == 200.0  # included_job_tax

    ship_consume = next(r for r in rows if r[6] == 2002 and r[5] == "esi_job_bom_consume")
    assert ship_consume[2] == 601
    assert ship_consume[3] == -10.0
    assert ship_consume[4] == 30.0  # 继承前置组件级联成本

    ship_out = next(r for r in rows if r[6] == 2002 and r[5] == "esi_job_bom_backfill")
    assert ship_out[2] == 701
    assert ship_out[3] == 1.0
    assert ship_out[4] == 350.0
    assert ship_out[7] == 50.0


def test_merged_scope_dedups_single_item_contracts_and_marks_local_plan_industrial() -> None:
    """合并视角去重 single_item_contract 入库与负 ID 合同卖出（军团优先），并将 local_plan_output 标为工业品。"""
    from domain.financial_ledger import compute_financial_ledger

    cost_lots = [
        {
            "owner_type": "character",
            "owner_id": 1001,
            "type_id": 34,
            "quantity": 100.0,
            "unit_cost": 12.0,
            "source_kind": "single_item_contract",
            "source_ref_id": 555001,
            "cost_basis": "actual",
            "is_ignored": 0,
            "occurred_at": "2026-12-20T01:00:00Z",
        },
        {
            "owner_type": "corporation",
            "owner_id": 990001,
            "type_id": 34,
            "quantity": 100.0,
            "unit_cost": 10.0,
            "source_kind": "single_item_contract",
            "source_ref_id": 555001,
            "cost_basis": "actual",
            "is_ignored": 0,
            "occurred_at": "2026-12-20T01:00:00Z",
        },
        {
            "owner_type": "local",
            "owner_id": 0,
            "type_id": 587,
            "quantity": 2.0,
            "unit_cost": 500000.0,
            "source_kind": "local_plan_output",
            "source_ref_id": 42,
            "cost_basis": "actual",
            "is_ignored": 0,
            "occurred_at": "2026-12-20T02:00:00Z",
        },
    ]
    transactions = [
        {
            "owner_type": "character",
            "owner_id": 1001,
            "transaction_id": -555002,
            "date_iso": "2026-12-21T01:00:00Z",
            "type_id": 34,
            "quantity": 100,
            "unit_price": 18.0,
            "is_buy": 0,
            "client_id": 8888,
            "is_internal_transfer": 0,
            "is_ignored": 0,
        },
        {
            "owner_type": "corporation",
            "owner_id": 990001,
            "transaction_id": -555002,
            "date_iso": "2026-12-21T01:00:00Z",
            "type_id": 34,
            "quantity": 100,
            "unit_price": 15.0,
            "is_buy": 0,
            "client_id": 8888,
            "is_internal_transfer": 0,
            "is_ignored": 0,
        },
    ]

    res = compute_financial_ledger(
        transactions=transactions,
        journals=[],
        cost_lots=cost_lots,
        owned_entity_ids={1001, 990001},
        scope_owner=None,
    )
    by_tid = {it["type_id"]: it for it in res["items"]}
    assert by_tid[34]["bought_qty"] == 100.0
    assert by_tid[34]["sold_qty"] == 100.0
    assert by_tid[34]["revenue"] == 1500.0
    assert by_tid[34]["cogs"] == 1000.0
    assert by_tid[34]["realized_profit"] == 500.0
    assert by_tid[587]["is_industrial"] is True


def test_backfill_industrial_cost_lots_dedups_personal_and_corp_by_job_id(tmp_path, monkeypatch) -> None:
    """同一军团作业同时出现在个人和军团接口时，按 job_id 去重且军团优先，绝不双倍写 BOM 批次。"""
    import sqlite3

    from services.market import financial_ledger_enrichment as enrich

    user_db = tmp_path / "user.db"
    bp_db = tmp_path / "bp.db"
    mkt_db = tmp_path / "mkt.db"

    bconn = sqlite3.connect(str(bp_db))
    bconn.executescript(
        """
        CREATE TABLE blueprint_products (blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER);
        CREATE TABLE blueprint_materials (blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER);
        INSERT INTO blueprint_products VALUES (600, 'manufacturing', 601, 1);
        INSERT INTO blueprint_materials VALUES (600, 'manufacturing', 34, 10);
        """
    )
    bconn.commit()
    bconn.close()

    mconn = sqlite3.connect(str(mkt_db))
    mconn.execute("CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, sell_price REAL, buy_price REAL)")
    mconn.execute("INSERT INTO market_prices VALUES (34, 10000002, 5.0, 4.0)")
    mconn.commit()
    mconn.close()

    class _FakeDb:
        def connect(self, alias: str) -> sqlite3.Connection:
            p = {"user": user_db, "bp": bp_db, "mkt": mkt_db}[alias]
            return sqlite3.connect(str(p))

    class _FakeContainer:
        db = _FakeDb()

    monkeypatch.setattr(enrich, "get_container", lambda: _FakeContainer())
    monkeypatch.setattr(enrich._tk, "list_token_rows", lambda: [{"character_id": 1001}])
    shared_job = {
        "job_id": 77701,
        "blueprint_type_id": 600,
        "product_type_id": 601,
        "activity_id": 1,
        "runs": 1,
        "status": "delivered",
        "end_date": "2026-12-25T10:00:00Z",
        "cost": 100.0,
    }
    monkeypatch.setattr(
        enrich._rs,
        "fetch_personal_industry_jobs",
        lambda _cid, include_completed=True: {"ok": True, "items": [shared_job]},
    )
    monkeypatch.setattr(
        enrich._rs,
        "fetch_corp_industry_jobs",
        lambda _cid, include_completed=True: {"ok": True, "corporation_id": 990001, "items": [shared_job]},
    )

    res = enrich.backfill_industrial_cost_lots(include_corp=True)
    assert res["ok"] is True
    assert res["jobs_backfilled"] == 2

    uconn = sqlite3.connect(str(user_db))
    rows = uconn.execute(
        "SELECT owner_type, owner_id, source_kind, source_ref_id FROM cost_lot_entries ORDER BY source_kind"
    ).fetchall()
    uconn.close()
    assert rows == [
        ("corporation", 990001, "esi_job_bom_backfill", 77701),
        ("corporation", 990001, "esi_job_bom_consume", 77701),
    ]


def test_patch_financial_entry_route_forwards_owner_scope(tmp_path, monkeypatch) -> None:
    """PATCH /api/financial-ledger/entries/{kind}/{id} 透传 owner_type/owner_id，避免跨主体误改。"""
    import sqlite3

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.routes.financial_ledger import router as ledger_router
    from services.esi import esi_wallet_archive
    from services.market import financial_ledger_service as svc

    user_db = tmp_path / "user.db"
    conn = sqlite3.connect(str(user_db))
    esi_wallet_archive.ensure_financial_ledger_tables(conn)
    conn.executemany(
        "INSERT INTO wallet_transactions_archive "
        "(owner_type, owner_id, division, transaction_id, date_iso, type_id, quantity, unit_price, is_buy, is_ignored) "
        "VALUES (?, ?, 1, 9001, '2026-12-20T00:00:00Z', 34, 10, 5.0, 0, 0)",
        [("character", 1001), ("corporation", 990001)],
    )
    conn.commit()
    conn.close()

    class _FakeDb:
        def connect(self, alias: str) -> sqlite3.Connection:
            assert alias == "user"
            return sqlite3.connect(str(user_db))

    class _FakeContainer:
        db = _FakeDb()

    monkeypatch.setattr(svc, "get_container", lambda: _FakeContainer())
    app = FastAPI()
    app.include_router(ledger_router, prefix="/api/financial-ledger")
    client = TestClient(app)

    resp = client.patch(
        "/api/financial-ledger/entries/transaction/9001",
        json={"is_ignored": True, "owner_type": "character", "owner_id": 1001},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True

    check = sqlite3.connect(str(user_db))
    states = dict(
        check.execute(
            "SELECT owner_type, is_ignored FROM wallet_transactions_archive WHERE transaction_id = 9001"
        ).fetchall()
    )
    check.close()
    assert states == {"character": 1, "corporation": 0}
