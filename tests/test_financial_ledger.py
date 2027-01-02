"""长期财务账本回归测试：v33 迁移、from_id 游标分页、动态重放、2+1 老存货、4 项费用、燃料块开关、防双扣与 API。"""

from __future__ import annotations

import asyncio
import shutil
import sqlite3
import tempfile
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import financial_ledger as fl_route
from domain.financial_ledger import classify_journal_expense, compute_financial_ledger
from services.esi import esi_wallet_archive as archive_svc
from services.infra.schema_migrations import DB_SCHEMA_VERSIONS
from services.infra.schema_migrations_financial_ledger import FINANCIAL_LEDGER_DDL_STATEMENTS
from services.market import financial_ledger_service as fl_svc


def test_user_v33_migration_is_idempotent(tmp_path):
    """user.db v32→v33 迁移可重复执行并创建三张财务账本表。"""
    assert DB_SCHEMA_VERSIONS["user"] >= 33
    db_path = tmp_path / "user.db"
    conn = sqlite3.connect(str(db_path))
    for sql in FINANCIAL_LEDGER_DDL_STATEMENTS:
        conn.execute(sql)
    for sql in FINANCIAL_LEDGER_DDL_STATEMENTS:
        conn.execute(sql)
    conn.commit()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert {"wallet_transactions_archive", "wallet_journal_archive", "cost_lot_entries"} <= tables


def test_transactions_cursor_pagination_from_id(monkeypatch):
    """验证 /wallet/transactions/ 按 ?from_id=<最小 transaction_id> 倒序游标分页拉取多页。"""
    requested_urls: list[str] = []

    class _FakeLimiter:
        async def acquire(self) -> None:
            return None

    class _FakeResp:
        def __init__(self, payload):
            self.status = 200
            self._payload = payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def json(self, content_type=None):
            return self._payload

        async def text(self):
            return ""

    class _FakeSession:
        def get(self, url, headers=None):
            requested_urls.append(url)
            if "from_id=" not in url:
                # 满 2500 条触发下一页游标
                return _FakeResp([{"transaction_id": 5000 - i} for i in range(2500)])
            return _FakeResp([{"transaction_id": 2500}, {"transaction_id": 2499}])

    monkeypatch.setattr("services.esi.client.GLOBAL_ESI_LIMITER", _FakeLimiter())

    items, err = asyncio.run(
        archive_svc._fetch_transactions_cursor_async(
            _FakeSession(),  # type: ignore[arg-type]
            "https://esi.evetech.net/latest/characters/1001/wallet/transactions/",
            "tok",
            required_scope="esi-wallet.read_character_wallet.v1",
            label="test",
            granted_scopes={"esi-wallet.read_character_wallet.v1"},
        )
    )
    assert err is None
    assert len(requested_urls) == 2
    assert "from_id=2501" in requested_urls[1]
    assert len(items) == 2502


def test_domain_ledger_shared_pool_vs_single_owner_and_2plus1():
    """验证合并共享成本池 vs 单主体独立视角，以及老存货 2+1 未匹配成本口径。"""
    owned = {101, 102}
    lots = [
        {
            "id": 1,
            "owner_type": "character",
            "owner_id": 101,
            "type_id": 587,
            "quantity": 10,
            "unit_cost": 100.0,
            "manual_unit_cost": None,
            "source_kind": "market_buy",
            "included_job_tax": 0.0,
            "cost_basis": "actual",
            "is_ignored": 0,
            "occurred_at": "2026-12-01T10:00:00Z",
        }
    ]
    txs = [
        {
            "owner_type": "character",
            "owner_id": 102,
            "transaction_id": 1,
            "date_iso": "2026-12-02T10:00:00Z",
            "type_id": 587,
            "quantity": 15,
            "unit_price": 150.0,
            "is_buy": 0,
            "client_id": 999,
            "is_internal_transfer": 0,
            "is_ignored": 0,
        },
        # 内部互转卖出应被剔除
        {
            "owner_type": "character",
            "owner_id": 101,
            "transaction_id": 2,
            "date_iso": "2026-12-02T11:00:00Z",
            "type_id": 587,
            "quantity": 10,
            "unit_price": 100.0,
            "is_buy": 0,
            "client_id": 102,
            "is_internal_transfer": 0,
            "is_ignored": 0,
        },
    ]

    merged = compute_financial_ledger(
        transactions=txs,
        journals=[],
        cost_lots=lots,
        owned_entity_ids=owned,
        market_ref_prices={587: 110.0},
        scope_owner=None,
        exclude_internal=True,
    )
    assert merged["kpi"]["gross_profit"] == 500.0  # 10 * (150 - 100)
    assert merged["kpi"]["unmatched_sales_qty"] == 5.0
    assert merged["kpi"]["unmatched_sales_isk"] == 750.0
    assert merged["kpi"]["unmatched_estimated_profit"] == 200.0  # 5 * (150 - 110)

    single = compute_financial_ledger(
        transactions=txs,
        journals=[],
        cost_lots=lots,
        owned_entity_ids=owned,
        market_ref_prices={587: 110.0},
        scope_owner=("character", 102),
        exclude_internal=True,
    )
    assert single["kpi"]["gross_profit"] == 0.0
    assert single["kpi"]["unmatched_sales_qty"] == 15.0


def test_expenses_fuel_switch_escrow_and_double_tax_guard():
    """验证 4 项费用分类、燃料块开关、经营净现金流剔除 Escrow 与防安装费双重扣除。"""
    assert classify_journal_expense("brokers_fee") == "broker_fee"
    assert classify_journal_expense("transaction_tax") == "sales_tax"
    assert classify_journal_expense("industry_job_tax") == "industry_tax"
    assert classify_journal_expense("office_rental_fee") == "facility_ops"
    assert classify_journal_expense("market_escrow") == "other"

    lots = [
        # 工业完工批次：总成本 1000（已含 200 安装费）
        {
            "id": 1,
            "owner_type": "character",
            "owner_id": 101,
            "type_id": 600,
            "quantity": 1,
            "unit_cost": 1000.0,
            "manual_unit_cost": None,
            "source_kind": "plan_completed",
            "included_job_tax": 200.0,
            "cost_basis": "actual",
            "is_ignored": 0,
            "occurred_at": "2026-12-01T08:00:00Z",
        },
        # 燃料块市场买入：默认入成本池，开开关后进 facility_ops
        {
            "id": 2,
            "owner_type": "character",
            "owner_id": 101,
            "type_id": 4051,
            "quantity": 10,
            "unit_cost": 50.0,
            "manual_unit_cost": None,
            "source_kind": "market_buy",
            "included_job_tax": 0.0,
            "cost_basis": "actual",
            "is_ignored": 0,
            "occurred_at": "2026-12-01T09:00:00Z",
        },
    ]
    txs = [
        {
            "owner_type": "character",
            "owner_id": 101,
            "transaction_id": 10,
            "date_iso": "2026-12-02T10:00:00Z",
            "type_id": 600,
            "quantity": 1,
            "unit_price": 1500.0,
            "is_buy": 0,
            "client_id": 999,
            "is_internal_transfer": 0,
            "is_ignored": 0,
        }
    ]
    journals = [
        {
            "owner_type": "character",
            "owner_id": 101,
            "date_iso": "2026-12-01T08:00:00Z",
            "ref_type": "industry_job_tax",
            "amount": -200.0,
            "is_ignored": 0,
        },
        {
            "owner_type": "character",
            "owner_id": 101,
            "date_iso": "2026-12-02T10:00:00Z",
            "ref_type": "brokers_fee",
            "amount": -30.0,
            "is_ignored": 0,
        },
        {
            "owner_type": "character",
            "owner_id": 101,
            "date_iso": "2026-12-02T10:00:00Z",
            "ref_type": "transaction_tax",
            "amount": -50.0,
            "is_ignored": 0,
        },
        {
            "owner_type": "character",
            "owner_id": 101,
            "date_iso": "2026-12-02T10:00:00Z",
            "ref_type": "market_transaction",
            "amount": 1500.0,
            "is_ignored": 0,
        },
        # 挂买单冻结金：不得影响经营净现金流
        {
            "owner_type": "character",
            "owner_id": 101,
            "date_iso": "2026-12-02T11:00:00Z",
            "ref_type": "market_escrow",
            "amount": -1_000_000.0,
            "is_ignored": 0,
        },
    ]

    res_default = compute_financial_ledger(
        transactions=txs,
        journals=journals,
        cost_lots=lots,
        owned_entity_ids={101},
        fuel_block_type_ids={4051},
        fuel_blocks_as_expense=False,
    )
    assert res_default["kpi"]["capitalized_job_tax_deduped"] == 200.0
    assert res_default["kpi"]["deducted_expenses"] == 80.0  # 30 + 50，不二次扣 200
    assert res_default["kpi"]["net_profit"] == 420.0  # (1500 - 1000) - 80
    assert res_default["kpi"]["operating_cashflow"] == 1220.0  # 1500 - 200 - 30 - 50（已剔除 -1,000,000 Escrow）
    assert res_default["expense_breakdown"]["facility_ops"] == 0.0

    res_fuel_exp = compute_financial_ledger(
        transactions=txs,
        journals=journals,
        cost_lots=lots,
        owned_entity_ids={101},
        fuel_block_type_ids={4051},
        fuel_blocks_as_expense=True,
    )
    assert res_fuel_exp["expense_breakdown"]["facility_ops"] == 500.0
    assert res_fuel_exp["kpi"]["net_profit"] == -80.0


def test_financial_api_routes_end_to_end(monkeypatch):
    """验证 /api/financial 全部路由契约与 CSV UTF-8 BOM 导出。"""
    from services.infra.database_manager import DB_PATH_MAP, DatabaseManager, get_db
    from tests.conftest import _create_temp_databases

    tmpdir = tempfile.mkdtemp(prefix="eve_fin_")
    db_paths = _create_temp_databases(tmpdir)
    saved = dict(DB_PATH_MAP)
    DB_PATH_MAP.update(db_paths)
    db = DatabaseManager()
    monkeypatch.setattr(fl_svc, "get_container", lambda: SimpleNamespace(db=db))
    monkeypatch.setattr(archive_svc, "get_container", lambda: SimpleNamespace(db=db))
    fl_svc.invalidate_financial_ledger_cache()

    app = FastAPI()
    app.include_router(fl_route.router, prefix="/api/financial")
    client = TestClient(app)
    try:
        with db.connect("user") as conn:
            archive_svc.ensure_financial_ledger_tables(conn)
            conn.execute(
                "INSERT INTO cost_lot_entries (owner_type, owner_id, type_id, quantity, unit_cost, source_kind, source_ref_id, occurred_at) "
                "VALUES ('character', 101, 587, 5, 100.0, 'market_buy', 1, '2026-12-01T00:00:00Z')"
            )
            conn.commit()

        ov = client.get("/api/financial/overview?range_key=all")
        assert ov.status_code == 200 and ov.json()["ok"] is True

        it_default = client.get("/api/financial/items?range_key=all")
        assert it_default.status_code == 200 and it_default.json()["total"] == 0

        it = client.get("/api/financial/items?range_key=all&only_sold=false")
        assert it.status_code == 200 and it.json()["total"] == 1

        lots = client.get("/api/financial/items/587/lots")
        assert lots.status_code == 200 and len(lots.json()["lots"]) == 1
        lot_id = lots.json()["lots"][0]["id"]

        patch_res = client.patch(f"/api/financial/entries/lot/{lot_id}", json={"manual_unit_cost": 120.0})
        assert patch_res.status_code == 200 and patch_res.json()["ok"] is True

        st_res = client.patch("/api/financial/settings", json={"fuel_blocks_as_expense": True})
        assert st_res.status_code == 200 and st_res.json()["settings"]["fuel_blocks_as_expense"] is True

        csv_res = client.get("/api/financial/export.csv?range_key=all")
        assert csv_res.status_code == 200
        assert csv_res.content.startswith(b"\xef\xbb\xbf")
    finally:
        fl_svc.invalidate_financial_ledger_cache()
        DB_PATH_MAP.clear()
        DB_PATH_MAP.update(saved)
        get_db().close_all()
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_merged_scope_deduplicates_corp_and_char_same_transaction_id():
    """全部合并视角下，同一笔军团成交在角色/军团两表重复出现时只记一次营收与成本出库。"""
    from domain.financial_ledger import compute_financial_ledger

    txs = [
        {
            "owner_type": "character",
            "owner_id": 1001,
            "transaction_id": 9001,
            "date_iso": "2026-12-30T10:00:00Z",
            "type_id": 587,
            "quantity": 10,
            "unit_price": 200.0,
            "is_buy": 0,
            "client_id": 99999,
        },
        {
            "owner_type": "corporation",
            "owner_id": 98795184,
            "transaction_id": 9001,
            "date_iso": "2026-12-30T10:00:00Z",
            "type_id": 587,
            "quantity": 10,
            "unit_price": 200.0,
            "is_buy": 0,
            "client_id": 99999,
        },
    ]
    lots = [
        {
            "owner_type": "character",
            "owner_id": 1001,
            "type_id": 587,
            "quantity": 10.0,
            "unit_cost": 100.0,
            "source_kind": "market_buy",
            "source_ref_id": 8001,
            "occurred_at": "2026-12-29T10:00:00Z",
        },
        {
            "owner_type": "corporation",
            "owner_id": 98795184,
            "type_id": 587,
            "quantity": 10.0,
            "unit_cost": 100.0,
            "source_kind": "market_buy",
            "source_ref_id": 8001,
            "occurred_at": "2026-12-29T10:00:00Z",
        },
    ]

    merged = compute_financial_ledger(
        transactions=txs,
        journals=[],
        cost_lots=lots,
        owned_entity_ids={1001, 98795184},
        scope_owner=None,
    )
    assert merged["kpi"]["total_revenue"] == 2000.0
    assert merged["kpi"]["gross_profit"] == 1000.0
    assert merged["kpi"]["unmatched_sales_qty"] == 0.0


@pytest.mark.asyncio
async def test_wallet_archive_suppresses_corp_warning_when_same_corp_synced_by_another_char():
    """同军团小号排在前面且缺军团钱包权限，但主号成功归档该军团钱包时，不返回缺权限告警。"""
    from unittest.mock import AsyncMock, patch

    from services.esi import esi_wallet_archive as wa

    token_rows = [
        {"character_id": 2117046954, "character_name": "AltNoScope"},
        {"character_id": 2115252966, "character_name": "MainWithScope"},
    ]

    async def _fake_get_token(cid: int):
        if cid == 2117046954:
            return "tok_alt", cid, "AltNoScope"
        return "tok_main", cid, "MainWithScope"

    def _fake_scopes(tok: str) -> set[str]:
        if tok == "tok_main":
            return {"esi-wallet.read_character_wallet.v1", "esi-wallet.read_corporation_wallets.v1"}
        return {"esi-wallet.read_character_wallet.v1"}

    async def _fake_tx(session, url, token, **kwargs):
        return [], None

    async def _fake_paged(session, url, token, **kwargs):
        return [], None

    with (
        patch.object(wa._tk, "list_token_rows", return_value=token_rows),
        patch.object(wa._tk, "get_valid_access_token", side_effect=_fake_get_token),
        patch.object(wa._tk, "_extract_granted_scopes", side_effect=_fake_scopes),
        patch.object(wa._rs, "_fetch_character_corp_id_async", AsyncMock(return_value=98795184)),
        patch.object(wa, "_fetch_transactions_cursor_async", side_effect=_fake_tx),
        patch.object(wa._rs, "_get_paged_json_async", side_effect=_fake_paged),
        patch.object(
            wa,
            "_persist_archive_rows",
            return_value={"transactions_added": 0, "journals_added": 0, "lots_added": 0},
        ),
    ):
        res = await wa._sync_wallet_archive_async(include_corp=True)

    assert res["ok"] is True
    assert res["corp_warnings"] == []
    assert res["missing_corp_wallet_scope"] is False
