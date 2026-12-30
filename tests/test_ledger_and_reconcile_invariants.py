"""Stage 4 幂等账本、乱序事件免疫、守恒公式、403 保护与产线对账不变性测试矩阵。"""

from __future__ import annotations

from pathlib import Path

import pytest

from domain.industry_reconcile import (
    compute_deduped_line_counts,
    esi_activity_to_capacity_line,
    norm_activity_bucket,
    plan_activity_id,
)
from domain.inventory_ledger import (
    LedgerEntry,
    LedgerEventType,
    compute_weighted_avg_cost,
    make_idempotency_key,
    plan_order_transition_events,
    replay_ledger,
)
from repositories import IndustryWriteRepository, InventoryLedgerRepository
from services.infra.schema_baseline_user import init_fresh_user_db


def _init_repo(tmp_path: Path) -> tuple[Path, InventoryLedgerRepository, IndustryWriteRepository]:
    db_path = tmp_path / "user.db"
    init_fresh_user_db(db_path)
    return db_path, InventoryLedgerRepository(db_path), IndustryWriteRepository(db_path)


def test_ledger_triple_replay_is_strictly_idempotent(tmp_path: Path) -> None:
    """同一批入库/挂单/成交事件连跑 3 遍：第 1 遍全量落库，第 2/3 遍严格零增量、零漂移。"""
    _db_path, ledger_repo, _ = _init_repo(tmp_path)
    stock_in = LedgerEntry(
        idempotency_key=make_idempotency_key("stock_in", 1, 587, 100, 1000.0, "init"),
        hangar_id=1,
        type_id=587,
        event_type=LedgerEventType.STOCK_IN,
        qty_delta=100,
        unit_cost=1000.0,
        source="manual",
    )
    freeze = plan_order_transition_events(
        None,
        {"order_id": 9001, "type_id": 587, "volume_remain": 60, "price": 1500.0, "status": "active"},
        hangar_id=1,
        unit_cost=1000.0,
    )
    fill = plan_order_transition_events(
        {"order_id": 9001, "type_id": 587, "volume_remain": 60, "price": 1500.0, "status": "active"},
        {"order_id": 9001, "type_id": 587, "volume_remain": 35, "price": 1500.0, "status": "active"},
        hangar_id=1,
        unit_cost=1000.0,
    )
    batch = [stock_in, *freeze, *fill]

    assert ledger_repo.append_entries(batch) == len(batch)
    pos_1 = ledger_repo.compute_positions(hangar_id=1)[(1, 587)]

    assert ledger_repo.append_entries(batch) == 0
    assert ledger_repo.append_entries(batch) == 0
    pos_3 = ledger_repo.compute_positions(hangar_id=1)[(1, 587)]
    assert pos_3 == pos_1
    assert pos_3.available_qty == 40
    assert pos_3.frozen_qty == 35
    assert pos_3.filled_qty_total == 25
    assert pos_3.available_qty + pos_3.frozen_qty + pos_3.filled_qty_total == 100


def test_ledger_out_of_order_events_do_not_rollback_terminal_order() -> None:
    """乱序事件（先收到 ORDER_FILLED 终态，再收到迟到的 ORDER_FREEZE / PARTIAL_FILL）不回滚不双扣。"""
    entries = [
        LedgerEntry(
            idempotency_key="k-in",
            hangar_id=1,
            type_id=587,
            event_type=LedgerEventType.STOCK_IN,
            qty_delta=50,
            unit_cost=200.0,
        ),
        LedgerEntry(
            idempotency_key="k-filled",
            hangar_id=1,
            type_id=587,
            event_type=LedgerEventType.ORDER_FILLED,
            frozen_delta=-50,
            realized_profit=5000.0,
            order_id=777,
        ),
        LedgerEntry(
            idempotency_key="k-late-freeze",
            hangar_id=1,
            type_id=587,
            event_type=LedgerEventType.ORDER_FREEZE,
            qty_delta=-50,
            frozen_delta=50,
            order_id=777,
        ),
        LedgerEntry(
            idempotency_key="k-late-partial",
            hangar_id=1,
            type_id=587,
            event_type=LedgerEventType.ORDER_PARTIAL_FILL,
            frozen_delta=-20,
            realized_profit=2000.0,
            order_id=777,
        ),
    ]
    pos = replay_ledger(entries)[(1, 587)]
    assert pos.available_qty == 50
    assert pos.frozen_qty == 0
    assert pos.filled_qty_total == 50
    assert pos.realized_profit_total == 5000.0

    # 规划器收到已终态 order_id 时必须直接返回空列表
    assert (
        plan_order_transition_events(
            {"order_id": 777, "type_id": 587, "volume_remain": 50, "price": 300.0, "status": "active"},
            {"order_id": 777, "type_id": 587, "volume_remain": 30, "price": 300.0, "status": "active"},
            hangar_id=1,
            unit_cost=200.0,
            terminal_order_ids={777},
        )
        == []
    )


def test_partial_fill_reprice_and_cancel_satisfy_conservation_formula(tmp_path: Path) -> None:
    """入库 100 -> 挂单 60 -> 部分成交 25(@1500) -> 改价(@1450) -> 撤单 35，严格满足守恒公式。"""
    _db_path, ledger_repo, _ = _init_repo(tmp_path)
    unit_cost = compute_weighted_avg_cost(0, 0.0, 100, 1000.0)
    assert unit_cost == 1000.0

    entries = [
        LedgerEntry(
            idempotency_key=make_idempotency_key("in", 100),
            hangar_id=2,
            type_id=34,
            event_type=LedgerEventType.STOCK_IN,
            qty_delta=100,
            unit_cost=unit_cost,
        )
    ]
    entries.extend(
        plan_order_transition_events(
            None,
            {"order_id": 8801, "type_id": 34, "volume_remain": 60, "price": 1500.0, "status": "active"},
            hangar_id=2,
            unit_cost=unit_cost,
        )
    )
    entries.extend(
        plan_order_transition_events(
            {"order_id": 8801, "type_id": 34, "volume_remain": 60, "price": 1500.0, "status": "active"},
            {"order_id": 8801, "type_id": 34, "volume_remain": 35, "price": 1500.0, "status": "active"},
            hangar_id=2,
            unit_cost=unit_cost,
        )
    )
    entries.extend(
        plan_order_transition_events(
            {"order_id": 8801, "type_id": 34, "volume_remain": 35, "price": 1500.0, "status": "active"},
            {"order_id": 8801, "type_id": 34, "volume_remain": 35, "price": 1450.0, "status": "active"},
            hangar_id=2,
            unit_cost=unit_cost,
        )
    )
    entries.extend(
        plan_order_transition_events(
            {"order_id": 8801, "type_id": 34, "volume_remain": 35, "price": 1450.0, "status": "active"},
            {"order_id": 8801, "type_id": 34, "volume_remain": 0, "price": 1450.0, "status": "cancelled"},
            hangar_id=2,
            unit_cost=unit_cost,
        )
    )

    ledger_repo.append_entries(entries)
    pos = ledger_repo.compute_positions(hangar_id=2)[(2, 34)]
    assert pos.available_qty == 75
    assert pos.frozen_qty == 0
    assert pos.filled_qty_total == 25
    assert pos.available_qty + pos.frozen_qty + pos.filled_qty_total == 100
    assert pos.avg_unit_cost == pytest.approx(1000.0)
    assert pos.realized_profit_total == pytest.approx(12500.0)
    assert 8801 in ledger_repo.get_terminal_order_ids([8801])


def test_corp_403_revocation_preserves_historical_ledger_and_jobs(tmp_path: Path) -> None:
    """军团权限 403 撤销（fetch_ok=False）不得清空或损毁已落盘的历史作业与账本记录。"""
    _db_path, ledger_repo, job_repo = _init_repo(tmp_path)
    assert (
        job_repo.upsert_jobs(
            [
                {"job_id": 1, "source": "personal", "activity_id": 1, "status": "active"},
                {"job_id": 2, "source": "corp", "activity_id": 9, "status": "active"},
            ],
            source="mixed",
            fetch_ok=True,
        )
        == 2
    )
    ledger_repo.append_entry(
        LedgerEntry(
            idempotency_key="corp-hist-1",
            hangar_id=10,
            type_id=587,
            event_type=LedgerEventType.STOCK_IN,
            qty_delta=20,
            unit_cost=500.0,
            source="corp_esi",
        )
    )

    # 模拟军团 403：fetch_ok=False 且返回空数组
    assert job_repo.upsert_jobs([], source="corp", fetch_ok=False) == 0
    assert job_repo.count_jobs(source="personal") == 1
    assert job_repo.count_jobs(source="corp") == 1
    pos = ledger_repo.compute_positions(hangar_id=10)[(10, 587)]
    assert pos.available_qty == 20


def test_industry_reconcile_dedup_buckets_and_capacity_lines() -> None:
    """验证 domain.industry_reconcile 制造/科研/反应分桶与产线去重口径。"""
    assert plan_activity_id("manufacturing") == 1
    assert plan_activity_id("reaction") == 9
    assert norm_activity_bucket(1) == "manufacturing"
    assert norm_activity_bucket(11) == "reaction"
    assert norm_activity_bucket(8) == "science"
    assert esi_activity_to_capacity_line(1) == "mfg"
    assert esi_activity_to_capacity_line(9) == "rxn"
    assert esi_activity_to_capacity_line(5) == "sci"

    counts = compute_deduped_line_counts(
        local_plans=[
            {"id": 10, "activity": "manufacturing"},
            {"id": 11, "activity": "invention"},
        ],
        active_esi_jobs=[
            {"job_id": 100, "activity_id": 1, "status": "active"},
            {"job_id": 101, "activity_id": 9, "status": "active"},
            {"job_id": 102, "activity_id": 1, "status": "delivered"},
        ],
        bound_job_ids={100},
        bound_plan_ids={10},
    )
    assert counts["mfg"] == 1
    assert counts["sci"] == 1
    assert counts["rxn"] == 1
    assert counts["bound_jobs"] == 1
    assert counts["unbound_jobs"] == 1
    assert counts["unbound_plans"] == 1


def test_migrate_user_v30_to_v31_backfills_opening_balance_idempotently(tmp_path: Path) -> None:
    """v30->v31 迁移为存量 inventory_items 幂等补写期初流水，重跑迁移不重复记账且与原存量守恒。"""
    import sqlite3

    from services.infra.schema_migrations_user_late import _migrate_user_v30_to_v31

    db_path = tmp_path / "user.db"
    init_fresh_user_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute("INSERT INTO hangars (id, name) VALUES (1, 'H1')")
        conn.execute("INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (1, 34, 250, 12.5)")
        conn.commit()

    msg1 = _migrate_user_v30_to_v31(str(db_path))
    msg2 = _migrate_user_v30_to_v31(str(db_path))
    assert "1 条" in msg1
    assert "0 条" in msg2

    repo = InventoryLedgerRepository(db_path)
    pos = repo.compute_positions(hangar_id=1)[(1, 34)]
    assert pos.available_qty == 250
    assert pos.avg_unit_cost == pytest.approx(12.5)


def test_inventory_ops_and_queries_conserve_via_ledger_single_source_of_truth(tmp_path: Path) -> None:
    """经过 add_item -> deduct_item -> move_items 后，查询侧从账本重放读出的数量与加权成本严格守恒。"""
    import sqlite3
    from contextlib import contextmanager

    from services.storage import inventory_ops, inventory_queries

    db_path = tmp_path / "user.db"
    init_fresh_user_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute("INSERT INTO hangars (id, name) VALUES (1, 'Src'), (2, 'Dst')")
        conn.commit()

    class _LocalDb:
        @contextmanager
        def connect(self, _name: str):
            c = sqlite3.connect(db_path)
            try:
                yield c
                c.commit()
            finally:
                c.close()

    db = _LocalDb()

    item_id = inventory_ops.add_item(1, 34, 100, 10.0, _db=db)  # type: ignore[arg-type]
    inventory_ops.add_item(1, 34, 100, 20.0, _db=db)  # type: ignore[arg-type]
    assert inventory_queries.get_hangar_stock(1, _db=db) == {34: 200}  # type: ignore[arg-type]
    assert inventory_queries.get_hangar_cost_map(1, _db=db)[34] == pytest.approx(15.0)  # type: ignore[arg-type]

    deducted = inventory_ops.deduct_item(1, 34, 80, _db=db)  # type: ignore[arg-type]
    assert deducted == 80
    assert inventory_queries.get_hangar_stock(1, _db=db) == {34: 120}  # type: ignore[arg-type]

    inventory_ops.move_items([item_id], 2, _db=db)  # type: ignore[arg-type]
    assert inventory_queries.get_hangar_stock(1, _db=db) == {}  # type: ignore[arg-type]
    assert inventory_queries.get_hangar_stock(2, _db=db) == {34: 120}  # type: ignore[arg-type]
    assert inventory_queries.get_hangar_cost_map(2, _db=db)[34] == pytest.approx(15.0)  # type: ignore[arg-type]
