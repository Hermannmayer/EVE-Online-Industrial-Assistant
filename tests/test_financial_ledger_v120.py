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
