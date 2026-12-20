"""采集器（SDE/物品/蓝图/合同/价格/历史/图标/植入体/改装件）、后台 Worker 与 UI 表模型核心测试。"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sqlite3
import threading
import time
import zipfile
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiosqlite
import pytest
import yaml
from PySide6.QtCore import Qt

from services import price_refresh_service as prs
from services.importers import getblueprints, getcontracts, getitems, getprices, getrigdata, sde_cache, sde_loader
from services.importers.getblueprints import parse_activities
from services.importers.getcontracts import (
    CONTRACT_TYPE_MAP,
    _fetch_issuer_names_async,
    list_contracts_needing_items,
    save_contract_list,
    save_items_batch,
)
from services.importers.getcontracts import init_db as init_contracts_db
from services.importers.geticon import _pending_groups
from services.importers.getimplantdata import (
    fetch_attribute_name,
    fetch_type_dogma,
    get_industry_type_ids,
)
from services.importers.getimplantdata import init_db as init_implant_db
from services.importers.getindustry import _facility_row, industry_data_is_fresh
from services.importers.getitems import (
    _esi_name,
    write_items,
    write_market_tree,
)
from services.importers.getitems import initialize_database as init_items_db
from services.importers.sde_cache import (
    _universe_cache_has_names,
    clear_yaml_cache,
    ensure_universe_cache,
    load_yaml,
)
from services.importers.sde_loader import (
    initialize_database as init_sde_db,
)
from services.importers.sde_loader import (
    write_meta_groups,
    write_universe,
)
from services.init_service import STEPS, InitService, StepStatus
from services.price_history import NOT_MODIFIED
from ui_qml.models.contract_models import (
    _SORT_KEYS,
    AUCTION_VIEW,
    COURIER_VIEW,
    EXCHANGE_VIEW,
    ITEM_COLUMNS,
    ContractItemTableModel,
    ContractTableModel,
    _isk,
    _m3,
    _pct_signed,
    _place,
    _remaining,
)
from ui_qml.models.industry_models import PlanTableModel
from ui_qml.models.inventory_helpers import BlueprintTableModel
from ui_qml.models.inventory_qml_models import BlueprintQmlModel
from ui_qml.models.plan_qml_model import PlanQmlModel
from ui_qml.models.plan_table_constants import COL_MAKE_COST, COL_PROFIT
from ui_qml.workers import esi_skill_worker, init_workers, lifecycle, order_workers, startup_worker
from ui_qml.workers import esi_skill_worker as esw
from ui_qml.workers import esi_wallet_worker as eww
from ui_qml.workers.esi_skill_worker import EsiAuthRevoked, EsiScopeMissing
from ui_qml.workers.industry_page_workers import PlanPriceRefreshWorker
from ui_qml.workers.lifecycle import _DETACHED, detach_worker, drop_worker, wait_detached
from ui_qml.workers.order_workers import OrderFetchWorker

# ════════════════════════════════════════════════════════════════
#  1. UI 表模型（Contract / Plan / Blueprint）
# ════════════════════════════════════════════════════════════════


@pytest.mark.ui
class TestContractModels:
    @pytest.mark.parametrize(
        "seconds, expected",
        [
            (None, "—"),
            (-5, "已过期"),
            (0, "已过期"),
            (90, "0小时1分"),
            (3_600, "1小时0分"),
            (86_400, "1天0小时"),
            (180_000, "2天2小时"),
        ],
    )
    def test_remaining(self, seconds, expected):
        assert _remaining(seconds) == expected

    @pytest.mark.parametrize(
        "value, expected", [(0, "—"), (None, "—"), (1234.5, "1,234"), (1_500_000_000.0, "1,500,000,000")]
    )
    def test_isk(self, value, expected):
        assert _isk(value) == expected

    @pytest.mark.parametrize("value, expected", [(None, "—"), (0, "—"), (12.34, "12.3")])
    def test_m3(self, value, expected):
        assert _m3(value) == expected

    @pytest.mark.parametrize("value, expected", [(None, "—"), (25.0, "+25.0%"), (-12.5, "-12.5%"), (0, "+0.0%")])
    def test_pct_signed(self, value, expected):
        assert _pct_signed(value) == expected

    def test_place_includes_system_and_security(self):
        text = _place("Jita IV - Moon 4", "Jita", 0.95)
        assert "Jita IV - Moon 4" in text and "Jita" in text and "0.9" in text
        assert _place("", "", None) == "未知地点"

    @pytest.mark.parametrize(
        "row, expected",
        [
            ({"jumps": 12, "jumps_status": "ok"}, "12"),
            ({"jumps": None, "jumps_status": "not_computed"}, "未计算"),
            ({"jumps": None, "jumps_status": "unknown_endpoint"}, "未知地点"),
            ({"jumps": None, "jumps_status": "unroutable"}, "需穿低安"),
        ],
    )
    def test_courier_jump_column(self, row, expected):
        assert str(COURIER_VIEW.render(row, 3)) == expected

    def test_auction_and_exchange_views(self):
        row = {"buyout": 500.0, "current_bid": 100.0, "market_value": 1_000.0, "price_diff": 500.0}
        assert str(AUCTION_VIEW.render(row, 3)) == "500"
        assert str(AUCTION_VIEW.render(row, 4)) == "100"
        assert str(AUCTION_VIEW.render(row, 6)) == "+500"
        assert str(AUCTION_VIEW.render({"price_diff": None, "diff_pct": None}, 6)) == "—"
        assert str(AUCTION_VIEW.render({"price_diff": None, "diff_pct": None}, 7)) == "—"
        for status in ("no_items", "no_price"):
            bad = {"status": status, "entry_cost": 35e9, "market_value": 0.0, "price_diff": -35e9, "diff_pct": -100.0}
            for col in (5, 6, 7):
                assert str(AUCTION_VIEW.render(bad, col)) == "—"
        ok = {"status": "ok", "entry_cost": 500.0, "market_value": 1_000.0, "price_diff": 500.0, "diff_pct": 100.0}
        assert str(AUCTION_VIEW.render(ok, 5)) == "1,000"
        assert str(AUCTION_VIEW.render(ok, 6)) == "+500"
        loc_row = {"issuer_name": "张三", "start_station": "吉他 IV", "start_system": "吉他", "start_security": 0.9}
        assert str(AUCTION_VIEW.render(loc_row, 2)) == "张三"
        assert "吉他 IV" in str(AUCTION_VIEW.render(loc_row, 9))
        assert str(AUCTION_VIEW.render({"top_item_name": "空堡蓝图", "item_count": 292}, 0)) == "空堡蓝图 +291"
        assert str(AUCTION_VIEW.render({"top_item_name": "男性尸体", "item_count": 1}, 0)) == "男性尸体"
        assert str(AUCTION_VIEW.render({"top_item_name": "", "item_count": 0}, 0)) == ""

        plain = {"has_blueprint": False, "blueprint_value": 0.0, "manufacturing_profit": 0.0}
        assert [str(EXCHANGE_VIEW.render(plain, c)) for c in (7, 8, 9)] == ["", "—", "—"]
        bp = {"has_blueprint": True, "blueprint_value": 2e7, "manufacturing_profit": 3e6}
        assert [str(EXCHANGE_VIEW.render(bp, c)) for c in (7, 8, 9)] == ["是", "20,000,000", "3,000,000"]

    def test_contract_table_sorting_and_sort_keys(self):
        model = ContractTableModel(COURIER_VIEW)
        model.set_rows([{"isk_per_jump": 5.0}, {"isk_per_jump": 50.0}, {"isk_per_jump": None}])
        model.sort(7, Qt.SortOrder.DescendingOrder)
        assert [r["isk_per_jump"] for r in model._rows] == [50.0, 5.0, None]
        model.set_rows([{"isk_per_jump": 5.0}, {"isk_per_jump": 50.0}, {"isk_per_jump": 9.0}])
        assert [r["isk_per_jump"] for r in model._rows] == [50.0, 9.0, 5.0]
        model.sort(9, Qt.SortOrder.AscendingOrder)
        assert model.rowCount() == 3

        for view in (AUCTION_VIEW, EXCHANGE_VIEW, COURIER_VIEW):
            for column in _SORT_KEYS[view.key]:
                assert 0 <= column < len(view.columns)

        am = ContractTableModel(AUCTION_VIEW)
        am.set_rows([{"issuer_name": "B"}, {"issuer_name": "A"}, {"issuer_name": None}])
        am.sort(2, Qt.SortOrder.AscendingOrder)
        assert [r["issuer_name"] for r in am._rows] == ["A", "B", None]

    def test_contract_item_model(self, monkeypatch):
        monkeypatch.setattr(
            "ui_qml.models.contract_models.icon_url",
            lambda tid: "file:///icons/10039.png" if tid == 10039 else "",
        )
        model = ContractItemTableModel()
        model.set_rows(
            [
                {"type_id": 1, "quantity": 10, "is_blueprint_copy": False, "runs": 1, "unit_price": 5.0},
                {"type_id": 2, "quantity": 1, "is_blueprint_copy": True, "runs": 42},
            ]
        )
        assert model._display(model._rows[0], 7) == "—"
        assert model._display(model._rows[1], 7) == "42"
        assert model._display(model._rows[0], 8) == "5"
        assert model._display(model._rows[0], 9) == "50"
        assert model._display(model._rows[1], 8) == "—"
        assert model._display(model._rows[1], 9) == "—"

        model.set_rows([{"type_id": 10039, "zh_name": "尼佳改良型", "en_name": "Nija", "quantity": 1}])
        assert model._display(model._rows[0], 0) == "尼佳改良型"
        assert model.columnCount() == len(ITEM_COLUMNS) == 13
        icons = model.data(model.index(0, 0), Qt.ItemDataRole.UserRole + 3)
        assert icons and icons[0].endswith("10039.png")
        model.set_rows([{"type_id": 99555555, "zh_name": "某涂装", "quantity": 1}])
        fallback = model.data(model.index(0, 0), Qt.ItemDataRole.UserRole + 3)
        assert fallback and fallback[0].startswith("image://phosphor/")
        assert model.data(model.index(0, 1), Qt.ItemDataRole.UserRole + 3) == []

        assert [model._display(model._rows[0], c) for c in (10, 11, 12)] == ["—", "—", "—"]
        model.set_contract({"entry_cost": 500.0, "market_value": 1_000.0, "price_diff": 500.0, "status": "ok"})
        assert [model._display(model._rows[0], c) for c in (10, 11, 12)] == ["500", "1,000", "+500"]
        model.set_contract({"entry_cost": 500.0, "market_value": 0.0, "price_diff": -500.0, "status": "no_items"})
        assert [model._display(model._rows[0], c) for c in (10, 11, 12)] == ["500", "—", "—"]

        model.set_rows(
            [
                {"type_id": 1, "zh_name": "BPO", "is_blueprint_copy": False},
                {"type_id": 2, "zh_name": "BPC5", "is_blueprint_copy": True, "runs": 5},
                {"type_id": 3, "zh_name": "BPC9", "is_blueprint_copy": True, "runs": 9},
            ]
        )
        model.sort(7, Qt.SortOrder.DescendingOrder)
        assert [r["zh_name"] for r in model._rows] == ["BPC9", "BPC5", "BPO"]


@pytest.mark.ui
class TestPlanTableModel:
    def test_headers_and_display(self, qapp):
        model = PlanTableModel(
            [
                {
                    "product_type_id": 2001,
                    "product_name": "渡鸦级",
                    "me_level": 10,
                    "te_level": 20,
                    "profit": 5_000_000,
                    "status": "in_progress",
                }
            ]
        )
        assert model.rowCount() == 1 and model.columnCount() == 20
        headers = [
            "☐",
            "类别",
            "图标",
            "产品",
            "备注",
            "组号",
            "子级",
            "状态",
            "人物",
            "流程",
            "蓝图",
            "时长",
            "产能",
            "设施",
            "输出",
            "成本",
            "自制成本/件",
            "利润",
            "市场利润率%",
            "个人利润率%",
        ]
        for i, h in enumerate(headers):
            assert model.headerData(i, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == h
        assert model.data(model.index(0, 3), Qt.ItemDataRole.DisplayRole) == "渡鸦级"
        assert model.data(model.index(0, COL_PROFIT), Qt.ItemDataRole.DisplayRole) == "5,000,000"
        assert model.data(model.index(0, 7), Qt.ItemDataRole.DisplayRole) == "生产中"
        assert model.get_plan(0)["product_type_id"] == 2001
        assert model.get_plan(99) == {}

    def test_make_cost_category_status_and_checkbox(self, qapp):
        plans = [
            {
                "product_type_id": 2001,
                "product_name": "渡鸦级",
                "make_cost": 1234567.891,
                "category": "invention",
                "status": "pending",
            },
            {
                "product_type_id": 34,
                "product_name": "三钛合金",
                "make_cost": 0.4,
                "category": "reaction",
                "status": "in_progress",
            },
            {
                "product_type_id": 3009,
                "product_name": "某蓝图",
                "activity": "invention",
                "make_cost": None,
                "category": "manufacturing",
                "status": "completed",
            },
            {"product_type_id": 5678, "product_name": "缺数据"},
        ]
        model = PlanTableModel(plans)
        assert [model.data(model.index(i, COL_MAKE_COST), Qt.ItemDataRole.DisplayRole) for i in range(4)] == [
            "1,234,567.89",
            "0.40",
            "—",
            "—",
        ]
        assert model.data(model.index(0, 1), Qt.ItemDataRole.DisplayRole) == "💡"
        assert model.data(model.index(1, 1), Qt.ItemDataRole.DisplayRole) == "⚗"
        assert model.data(model.index(2, 1), Qt.ItemDataRole.BackgroundRole) is None
        assert [model.data(model.index(i, 7), Qt.ItemDataRole.DisplayRole) for i in range(3)] == [
            "待生产",
            "生产中",
            "已完成",
        ]

        qml_model = PlanQmlModel(
            [
                {"product_type_id": 1, "materials_ready": 1, "status": "pending"},
                {"product_type_id": 2, "materials_ready": 0, "status": "pending"},
            ]
        )
        assert qml_model.data(qml_model.index(0, 0), Qt.ItemDataRole.UserRole + 5) is True
        assert qml_model.data(qml_model.index(1, 0), Qt.ItemDataRole.UserRole + 5) is False
        assert qml_model.data(qml_model.index(0, 0), Qt.ItemDataRole.UserRole + 1) == ""
        assert qml_model.data(qml_model.index(0, 0), Qt.ItemDataRole.DisplayRole) == ""

    def test_output_column_and_sorting(self, qapp):
        plans = [
            {
                "product_type_id": 1,
                "product_name": "A",
                "output_hangar": "Zeta",
                "child_level": 10,
                "_runs": 100,
                "_me_level": 5,
                "notes": 123,
                "status": "pending",
            },
            {
                "product_type_id": 2,
                "product_name": "B",
                "output_hangar": "Alpha",
                "child_level": 2,
                "_runs": 3,
                "_me_level": 10,
                "notes": "b",
                "status": "pending",
            },
            {
                "product_type_id": 3,
                "product_name": "C",
                "output_hangar": "",
                "child_level": 0,
                "_runs": 30,
                "_me_level": 0,
                "notes": None,
                "status": "pending",
            },
        ]
        model = PlanTableModel(plans)
        assert model.data(model.index(0, 14), Qt.ItemDataRole.DisplayRole) == "Zeta"
        assert model.data(model.index(2, 14), Qt.ItemDataRole.DisplayRole) == "-"
        assert not (model.flags(model.index(0, 14)) & Qt.ItemFlag.ItemIsEditable)
        assert model.setData(model.index(0, 14), "其它仓库", Qt.ItemDataRole.EditRole) is False
        assert model.get_plan(0)["output_hangar"] == "Zeta"

        model.sort(14, Qt.SortOrder.AscendingOrder)
        assert [model.data(model.index(r, 3), Qt.ItemDataRole.DisplayRole).strip() for r in range(3)] == ["C", "B", "A"]
        for col, expected in {6: ["C", "B", "A"], 9: ["B", "C", "A"], 10: ["C", "A", "B"]}.items():
            model.sort(col, Qt.SortOrder.AscendingOrder)
            assert [model.data(model.index(r, 3), Qt.ItemDataRole.DisplayRole).strip() for r in range(3)] == expected
        model.sort(4, Qt.SortOrder.AscendingOrder)
        assert [model.data(model.index(r, 3), Qt.ItemDataRole.DisplayRole).strip() for r in range(3)] == ["A", "C", "B"]

    def test_per_line_levels_and_tooltip(self):
        base = {
            "id": 1,
            "product_name": "渡鸦级",
            "me_level": 0,
            "te_level": 0,
            "has_image": True,
            "bound_blueprint_ids": [],
            "need_blueprints": 1,
            "status": "pending",
        }
        assert str(
            PlanTableModel([base]).data(PlanTableModel([base]).index(0, 10), Qt.ItemDataRole.DisplayRole)
        ).startswith("0-0[")

        m_uni = PlanTableModel([{**base, "me_level": 10, "te_level": 20, "line_levels": [(10, 20), (10, 20)]}])
        t_uni = str(m_uni.data(m_uni.index(0, 10), Qt.ItemDataRole.DisplayRole))
        assert t_uni.startswith("10-20[") and "≠" not in t_uni
        assert m_uni.data(m_uni.index(0, 10), Qt.ItemDataRole.ToolTipRole) == ""

        m_diff = PlanTableModel([{**base, "me_level": 0, "te_level": 0, "line_levels": [(10, 20), (10, 20)]}])
        t_diff = str(m_diff.data(m_diff.index(0, 10), Qt.ItemDataRole.DisplayRole))
        assert t_diff.startswith("10-20[") and "≠" not in t_diff

        m_mix = PlanTableModel([{**base, "me_level": 10, "te_level": 20, "line_levels": [(10, 20), (8, 15), (12, 25)]}])
        assert str(m_mix.data(m_mix.index(0, 10), Qt.ItemDataRole.DisplayRole)).startswith("8-15≠[")
        tip = m_mix.data(m_mix.index(0, 10), Qt.ItemDataRole.ToolTipRole)
        assert "第 1 条线" in tip and "第 2 条线" in tip


@pytest.mark.ui
class TestBlueprintInventoryModels:
    _ROWS = [
        {"blueprint_type_id": 3001, "is_bpo": False, "tech_level": 2, "runs": 10, "cost_per_run": 1234.0},
        {"blueprint_type_id": 3002, "is_bpo": False, "tech_level": 1, "runs": 10, "cost_per_run": 1234.0},
        {"blueprint_type_id": 3003, "is_bpo": True, "tech_level": 2, "runs": 0, "cost_per_run": 1234.0},
        {"blueprint_type_id": 3004, "is_bpo": False, "tech_level": 2, "runs": 10, "cost_per_run": 0.0},
        {"blueprint_type_id": 3005, "is_bpo": False, "tech_level": 3, "runs": 20, "cost_per_run": 2345.0},
        {"blueprint_type_id": 3006, "is_bpo": True, "tech_level": 3, "runs": 0, "cost_per_run": 2345.0},
    ]

    def test_cost_column_display_and_sort(self, qapp):
        model = BlueprintTableModel(self._ROWS)
        assert model.columnCount() == 14
        assert model.headerData(13, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == "蓝图成本"
        expected = ["1,234 ISK", "—", "—", "—", "2,345 ISK", "—"]
        assert [model.data(model.index(i, 13), Qt.ItemDataRole.DisplayRole) for i in range(6)] == expected

        qml = BlueprintQmlModel(self._ROWS)
        text_role = int(Qt.ItemDataRole.UserRole) + 1
        assert [qml.data(qml.index(i, 13), text_role) for i in (0, 1, 4)] == ["1,234 ISK", "—", "2,345 ISK"]
        assert 13 in BlueprintQmlModel.SORTABLE

        sm = BlueprintTableModel(
            [
                {"blueprint_type_id": 1, "is_bpo": False, "tech_level": 2, "cost_per_run": 500.0},
                {"blueprint_type_id": 2, "is_bpo": False, "tech_level": 2, "cost_per_run": 100.0},
            ]
        )
        sm.sort(13, Qt.SortOrder.AscendingOrder)
        assert sm.row_at(0)["blueprint_type_id"] == 2


# ════════════════════════════════════════════════════════════════
#  2. 后台 Worker（Wallet / Orders）
# ════════════════════════════════════════════════════════════════


_CHAR_IDS = {"甲": 111, "乙": 222}
_CHARS = [{"character_id": 111, "character_name": "甲"}, {"character_id": 222, "character_name": "乙"}]
_WALLET = {111: 1000.0, 222: 250.0}
_ORDERS = {
    111: [
        {
            "order_id": 1,
            "is_buy_order": False,
            "price": 5.0,
            "volume_total": 10,
            "volume_remain": 4,
            "location_id": 60003760,
            "type_id": 34,
            "issued": "2026-09-20T00:00:00Z",
            "duration": 90,
            "is_corporation": False,
        }
    ],
    222: [],
}


def _run_wallet_import(monkeypatch, obtain, *, include_corp=False, corp_of=None, corp_balances=None, corp_error=None):
    worker = eww.EsiWalletOrdersWorker()
    monkeypatch.setattr(eww, "list_token_rows", lambda: [dict(r) for r in _CHARS])
    monkeypatch.setattr(eww, "get_include_corp_wallet", lambda: include_corp)
    monkeypatch.setattr(eww.EsiWalletOrdersWorker, "isInterruptionRequested", lambda self: False)
    monkeypatch.setattr(eww.EsiWalletOrdersWorker, "_obtain_token", obtain)

    async def fake_pull(self, client, access, char_id):
        return _WALLET[int(char_id)], [dict(o) for o in _ORDERS[int(char_id)]]

    async def fake_corp(self, client, access, char_id):
        assert include_corp
        return int((corp_of or {})[int(char_id)])

    async def fake_corp_wallet(self, client, access, corp_id):
        if corp_error is not None:
            raise corp_error
        return float((corp_balances or {}).get(int(corp_id), 0.0))

    class _FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(eww.EsiWalletOrdersWorker, "_pull_one", fake_pull)
    monkeypatch.setattr(eww.EsiWalletOrdersWorker, "_character_corp", fake_corp)
    monkeypatch.setattr(eww.EsiWalletOrdersWorker, "_pull_corp_wallet", fake_corp_wallet)
    monkeypatch.setattr("services.client.APIClient", lambda **kwargs: _FakeClient())
    return asyncio.run(worker._import())


@pytest.mark.ui
class TestEsiWalletWorker:
    def test_all_characters_succeed_emits_full_payload(self, qapp, monkeypatch):
        async def obtain(self, client, character_name=None, *, allow_browser=True):
            assert allow_browser is False
            return "tok", _CHAR_IDS[character_name], character_name

        payload = _run_wallet_import(monkeypatch, obtain)
        assert payload["chars"] == 2
        assert payload["wallet_total"] == 1250.0
        assert payload["errors"] == []
        assert sorted(payload["groups"]) == [[111, 0], [111, 1], [222, 0], [222, 1]]
        order = payload["orders"][0]
        assert (order["order_id"], order["char_id"], order["is_buy"], order["is_corp"]) == (1, 111, 0, 0)

    def test_one_character_failing_skips_wallet_but_keeps_orders(self, qapp, monkeypatch):
        async def obtain(self, client, character_name=None, *, allow_browser=True):
            if character_name == "乙":
                raise EsiAuthRevoked("授权已失效")
            return "tok", _CHAR_IDS[character_name], character_name

        payload = _run_wallet_import(monkeypatch, obtain)
        assert payload["chars"] == 1
        assert payload["wallet_total"] is None
        assert [o["order_id"] for o in payload["orders"]] == [1]
        assert payload["groups"] == [[111, 0], [111, 1]]
        assert len(payload["errors"]) == 1 and "乙" in payload["errors"][0]

    def test_corp_wallet_counted_once_and_failure_skips_wallet(self, qapp, monkeypatch):
        async def obtain(self, client, character_name=None, *, allow_browser=True):
            return "tok", _CHAR_IDS[character_name], character_name

        payload = _run_wallet_import(
            monkeypatch, obtain, include_corp=True, corp_of={111: 900, 222: 900}, corp_balances={900: 5e9}
        )
        assert payload["corp_total"] == 5e9
        assert payload["wallet_total"] == 1250.0 + 5e9
        assert payload["include_corp"] is True

        failed = _run_wallet_import(
            monkeypatch,
            obtain,
            include_corp=True,
            corp_of={111: 900, 222: 900},
            corp_error=EsiScopeMissing("缺军团钱包权限"),
        )
        assert failed["wallet_total"] is None and failed["corp_total"] is None
        assert [o["order_id"] for o in failed["orders"]] == [1]
        assert any("军团钱包" in e for e in failed["errors"])


@pytest.mark.parametrize(
    ("statuses", "expect_calls", "expect_ok"),
    [([500, 200], 2, True), ([500], esw._TOKEN_RETRIES, False), ([400], 1, False)],
)
def test_post_token_retry_policy(monkeypatch, statuses, expect_calls, expect_ok):
    class _Resp:
        def __init__(self, status, body=""):
            self.status, self._body = status, body

        async def text(self):
            return self._body

    class _Post:
        def __init__(self, resp):
            self._resp = resp

        async def __aenter__(self):
            return self._resp

        async def __aexit__(self, *_exc):
            return False

    class _Session:
        def __init__(self):
            self.calls = 0

        def post(self, *_a, **_kw):
            st = statuses[min(self.calls, len(statuses) - 1)]
            self.calls += 1
            return _Post(_Resp(st, '{"access_token": "a"}' if st == 200 else ""))

    class _Limiter:
        async def acquire(self):
            return None

    class _Client:
        def __init__(self):
            self.session = _Session()
            self.limiter = _Limiter()

    monkeypatch.setattr(esw, "_TOKEN_RETRY_BASE_S", 0.0)
    client = _Client()
    if expect_ok:
        assert asyncio.run(esw._post_token(client, {"grant_type": "refresh_token"})) == {"access_token": "a"}
    else:
        with pytest.raises(esw._TokenError) as err:
            asyncio.run(esw._post_token(client, {"grant_type": "refresh_token"}))
        assert err.value.status == statuses[-1]
    assert client.session.calls == expect_calls


@pytest.mark.ui
class TestOrderWorkerResolution:
    _NPC = 60003760
    _STRUCT = 1044752365771

    @pytest.fixture(autouse=True)
    def _clean_cache(self):
        order_workers._station_name_cache.clear()
        yield
        order_workers._station_name_cache.clear()

    def test_local_sde_hit_cached_and_failed_not_cached(self, qapp, monkeypatch):
        w = OrderFetchWorker(34, 10000002)
        monkeypatch.setattr(
            "services.name_resolver.resolve_stations_by_ids", lambda ids: {self._NPC: ("Jita 4-4", "Jita")}
        )
        called = []

        async def _spy(self, client, ids):
            called.append(ids)

        monkeypatch.setattr(OrderFetchWorker, "_resolve_names_remote", _spy)
        asyncio.run(w._resolve_names([self._NPC]))
        assert order_workers._station_name_cache[self._NPC] == "Jita 4-4"
        assert called == []

        # 已缓存不重复查
        calls = []
        monkeypatch.setattr("services.name_resolver.resolve_stations_by_ids", lambda ids: calls.append(set(ids)) or {})
        asyncio.run(w._resolve_names([self._NPC]))
        assert calls == []

        # 解析失败绝不写缓存
        async def _no_remote(self, client, ids):
            return None

        monkeypatch.setattr(OrderFetchWorker, "_resolve_names_remote", _no_remote)
        asyncio.run(w._resolve_names([self._STRUCT]))
        assert self._STRUCT not in order_workers._station_name_cache

    def test_order_book_takes_ten_best_per_side(self, qapp, monkeypatch):
        buys = [{"order_id": i, "price": float(i), "volume_remain": 1, "location_id": self._NPC} for i in range(1, 16)]
        sells = [{**o, "order_id": 100 + int(o["order_id"])} for o in buys]

        async def _fake_fetch_state(self, url):
            return (200, buys if "order_type=buy" in url else sells, {})

        async def _no_remote(self, client, ids):
            return None

        monkeypatch.setattr("services.client.APIClient.fetch_state", _fake_fetch_state)
        monkeypatch.setattr("services.name_resolver.resolve_stations_by_ids", lambda ids: {})
        monkeypatch.setattr(OrderFetchWorker, "_resolve_names_remote", _no_remote)
        got_buy, got_sell = asyncio.run(OrderFetchWorker(34, 10000002)._fetch())
        assert len(got_buy) == len(got_sell) == order_workers._ORDER_BOOK_ROWS == 10
        assert [o["order_id"] for o in got_buy] == list(range(15, 5, -1))
        assert [o["order_id"] for o in got_sell] == list(range(101, 111))


# ════════════════════════════════════════════════════════════════
#  3. SDE 缓存与加载器（sde_cache / sde_loader / region）
# ════════════════════════════════════════════════════════════════


def _mini_universe_zip() -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "universe/eve/10000001/1000000001/30000142/solarsystem.yaml",
            "solarSystemID: 30000142\nsecurity: 0.9\nconstellationID: 1000000001\nregionID: 10000001\n"
            "stargates:\n  50000101:\n    destination: 30000143\n  50000102:\n    destination: 30000150\n",
        )
        zf.writestr("universe/eve/10000001/1000000001/region.yaml", "regionID: 10000001\n")
        zf.writestr("universe/eve/10000001/1000000001/constellation.yaml", "constellationID: 1000000001\n")
        zf.writestr(
            "bsd/invNames.yaml",
            "- itemID: 10000001\n  itemName: The Forge\n- itemID: 1000000001\n  itemName: Perimeter\n- itemID: 30000142\n  itemName: Jita\n",
        )
    buf.seek(0)
    return buf


def _mini_geo_zip(tmp_path) -> str:
    path = tmp_path / "sde_mini.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("universe/eve/10000002/region.yaml", yaml.safe_dump({"regionID": 10000002}))
        zf.writestr("universe/eve/10000002/20000020/constellation.yaml", yaml.safe_dump({"constellationID": 20000020}))
        zf.writestr("universe/eve/10000002/20000020/Jita/solarsystem.yaml", yaml.safe_dump({"solarSystemID": 30000142}))
        zf.writestr("universe/eve/10000003/region.yaml", yaml.safe_dump({"regionID": 10000003}))
        zf.writestr("universe/eve/10000003/20000021/constellation.yaml", yaml.safe_dump({"constellationID": 20000021}))
        zf.writestr(
            "universe/eve/10000003/20000021/OldManStar/solarsystem.yaml", yaml.safe_dump({"solarSystemID": 30000001})
        )
        zf.writestr("universe/eve/10000004/region.yaml", yaml.safe_dump({"regionID": 10000004}))
        zf.writestr(
            "universe/eve/10000004/20000022/Mystery/solarsystem.yaml", yaml.safe_dump({"solarSystemID": 30000999})
        )
        zf.writestr("universe/abyssal/12000001/region.yaml", yaml.safe_dump({"regionID": 12000001}))
        zf.writestr(
            "universe/abyssal/12000001/22000001/constellation.yaml", yaml.safe_dump({"constellationID": 22000001})
        )
        zf.writestr(
            "universe/abyssal/12000001/22000001/32000001/solarsystem.yaml", yaml.safe_dump({"solarSystemID": 32000001})
        )
        zf.writestr("universe/landmarks/landmarks.yaml", yaml.safe_dump({"1": {"x": 1}}))
    return str(path)


class TestSdeCache:
    def test_yaml_memory_and_disk_cache(self, tmp_path, monkeypatch):
        (tmp_path / "test.yaml").write_text("key: value", encoding="utf-8")
        monkeypatch.setattr("services.importers.sde_cache.cache_path", lambda name: str(tmp_path / name))
        monkeypatch.setattr("services.importers.sde_cache._DISK_CACHE_SIZE_THRESHOLD", 0)
        clear_yaml_cache()
        assert load_yaml("nonexistent.yaml") == {}

        calls = {"n": 0}
        real_load = yaml.load

        def counting_load(stream, Loader=None):
            calls["n"] += 1
            return real_load(stream, Loader=Loader)

        with patch("services.importers.sde_cache.yaml.load", side_effect=counting_load):
            first = load_yaml("test.yaml")
            second = load_yaml("test.yaml")
            assert first is second and calls["n"] == 1
            assert (tmp_path / "test.json").exists()
            clear_yaml_cache()
            third = load_yaml("test.yaml")
            assert third == first and calls["n"] == 1  # 命中 json 缓存
            future = time.time() + 10
            os.utime(tmp_path / "test.yaml", (future, future))
            clear_yaml_cache()
            load_yaml("test.yaml")
            assert calls["n"] == 2  # mtime 更新后重解析
        clear_yaml_cache()

    def test_universe_parsing_and_self_heal(self, tmp_path, monkeypatch):
        zip_path = tmp_path / "mini_sde.zip"
        zip_path.write_bytes(_mini_universe_zip().getvalue())
        name_map = sde_cache._build_name_map(str(zip_path))
        assert name_map[30000142] == "Jita"

        regions, consts, systems, stargates = sde_cache._parse_universe_chunk(
            [
                "universe/eve/10000001/1000000001/region.yaml",
                "universe/eve/10000001/1000000001/constellation.yaml",
                "universe/eve/10000001/1000000001/30000142/solarsystem.yaml",
            ],
            str(zip_path),
            name_map,
        )
        assert regions[0]["region_name"] == "The Forge"
        assert consts[0]["constellation_name"] == "Perimeter"
        assert systems[0]["solar_system_name"] == "Jita" and systems[0]["security"] == 0.9
        assert sorted(g["destination_system_id"] for g in stargates) == [30000143, 30000150]

        assert _universe_cache_has_names([{"solar_system_name": ""}, {"solar_system_name": None}]) is False
        assert _universe_cache_has_names([{"solar_system_name": ""}, {"solar_system_name": "Jita"}]) is True

        cache_file = tmp_path / "universe_data.json"
        cache_file.write_text(
            json.dumps(
                {
                    "regions": [],
                    "constellations": [],
                    "systems": [{"solar_system_id": 30000142, "solar_system_name": ""}],
                    "stargates": [],
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr("services.importers.sde_cache.UNIVERSE_CACHE_PATH", str(cache_file))
        monkeypatch.setattr("services.importers.sde_cache.SDE_ZIP_PATH", str(zip_path))
        monkeypatch.setattr("services.importers.sde_cache.ensure_sde_cache", AsyncMock(return_value=None))
        _, _, systems_healed, _ = asyncio.run(ensure_universe_cache())
        assert [s for s in systems_healed if s["solar_system_id"] == 30000142][0]["solar_system_name"] == "Jita"

    def test_manifest_and_source_selection(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sde_cache, "CACHE_DIR", str(tmp_path))
        monkeypatch.setattr(sde_cache, "cache_path", lambda name: str(tmp_path / name))
        monkeypatch.setattr(sde_cache, "MANIFEST_PATH", str(tmp_path / "manifest.json"))
        zip_path = tmp_path / "sde.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            for fname in sde_cache.YAML_FILES:
                zf.writestr(f"fsd/{sde_cache.ZIP_LOOKUP.get(fname, fname)}", "key: value")
        monkeypatch.setattr(sde_cache, "SDE_ZIP_PATH", str(zip_path))

        for fname in sde_cache.YAML_FILES:
            (tmp_path / fname).write_text("key: value", encoding="utf-8")
        assert sde_cache._all_cached() is False
        assert sde_cache._backfill_manifest_from_zip() is True and sde_cache._all_cached() is True

        (tmp_path / sorted(sde_cache.YAML_FILES)[0]).write_text("", encoding="utf-8")
        assert sde_cache._all_cached() is False

        assert sde_cache.cached_sde_build() is None or isinstance(sde_cache.cached_sde_build(), int)
        sde_cache._write_manifest(build=3607705)
        assert sde_cache.cached_sde_build() == 3607705
        assert sde_cache.is_sde_stale(3607706, 3607705) is True
        assert sde_cache.is_sde_stale(3607705, 3607705) is False
        assert sde_cache.is_sde_stale(None, None) is False

        monkeypatch.setenv(sde_cache.SDE_SOURCE_ENV, "static-data")
        assert sde_cache._all_cached() is False  # 换源后旧缓存失效
        assert sde_cache.sde_source() == "static-data"
        monkeypatch.setenv(sde_cache.SDE_SOURCE_ENV, "bogus")
        assert sde_cache.sde_source() == "legacy"

    def test_flat_name_map_and_zip_layout(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("types.yaml", "1: {}\n")
            zf.writestr("npcStations.yaml", "1: {}\n")
            zf.writestr("mapRegions.yaml", "10000001:\n  name:\n    en: Derelik\n    zh: 德勒里克\n")
            zf.writestr("mapConstellations.yaml", "20000001:\n  name:\n    en: San Matar\n")
            zf.writestr(
                "mapSolarSystems.yaml",
                "30000001:\n  regionID: 10000001\n  constellationID: 20000001\n  securityStatus: 0.9\n  name:\n    en: Tanoo\n",
            )
        buf.seek(0)
        with zipfile.ZipFile(buf) as zf:
            assert sde_cache._zip_layout_source(zf) == "static-data"
            assert sde_cache._zip_member_name(zf, "typeIDs.yaml", "static-data") == "types.yaml"
            assert sde_cache._zip_member_name(zf, "staStations.yaml", "static-data") == "npcStations.yaml"
            mapping = sde_cache._flat_name_map(zf)
            systems = sde_cache._flat_zip_systems(zf)
        assert (mapping[10000001], mapping[20000001], mapping[30000001]) == ("Derelik", "San Matar", "Tanoo")
        assert systems[0]["solar_system_id"] == 30000001 and systems[0]["region_id"] == 10000001


class TestSdeLoaderAndRegion:
    @pytest.mark.asyncio
    async def test_write_meta_groups_and_station_name_protection(self, tmp_path):
        db_path = str(tmp_path / "reference.db")
        async with aiosqlite.connect(db_path) as db:
            await db.execute(
                "CREATE TABLE item (type_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT, meta_group_id INTEGER)"
            )
            for tid in (12345, 12346, 12347):
                await db.execute("INSERT INTO item (type_id, en_name) VALUES (?, ?)", (tid, f"Item_{tid}"))
            await db.commit()

        yaml_map = {
            "metaGroups.yaml": {
                "1": {"nameID": {"en": "Tech I", "zh": "科技 I"}},
                "2": {"nameID": {"en": "Tech II", "zh": "科技 II"}},
            },
            "typeIDs.yaml": {"12345": {"metaGroupID": 1}, "12346": {"metaGroupID": 2}, "12347": {}},
            "staStations.yaml": {
                60000004: {"solarSystemID": 30002780, "operationID": 26, "typeID": 1531, "ownerID": 1000002},
                60000005: {"solarSystemID": 30000142, "operationID": 26, "typeID": 1531, "ownerID": 1000003},
            },
            "stationServices.yaml": {1: {"serviceName": {"en": "Bounty"}}},
            "stationOperations.yaml": {26: {"name": {"en": "Caldari Navy", "zh": "加达里海军"}, "services": [1]}},
        }

        async def fake_load(name):
            return yaml_map.get(name, {})

        with (
            patch("services.importers.sde_loader.DATABASE_PATH", db_path),
            patch("services.importers.sde_loader.load_yaml_async", side_effect=fake_load),
        ):
            await init_sde_db()
            await write_meta_groups()
            await write_meta_groups()  # 已有数据时跳过
            conn = sqlite3.connect(db_path)
            conn.execute(
                "INSERT INTO station (station_id, station_name, solar_system_id) VALUES (60000004, '旧站名不要被清空', 30000142)"
            )
            conn.commit()
            conn.close()
            await sde_loader.write_stations()

        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT * FROM meta_group ORDER BY meta_group_id").fetchall() == [
            (1, "Tech I", "科技 I"),
            (2, "Tech II", "科技 II"),
        ]
        assert conn.execute("SELECT type_id, meta_group_id FROM item ORDER BY type_id").fetchall() == [
            (12345, 1),
            (12346, 2),
            (12347, None),
        ]
        kept = conn.execute(
            "SELECT station_name, solar_system_id, operation_id, station_type_id, corporation_id FROM station WHERE station_id = 60000004"
        ).fetchone()
        unnamed = conn.execute("SELECT station_name FROM station WHERE station_id = 60000005").fetchone()
        conn.close()
        assert kept == ("旧站名不要被清空", 30002780, 26, 1531, 1000002)
        assert unnamed == ("",)

    @pytest.mark.asyncio
    async def test_write_universe_repairs_empty_and_skips_present(self, tmp_path):
        db_path = str(tmp_path / "ref_u.db")
        async with aiosqlite.connect(db_path) as db:
            await db.execute(
                "CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, region_id INTEGER, constellation_id INTEGER, security REAL)"
            )
            await db.execute("INSERT INTO solar_system (solar_system_id, solar_system_name) VALUES (30000142, '')")
            await db.commit()

        fake = (
            [],
            [],
            [
                {
                    "solar_system_id": 30000142,
                    "solar_system_name": "Jita",
                    "region_id": 10000002,
                    "constellation_id": 20000020,
                    "security": 0.9,
                }
            ],
            [],
        )
        with (
            patch("services.importers.sde_loader.DATABASE_PATH", db_path),
            patch("services.importers.sde_loader.ensure_universe_cache", new=AsyncMock(return_value=fake)) as m,
        ):
            await write_universe()
            await write_universe()  # 第二次已有名字 → 跳过
        assert m.await_count == 1
        conn = sqlite3.connect(db_path)
        assert (
            conn.execute("SELECT solar_system_name FROM solar_system WHERE solar_system_id=30000142").fetchone()[0]
            == "Jita"
        )
        conn.close()

    def test_load_universe_geo_and_idempotent_backfill(self, tmp_path):
        zip_path = _mini_geo_zip(tmp_path)
        geo = sde_cache.load_universe_geo(zip_path, {"Jita": 30000142, "Old Man Star": 30000001})
        assert geo[30000142] == (10000002, 20000020)
        assert geo[30000001] == (10000003, 20000021)
        assert geo[30000999] == (10000004, None)
        assert geo[32000001] == (12000001, 22000001)

        conn = sqlite3.connect(":memory:")
        conn.execute(
            "CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, region_id INTEGER, constellation_id INTEGER, security REAL)"
        )
        conn.executemany(
            "INSERT INTO solar_system VALUES (?, ?, ?, ?, 0.0)",
            [
                (30000142, "Jita", None, None),
                (30000001, "Old Man Star", None, None),
                (30000200, "Filled", 10000002, 20000020),
                (999999, "Unknown", None, None),
            ],
        )

        def existing():
            return [
                (int(r[0]), r[1], r[2])
                for r in conn.execute("SELECT solar_system_id, region_id, constellation_id FROM solar_system")
            ]

        rows = sde_loader._region_backfill_rows(existing(), geo)
        assert len(rows) == 2
        conn.executemany(sde_loader._SYSTEM_GEO_UPDATE_SQL, rows)
        got = {
            int(r[0]): (r[1], r[2])
            for r in conn.execute("SELECT solar_system_id, region_id, constellation_id FROM solar_system")
        }
        assert got == {
            30000142: (10000002, 20000020),
            30000001: (10000003, 20000021),
            30000200: (10000002, 20000020),
            999999: (None, None),
        }
        assert sde_loader._region_backfill_rows(existing(), geo) == []

    @pytest.mark.asyncio
    async def test_region_zh_column_helper_idempotent(self):
        async with aiosqlite.connect(":memory:") as db:
            await db.execute("CREATE TABLE region (region_id INTEGER PRIMARY KEY, region_name TEXT)")
            assert await sde_loader._ensure_region_zh_column(db) is True
            cols = {r[1] for r in await (await db.execute("PRAGMA table_info(region)")).fetchall()}
            assert "zh_name" in cols
            assert await sde_loader._ensure_region_zh_column(db) is False


# ════════════════════════════════════════════════════════════════
#  4. 采集器与价格历史（Items / Blueprints / Industry / Contracts / Prices / History）
# ════════════════════════════════════════════════════════════════


class TestItemsAndBlueprintsAndIndustry:
    @pytest.mark.asyncio
    async def test_items_init_write_and_market_tree(self, tmp_path):
        db_path = str(tmp_path / "items.db")
        yaml_map = {
            "typeIDs.yaml": {
                "16": {"name": {"en": "Old"}, "groupID": 100, "volume": 1.0},
                "12345": {
                    "name": {"en": "Tritanium", "zh": "三钛合金"},
                    "groupID": 100,
                    "volume": 0.5,
                    "marketGroupID": 200,
                    "iconID": 42,
                },
            },
            "groupIDs.yaml": {"100": {"name": {"en": "Mineral", "zh": "矿物"}}},
            "marketGroups.yaml": {
                "100": {"nameID": {"en": "Raw", "zh": "原料"}, "parentGroupID": None, "iconID": 10},
                "200": {
                    "name": {"en": "Raw Materials", "zh": "原材料"},
                    "nameID": {"en": "Raw Materials", "zh": "原材料"},
                    "parentGroupID": 100,
                    "iconID": 11,
                },
            },
        }

        async def fake_load(name):
            return yaml_map[name]

        with (
            patch("services.importers.getitems.DATABASE_PATH", db_path),
            patch("services.importers.getitems.load_yaml_async", side_effect=fake_load),
        ):
            await init_items_db()
            await init_items_db()
            await write_items()
            await write_market_tree()

        conn = sqlite3.connect(db_path)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(item)").fetchall()]
        assert cols == [
            "type_id",
            "en_name",
            "zh_name",
            "group_id",
            "en_group_name",
            "zh_group_name",
            "market_group_id",
            "en_market_group_name",
            "zh_market_group_name",
            "volume",
            "iconID",
            "meta_group_id",
            "category_id",
            "portion_size",
        ]
        assert conn.execute("SELECT type_id FROM item").fetchall() == [(12345,)]
        row = conn.execute(
            "SELECT en_name, zh_name, en_group_name, en_market_group_name, volume, iconID FROM item WHERE type_id=12345"
        ).fetchone()
        assert row == ("Tritanium", "三钛合金", "Mineral", "Raw Materials", 0.5, 42)
        assert conn.execute("SELECT * FROM market_tree ORDER BY market_group_id").fetchall() == [
            (100, None, "Raw", "原料", 10),
            (200, 100, "Raw Materials", "原材料", 11),
        ]
        conn.close()

        assert _esi_name({"name": "Jita"}) == "Jita"
        assert _esi_name({"name": {"en": "Jita"}}) == ""
        assert _esi_name(None) == ""

    def test_parse_blueprint_activities(self):
        a, m, p, s = parse_activities(
            3001,
            {
                "maxProductionLimit": 10,
                "activities": {
                    "manufacturing": {
                        "time": 3600,
                        "materials": [{"typeID": 34, "quantity": 100}],
                        "products": [{"typeID": 587, "quantity": 1, "probability": 1.0}],
                        "skills": [{"typeID": 3380, "level": 1}],
                    }
                },
            },
        )
        assert a[0] == (3001, "manufacturing", 3600, 10)
        assert m[0] == (3001, "manufacturing", 34, 100, 10)
        assert p[0] == (3001, "manufacturing", 587, 1, 1.0)
        assert s[0] == (3001, "manufacturing", 3380, 1)

        inv_a, _, inv_p, inv_s = parse_activities(
            20414,
            {
                "maxProductionLimit": 1,
                "activities": {
                    "invention": {
                        "time": 14400,
                        "materials": [],
                        "products": [{"typeID": 20416, "quantity": 1, "probability": 0.2}],
                        "skills": [{"typeID": 3413, "level": 5}],
                    }
                },
            },
        )
        assert inv_a[0] == (20414, "invention", 14400, 1) and inv_p[0][4] == 0.2 and len(inv_s) == 1

        ca, cm, cp, cs = parse_activities(3001, {"maxProductionLimit": 30, "activities": {"copying": {"time": 24000}}})
        assert ca == [(3001, "copying", 24000, 30)] and cm == [] and cp == [] and cs == []
        assert parse_activities(5000, {"maxProductionLimit": 1})[0] == []

    def test_industry_freshness_and_facility_tax(self, tmp_path):
        assert industry_data_is_fresh(str(tmp_path / "none.db")) is False
        db_path = str(tmp_path / "ref.db")
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE other (id INTEGER)")
        conn.commit()
        conn.close()
        assert industry_data_is_fresh(db_path) is False

        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE industry_system_costs (solar_system_id INTEGER, activity TEXT, cost_index REAL, fetch_time TIMESTAMP, PRIMARY KEY (solar_system_id, activity))"
        )
        conn.commit()
        assert industry_data_is_fresh(db_path) is False
        recent = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("INSERT INTO industry_system_costs VALUES (1, 'manufacturing', 0.03, ?)", (recent,))
        conn.commit()
        assert industry_data_is_fresh(db_path, max_age_days=1) is True
        old = (datetime.now(UTC) - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE industry_system_costs SET fetch_time = ?", (old,))
        conn.commit()
        conn.close()
        assert industry_data_is_fresh(db_path, max_age_days=1) is False

        assert _facility_row({"facility_id": 1, "solar_system_id": 30000142, "type_id": 1928}, "2026-10-17")[5] is None
        assert (
            _facility_row({"facility_id": 2, "solar_system_id": 30000142, "type_id": 1928, "tax": 0.02}, "2026-10-17")[
                5
            ]
            == 0.02
        )

    def test_icon_pending_groups_and_implants_and_rigs(self, tmp_path):
        (tmp_path / "100.png").touch()
        (tmp_path / "300.noicon").touch()
        names = {p.name for p in tmp_path.iterdir()}
        assert [
            (gid, miss) for gid, _tids, miss in _pending_groups({500: [100, 101], 600: [200], 700: [300]}, names)
        ] == [(500, 1), (600, 1)]

        # 植入体与改装件真实 SQLite + 解析
        db_path = str(tmp_path / "ref_imp_rig.db")
        conn = sqlite3.connect(db_path)
        conn.executescript(
            """
            CREATE TABLE item (type_id INTEGER PRIMARY KEY, en_name TEXT, en_group_name TEXT, group_id INTEGER);
            INSERT INTO item VALUES (48112, 'Implant A', 'Cyber Production', 1);
            INSERT INTO item VALUES (48116, 'Implant C', 'Cyber Resource Processing', 1);
            INSERT INTO item VALUES (48118, 'Implant D', 'Cyber Science', 1);
            INSERT INTO item VALUES (2001, 'Raven', 'Ship', 25);
            INSERT INTO item VALUES (43920, 'M Mat Rig', 'Rig', 1816);
            INSERT INTO item VALUES (999, 'Strong Box', 'Box', 1818);
            """
        )
        conn.commit()
        conn.close()

        init_implant_db(db_path)
        init_implant_db(db_path)
        assert get_industry_type_ids(db_path) == [48112, 48116, 48118]

        getrigdata.init_db(db_path)
        getrigdata.init_db(db_path)
        rig_ids = getrigdata.get_rig_type_ids(db_path)
        assert 43920 in rig_ids and 999 not in rig_ids

        client = MagicMock()
        client.fetch = AsyncMock(
            side_effect=[
                {"type_id": 48112, "dogma_attributes": [{"attribute_id": 164, "value": 3}], "dogma_effects": []},
                None,
                {
                    "dogma_attributes": [
                        {"attribute_id": 2594, "value": -2.0},
                        {"attribute_id": 2593, "value": -20.0},
                        {"attribute_id": 2595, "value": -10.0},
                    ]
                },
                None,
            ]
        )
        dogma = asyncio.run(fetch_type_dogma(client, 48112))
        assert dogma is not None and json.loads(dogma["dogma_attrs"]) == [{"attribute_id": 164, "value": 3}]
        assert asyncio.run(fetch_attribute_name(client, 999999)) == (999999, "unknown")
        assert asyncio.run(getrigdata.fetch_rig_bonuses(client, 43920)) == {
            "type_id": 43920,
            "mat_bonus": -2.0,
            "time_bonus": -20.0,
            "cost_bonus": -10.0,
            "sec_high_mult": 1.0,
            "sec_low_mult": 1.9,
            "sec_null_mult": 2.1,
        }
        assert asyncio.run(getrigdata.fetch_rig_bonuses(client, 43920)) is None


_MOCK_CONTRACT = {
    "contract_id": 100001,
    "type": "item_exchange",
    "title": "Test",
    "price": 5000000.0,
    "reward": 0.0,
    "collateral": 1000000.0,
    "volume": 5000.0,
    "days_to_complete": 7,
    "issuer_id": 90000001,
    "issuer_corporation_id": 98000001,
    "date_issued": "2026-06-01T12:00:00Z",
    "date_expired": "2026-07-01T12:00:00Z",
    "start_location_id": 60003760,
    "end_location_id": 60008494,
    "for_corporation": False,
}
_MOCK_ITEM = {
    "record_id": 1,
    "item_id": 1234567890,
    "type_id": 2001,
    "quantity": 100,
    "is_blueprint_copy": False,
    "is_included": True,
    "material_efficiency": 0,
    "time_efficiency": 0,
    "runs": 1,
}


class TestContractsAndPrices:
    @pytest.mark.asyncio
    async def test_contracts_schema_rebuild_relist_and_runs(self, tmp_path):
        db_path = str(tmp_path / "market_c.db")
        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE public_contracts (contract_id INTEGER PRIMARY KEY, region_id INTEGER, type TEXT, status TEXT NOT NULL, days_completed INTEGER, fetch_time TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO public_contracts VALUES (1, 10000002, 'item_exchange', '', 0, 'old')")
        conn.commit()
        conn.close()

        with patch("services.importers.getcontracts.DATABASE_PATH", db_path):
            await init_contracts_db()
            conn = sqlite3.connect(db_path)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(public_contracts)")}
            assert "buyout" in cols and "status" not in cols
            assert conn.execute("SELECT COUNT(*) FROM public_contracts").fetchone()[0] == 0
            conn.close()

            keep = {**_MOCK_CONTRACT, "contract_id": 1}
            gone = {**_MOCK_CONTRACT, "contract_id": 2, "type": "auction", "buyout": 9e9, "price": 9e9}
            courier = {**_MOCK_CONTRACT, "contract_id": 3, "type": "courier"}
            await save_contract_list(10000002, [keep, gone, courier], complete=True, fetch_time="T1")
            await save_items_batch({1: [{**_MOCK_ITEM, "is_blueprint_copy": True, "runs": 42}]}, "T1-items")
            # 不完整拉取保留旧数据
            assert await save_contract_list(10000002, [], complete=False, fetch_time="T2") == 0
            # 重拉保留已取物品
            await save_contract_list(10000002, [keep, gone, courier], complete=True, fetch_time="T2")

            assert list_contracts_needing_items(10000002, "item_exchange", limit=10) == []
            assert list_contracts_needing_items(10000002, "auction", limit=10) == [2]
            assert list_contracts_needing_items(10000002, "courier", limit=10) == []

        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT items_fetched_at FROM public_contracts WHERE contract_id=1").fetchone() == (
            "T1-items",
        )
        assert conn.execute("SELECT runs, item_id FROM contract_items WHERE contract_id=1").fetchone() == (
            42,
            1234567890,
        )
        conn.close()
        assert CONTRACT_TYPE_MAP["item_exchange"] == "物品交换"

    @pytest.mark.asyncio
    async def test_contract_issuer_names_fallback(self, tmp_path):
        db_path = str(tmp_path / "issuers.db")
        client = MagicMock()
        client.post = AsyncMock(side_effect=[None, [{"id": 11, "name": "张三", "category": "character"}], None])
        session = MagicMock()
        session.__aenter__ = AsyncMock(return_value=client)
        session.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("services.importers.getcontracts.DATABASE_PATH", db_path),
            patch("services.importers.getcontracts.APIClient", MagicMock(return_value=session)),
        ):
            await init_contracts_db()
            written = await _fetch_issuer_names_async([11, 12])

        assert written == 1
        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT name FROM contract_issuers WHERE issuer_id = 11").fetchone() == ("张三",)
        assert conn.execute("SELECT COUNT(*) FROM contract_issuers").fetchone() == (1,)
        conn.close()

    @pytest.mark.asyncio
    async def test_prices_aggregation_and_failed_region_protection(self, tmp_path):
        getprices._PAGE_CACHE.clear()
        buy_data = [
            {"type_id": 1001, "price": 4.5, "volume_remain": 100, "is_buy_order": True},
            {"type_id": 1001, "price": 5.0, "volume_remain": 200, "is_buy_order": True},
            {"type_id": 2002, "price": 10.0, "volume_remain": 50, "is_buy_order": True},
        ]
        sell_data = [
            {"type_id": 1001, "price": 7.0, "volume_remain": 150, "is_buy_order": False},
            {"type_id": 1001, "price": 6.0, "volume_remain": 300, "is_buy_order": False},
        ]
        client = MagicMock()
        with (
            patch(
                "services.importers.getprices.discover_pages",
                AsyncMock(return_value={"10000002_buy": 1, "10000002_sell": 1}),
            ),
            patch(
                "services.importers.getprices._fetch_order_pages_detailed",
                AsyncMock(side_effect=lambda c, r, ot, tp: (buy_data if ot == "buy" else sell_data, True)),
            ),
            patch("services.importers.getprices.APIClient") as mock_api,
        ):
            mock_api.return_value.__aenter__ = AsyncMock(return_value=client)
            mock_api.return_value.__aexit__ = AsyncMock(return_value=False)
            res = await getprices.fetch_orders(regions=[("Jita", 10000002)])
        assert res[10000002][1001] == {"buy_price": 5.0, "sell_price": 6.0, "buy_volume": 300, "sell_volume": 450}
        assert res[10000002][2002]["sell_price"] == 0.0

        # save_prices: 失败区域与空数据区域不删除旧数据
        db_path = str(tmp_path / "prices.db")
        with patch("services.importers.getprices.DATABASE_PATH", db_path):
            await getprices.init_db()
            conn = sqlite3.connect(db_path)
            conn.execute("INSERT INTO market_prices VALUES (1, 10000043, 9.0, 10.0, 9.5, 1, 1, 'old')")
            conn.commit()
            conn.close()
            baseline = {
                1: {"buy_price": 1.0, "sell_price": 2.0, "adjusted_price": 1.5, "buy_volume": 10, "sell_volume": 20}
            }
            cnt = await getprices.save_prices(
                baseline,
                {
                    10000002: {
                        1: {
                            "buy_price": 1.1,
                            "sell_price": 2.1,
                            "adjusted_price": 1.6,
                            "buy_volume": 11,
                            "sell_volume": 21,
                        }
                    }
                },
                region_ids=[10000002, 10000043],
            )
            assert cnt == 1
            assert await getprices.save_prices(baseline, {10000002: {}}, region_ids=[10000002]) == 0

        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT buy_price FROM market_prices WHERE region_id=10000043").fetchone() == (9.0,)
        assert conn.execute("SELECT buy_price FROM market_prices WHERE region_id=10000002").fetchone() == (1.1,)
        conn.close()

        order_prices = {10000002: {"a": {}}, 10000043: {"b": {}}}
        assert list(getprices._complete_regions_only(order_prices, {10000002})) == [10000002]


_REGION = 10000002
_PLEX = getprices.PLEX_TYPE_ID
_HIST_CANDIDATES = [1, 2, 3, 4, 5, 6, _PLEX]
_GOOD_ENTRY = [{"date": "2026-09-30", "average": 5.5, "highest": 6.0, "lowest": 5.0, "volume": 120, "order_count": 8}]


class _HistoryHarness:
    def __init__(self, fetched_rows=None, history=None, active_by_region=None):
        def _cursor(rows):
            cur = MagicMock()
            cur.fetchall = AsyncMock(return_value=list(rows))
            cur.close = AsyncMock()
            return cur

        async def _execute(sql, params=()):
            if "FROM market_prices" in sql:
                return _cursor([(t,) for t in (active_by_region or {}).get(int(params[0]), [])])
            return _cursor(fetched_rows or [])

        self.db = MagicMock(execute=AsyncMock(side_effect=_execute), executemany=AsyncMock(), commit=AsyncMock())
        self.cm = AsyncMock(__aenter__=AsyncMock(return_value=self.db), __aexit__=AsyncMock(return_value=False))
        self.fetch_history = AsyncMock(side_effect=history)
        client = MagicMock(
            limiter=MagicMock(acquire=AsyncMock()),
            semaphore=MagicMock(__aenter__=AsyncMock(), __aexit__=AsyncMock(return_value=False)),
            session=MagicMock(),
        )
        self.api = MagicMock()
        self.api.return_value.__aenter__ = AsyncMock(return_value=client)
        self.api.return_value.__aexit__ = AsyncMock(return_value=False)
        bp_cur = MagicMock(fetchall=MagicMock(return_value=[(5,), (6,)]))
        bp_conn = MagicMock(execute=MagicMock(return_value=bp_cur))
        self.container = MagicMock()
        self.container.blueprint_repo.get_all_product_ids = MagicMock(
            side_effect=lambda act: [1, 2, 3] if act == "manufacturing" else [4]
        )
        self.container.db.connect.return_value.__enter__.return_value = bp_conn
        self._stack = ExitStack()

    def __enter__(self):
        self._stack.enter_context(patch("services.importers.getprices.aiosqlite.connect", return_value=self.cm))
        self._stack.enter_context(patch("services.importers.getprices.APIClient", self.api))
        self._stack.enter_context(patch("services.importers.getprices.fetch_history", self.fetch_history))
        self._stack.enter_context(patch("services.importers.getprices.get_container", return_value=self.container))
        return self

    def __exit__(self, *exc):
        return self._stack.__exit__(*exc)


class TestHistoryImport:
    @pytest.mark.asyncio
    async def test_ttl_and_active_prefilter(self):
        now = datetime.now(UTC).isoformat()
        with _HistoryHarness(fetched_rows=[(t, now) for t in _HIST_CANDIDATES]) as h:
            assert (
                await getprices.fetch_and_save_histories(getprices.TRADE_REGIONS, use_everef=False, full_scan=True) == 0
            )
        h.fetch_history.assert_not_awaited()
        h.api.assert_not_called()

        stale = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        with _HistoryHarness(
            fetched_rows=[(2, stale)], history=lambda *a, **kw: None, active_by_region={_REGION: [1]}
        ) as h2:
            await getprices.fetch_and_save_histories([("Jita", _REGION)], use_everef=False, full_scan=True)
        assert {(c.args[1], c.args[0]) for c in h2.fetch_history.await_args_list} == {
            (_REGION, 1),
            (_REGION, 2),
            (getprices.PLEX_REGION_ID, _PLEX),
        }

    @pytest.mark.asyncio
    async def test_failure_isolation_trim_and_304(self):
        async def _hist(tid, region_id, session=None, **kw):
            if tid == 1:
                return _GOOD_ENTRY
            if tid == 2:
                return None
            raise TimeoutError("timeout")

        with _HistoryHarness(history=_hist) as h:
            written = await getprices.fetch_and_save_histories(
                getprices.TRADE_REGIONS, use_everef=False, full_scan=True
            )
        assert written == len(getprices.TRADE_REGIONS)
        deletes = [c for c in h.db.execute.await_args_list if c.args and "DELETE FROM price_history" in c.args[0]]
        assert len(deletes) == len(getprices.TRADE_REGIONS)

        stale = (datetime.now(UTC) - timedelta(days=3)).isoformat()
        with _HistoryHarness(
            fetched_rows=[(t, stale, '"etag-1"') for t in _HIST_CANDIDATES],
            history=AsyncMock(return_value=NOT_MODIFIED),
        ) as h3:
            assert await getprices.fetch_and_save_histories([("Jita", _REGION)], use_everef=False, full_scan=True) == 0
        assert h3.db.executemany.await_count == 0
        updates = [
            c for c in h3.db.execute.await_args_list if c.args and "UPDATE price_history SET fetched_at" in c.args[0]
        ]
        assert len(updates) == len(_HIST_CANDIDATES)

    @pytest.mark.asyncio
    async def test_global_price_snapshot_only_writes_anchor_types(self):
        with _HistoryHarness() as h:
            baseline = {t: {"buy_price": 10.0 + t, "adjusted_price": 1.0} for t in (44992, 34, 999999)}
            written = await getprices.save_global_price_snapshot(baseline, day="2026-10-05")
        rows = h.db.executemany.await_args.args[1]
        assert (
            written == len(rows) == 1 and rows[0][:2] == (44992, "2026-10-05") and rows[0][2] == pytest.approx(45002.0)
        )

        with _HistoryHarness() as h2:
            assert await getprices.save_global_price_snapshot({}) == 0
        h2.db.executemany.assert_not_awaited()


# ── Merged from test_phase0_importers_workers.py ──

@pytest.mark.asyncio
async def test_save_prices_merges_fields_and_preserves_adjusted_price(tmp_path, monkeypatch):
    db_path = str(tmp_path / "market.db")
    monkeypatch.setattr(getprices, "DATABASE_PATH", db_path)
    await getprices.init_db()

    baseline = {
        34: {
            "buy_price": 4.0,
            "sell_price": 5.0,
            "adjusted_price": 4.56,
            "buy_volume": 0,
            "sell_volume": 0,
        }
    }
    order_prices = {
        10000002: {
            34: {
                "buy_price": 4.2,
                "sell_price": 4.8,
                "buy_volume": 1000,
                "sell_volume": 2000,
            }
        }
    }
    written = await getprices.save_prices(baseline, order_prices, region_ids=[10000002], complete_regions={10000002})
    assert written == 1

    conn = sqlite3.connect(db_path)
    row = conn.execute(
        "SELECT buy_price, sell_price, adjusted_price FROM market_prices WHERE type_id = 34 AND region_id = 10000002"
    ).fetchone()
    conn.close()
    assert row == (4.2, 4.8, 4.56)


@pytest.mark.asyncio
async def test_fetch_orders_detailed_marks_incomplete_when_discover_pages_fails(tmp_path, monkeypatch):
    db_path = str(tmp_path / "market.db")
    monkeypatch.setattr(getprices, "DATABASE_PATH", db_path)
    await getprices.init_db()

    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, adjusted_price) VALUES (34, 10000002, 5.0, 6.0, 5.5)"
    )
    conn.commit()
    conn.close()

    client = MagicMock()
    client.fetch_raw = AsyncMock(return_value=[])
    with (
        patch("services.importers.getprices.APIClient") as mock_api,
        patch("services.importers.getprices.discover_pages", AsyncMock(return_value={})),
    ):
        mock_api.return_value.__aenter__ = AsyncMock(return_value=client)
        mock_api.return_value.__aexit__ = AsyncMock(return_value=False)
        order_prices, complete_regions = await getprices.fetch_orders_detailed([("Jita", 10000002)])

    assert 10000002 not in complete_regions
    await getprices.save_prices({}, order_prices, region_ids=[10000002], complete_regions=complete_regions)

    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT buy_price, sell_price FROM market_prices WHERE type_id = 34").fetchone()
    conn.close()
    assert row == (5.0, 6.0)


@pytest.mark.asyncio
async def test_fetch_contract_pages_uses_fetch_state_once_and_fails_cleanly():
    session = MagicMock()
    session.fetch_raw = AsyncMock()
    session.get_headers = AsyncMock()
    session.fetch_state = AsyncMock(return_value=(200, [{"contract_id": 1}], {"X-Pages": "1"}))

    contracts, complete = await getcontracts._fetch_contract_pages_detailed(session, 10000002)
    assert complete is True
    assert len(contracts) == 1
    assert session.fetch_state.await_count == 1
    session.fetch_raw.assert_not_awaited()
    session.get_headers.assert_not_awaited()

    session.fetch_state = AsyncMock(return_value=(503, None, {}))
    contracts_fail, complete_fail = await getcontracts._fetch_contract_pages_detailed(session, 10000002)
    assert contracts_fail == []
    assert complete_fail is False


def test_sde_cache_json_zip_validation_and_https_enforced(tmp_path, monkeypatch):
    monkeypatch.setenv(sde_cache.SDE_ZIP_URL_ENV, "http://insecure.example.com/sde.zip")
    with pytest.raises(ValueError, match="https://"):
        sde_cache._resolve_sde_zip_url_sync()

    monkeypatch.setattr(sde_cache, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(sde_cache, "_DISK_CACHE_SIZE_THRESHOLD", 0)
    sde_cache.clear_yaml_cache()

    yaml_file = tmp_path / "sample.yaml"
    yaml_file.write_text("34:\n  name: Tritanium\n", encoding="utf-8")
    loaded = sde_cache.load_yaml("sample.yaml")
    assert loaded[34]["name"] == "Tritanium"
    assert (tmp_path / "sample.json").exists()
    assert not (tmp_path / "sample.pkl").exists()

    sde_cache.clear_yaml_cache()
    loaded_from_json = sde_cache.load_yaml("sample.yaml")
    assert loaded_from_json == loaded

    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("blueprints.yaml", "A" * 200_000)

    monkeypatch.setattr(sde_cache, "_MAX_ZIP_COMPRESSION_RATIO", 5)
    with zipfile.ZipFile(bomb_zip, "r") as zf:
        with pytest.raises(ValueError, match="压缩比过高"):
            sde_cache.extract_zip_member_atomic(zf, "blueprints.yaml", str(tmp_path / "out.yaml"))

    monkeypatch.setattr(sde_cache, "_MAX_ZIP_COMPRESSION_RATIO", 10000)
    monkeypatch.setattr(getblueprints, "SDE_ZIP_PATH", str(bomb_zip))
    monkeypatch.setattr(getblueprints, "CACHE_FILE", str(tmp_path / "bp.yaml"))
    out_path = getblueprints._extract_blueprints_yaml()
    assert (tmp_path / "bp.yaml").exists()
    assert out_path == str(tmp_path / "bp.yaml")


@pytest.mark.asyncio
async def test_esi_token_encryption_and_refresh_lock_prevents_stale_delete(tmp_path, monkeypatch):
    db_path = tmp_path / "user.db"

    def conn_factory(_alias):
        return sqlite3.connect(str(db_path))

    class _FakeDb:
        def direct_connect(self, alias):
            c = conn_factory(alias)
            c.row_factory = sqlite3.Row
            return c

    monkeypatch.setattr("core.container.get_container", lambda: SimpleNamespace(db=_FakeDb()))

    esi_skill_worker.save_token_row(1001, "Tester", "ref_old", "acc_old", "2000-01-01T00:00:00Z")
    raw_conn = sqlite3.connect(str(db_path))
    stored = raw_conn.execute("SELECT refresh_token, access_token FROM esi_tokens WHERE character_id = 1001").fetchone()
    assert stored[0] != "ref_old" and stored[0].startswith(("dpapi:", "b64:"))
    assert stored[1] != "acc_old" and stored[1].startswith(("dpapi:", "b64:"))

    raw_conn.execute(
        "INSERT INTO esi_tokens (character_id, character_name, refresh_token, access_token, access_expires_at) "
        "VALUES (1002, 'Legacy', 'plain_ref', 'plain_acc', '2099-01-01T00:00:00Z')"
    )
    raw_conn.commit()
    raw_conn.close()

    legacy = esi_skill_worker.load_token_row("Legacy")
    assert legacy is not None
    assert legacy["refresh_token"] == "plain_ref"
    assert legacy["access_token"] == "plain_acc"

    async def fake_post_token(_client, data):
        if data["refresh_token"] == "ref_old":
            esi_skill_worker.save_token_row(1001, "Tester", "ref_new", "acc_new", "2099-01-01T00:00:00Z")
            raise esi_skill_worker._TokenError("invalid_grant", "stale token", 400)
        return {}

    worker = esi_skill_worker.EsiSkillImportWorker("Tester")
    with patch.object(esi_skill_worker, "_post_token", side_effect=fake_post_token):
        access, cid, _name = await worker._obtain_token(MagicMock(), "Tester", allow_browser=False)

    assert access == "acc_new"
    assert cid == 1001
    row_after = esi_skill_worker.load_token_row_by_id(1001)
    assert row_after is not None
    assert row_after["refresh_token"] == "ref_new"


def test_lifecycle_detach_rechecks_running_and_wait_detached_uses_wait(monkeypatch):
    lifecycle._DETACHED.clear()

    class _StoppedWorker:
        finished = SimpleNamespace(connect=lambda _cb: None)

        def setParent(self, _p):
            pass

        def isRunning(self):
            return False

    stopped_worker = _StoppedWorker()
    lifecycle._detach(stopped_worker)
    assert stopped_worker not in lifecycle._DETACHED

    waited = []
    running = True

    class _ActiveWorker:
        def wait(self, ms):
            waited.append(ms)
            nonlocal running
            running = False
            return True

        def isRunning(self):
            return running

    active = _ActiveWorker()
    lifecycle._DETACHED.add(active)
    monkeypatch.setattr(time, "sleep", lambda _s: pytest.fail("wait_detached 不应调用 time.sleep"))
    remaining = lifecycle.wait_detached(timeout_ms=500)
    assert remaining == 0
    assert waited and waited[0] > 0


def test_init_service_cancel_cross_thread_and_startup_worker_failure(monkeypatch):
    assert not hasattr(init_workers.InitServiceWorker, "retry")
    assert not hasattr(init_workers.InitServiceWorker, "retry_all_failed")

    service = InitService()
    results = []
    service.all_completed.connect(lambda ok, msg: results.append((ok, msg)))
    service.on_all_completed = lambda ok, msg: results.append((ok, msg))

    started = threading.Event()
    release = threading.Event()

    async def fake_step(_key):
        started.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        return True, "ok"

    def run_bg():
        with (
            patch.object(service, "_run_step", side_effect=fake_step),
            patch.object(service, "check_network", new=AsyncMock(return_value=True)),
            patch.object(service, "_prepare_ref_db_for_parallel", new=lambda: None),
        ):
            service.start(["schema"])

    t = threading.Thread(target=run_bg)
    t.start()
    assert started.wait(timeout=2.0)
    service.cancel()
    release.set()
    t.join(timeout=2.0)

    assert service.get_status()["schema"] == StepStatus.CANCELLED
    assert any(ok is False for ok, _msg in results)
    assert all(ok is False for ok, _msg in results)

    emitted = []
    sw = startup_worker.StartupCheckWorker()
    sw.finished_all.connect(lambda ready, missing: emitted.append((ready, missing)))
    monkeypatch.setattr(sw, "_run_migrations", lambda: (_ for _ in ()).throw(RuntimeError("db error")))
    sw.run()
    assert len(emitted) == 1
    assert emitted[0][0] is False
    assert emitted[0][1] == [s.key for s in STEPS]


@pytest.mark.asyncio
async def test_order_worker_failure_raises_and_shared_coroutine_holds_no_qthread():
    client = MagicMock()
    client.fetch_state = AsyncMock(return_value=(None, None, {}))

    worker = order_workers.OrderFetchWorker(34, 10000002)
    with pytest.raises(RuntimeError, match="订单拉取失败"):
        await worker._fetch_orders(client)

    captured_locals = []

    def fake_run_coroutine_threadsafe(coro, _loop):
        captured_locals.append(dict(coro.cr_frame.f_locals))
        coro.close()
        fut = MagicMock()
        fut.result.side_effect = RuntimeError("订单拉取失败（网络/限流），请稍后重试")
        return fut

    errors = []
    finished = []
    worker.error_signal.connect(lambda tid, msg: errors.append((tid, msg)))
    worker.finished_signal.connect(lambda tid, b, s: finished.append((tid, b, s)))

    with (
        patch.object(order_workers, "_shared_loop", return_value=MagicMock()),
        patch.object(order_workers.asyncio, "run_coroutine_threadsafe", side_effect=fake_run_coroutine_threadsafe),
    ):
        worker.run()

    assert len(errors) == 1
    assert finished == []
    assert len(captured_locals) == 1
    assert "self" not in captured_locals[0]
    assert not any(isinstance(v, order_workers.OrderFetchWorker) for v in captured_locals[0].values())


# ── Merged from test_phase1_client_importers.py (importers/prices/workers) ──

class TestGetItemsPhase1:
    def test_write_items_preserves_meta_and_resolves_int_mkt_group(self, tmp_path, monkeypatch):
        ref_db = tmp_path / "reference.db"
        monkeypatch.setattr(getitems, "DATABASE_PATH", str(ref_db))

        async def _fake_yaml(name: str):
            if name == "typeIDs.yaml":
                return {
                    34: {
                        "name": {"en": "Tritanium", "zh": "三钛合金"},
                        "groupID": 18,
                        "marketGroupID": 1857,
                        "volume": 0.01,
                    }
                }
            if name == "groupIDs.yaml":
                return {18: {"name": {"en": "Mineral", "zh": "矿物"}}}
            if name == "marketGroups.yaml":
                return {1857: {"name": {"en": "Minerals", "zh": "矿物"}, "iconID": 22}}
            return {}

        monkeypatch.setattr(getitems, "load_yaml_async", _fake_yaml)

        async def run():
            await getitems.initialize_database()
            conn = sqlite3.connect(ref_db)
            conn.execute("INSERT INTO item (type_id, en_name, meta_group_id, category_id) VALUES (34, '', 1, 4)")
            conn.commit()
            conn.close()

            await getitems.write_items()

            conn = sqlite3.connect(ref_db)
            row = conn.execute(
                "SELECT zh_name, iconID, meta_group_id, category_id FROM item WHERE type_id=34"
            ).fetchone()
            conn.close()
            assert row == ("三钛合金", 22, 1, 4)

        asyncio.run(run())

    def test_fill_missing_blueprint_names_chunks_and_attaches_safely(self, tmp_path, monkeypatch):
        ref_db = tmp_path / "reference.db"
        bp_db = tmp_path / "blueprint.db"
        monkeypatch.setattr(getitems, "DATABASE_PATH", str(ref_db))
        monkeypatch.setattr("core.paths.blueprint_db_path", lambda: str(bp_db))

        bp_ids = list(range(1000, 2100))
        bconn = sqlite3.connect(bp_db)
        bconn.execute("CREATE TABLE blueprint_activities (blueprint_type_id INTEGER)")
        bconn.executemany("INSERT INTO blueprint_activities VALUES (?)", [(i,) for i in bp_ids])
        bconn.commit()
        bconn.close()

        async def _fake_yaml(name: str):
            if name == "typeIDs.yaml":
                return {1000: {"name": {"en": "BP 1000", "zh": "蓝图 1000"}}}
            return {}

        monkeypatch.setattr(getitems, "load_yaml_async", _fake_yaml)

        async def run():
            await getitems.initialize_database()
            conn = sqlite3.connect(ref_db)
            conn.execute("INSERT INTO item (type_id, en_name, zh_name) VALUES (1000, '', '')")
            conn.commit()
            conn.close()

            await getitems.fill_missing_blueprint_names()

            conn = sqlite3.connect(ref_db)
            row = conn.execute("SELECT en_name, zh_name FROM item WHERE type_id=1000").fetchone()
            conn.close()
            assert row == ("BP 1000", "蓝图 1000")

        asyncio.run(run())


class TestPriceRefreshServicePhase1:
    def test_check_stale_type_ids_chunks_and_filters_region(self, tmp_path, monkeypatch):
        mkt_db = tmp_path / "market.db"
        monkeypatch.setattr(prs, "MKT_DB", str(mkt_db))

        conn = sqlite3.connect(mkt_db)
        conn.execute(
            """CREATE TABLE market_prices (
                type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL,
                adjusted_price REAL, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT
            )"""
        )
        conn.execute("INSERT INTO market_prices VALUES (1, 10000002, 1.0, 2.0, 0.0, 10, 10, datetime('now'))")
        conn.execute("INSERT INTO market_prices VALUES (2, 10000043, 1.0, 2.0, 0.0, 10, 10, datetime('now'))")
        conn.commit()
        conn.close()

        all_ids = set(range(1, 1205))
        stale_jita = asyncio.run(prs.check_stale_type_ids(all_ids))
        assert 1 not in stale_jita
        assert 2 in stale_jita
        assert len(stale_jita) == len(all_ids) - 1

        stale_amarr = asyncio.run(prs.check_stale_type_ids(all_ids, region_id=10000043))
        assert 2 not in stale_amarr
        assert 1 in stale_amarr


class TestWorkersAndLifecyclePhase1:
    def test_plan_price_refresh_worker_maps_failed_ids_deterministically(self, tmp_path, monkeypatch):
        mkt_db = tmp_path / "market.db"
        monkeypatch.setattr(prs, "MKT_DB", str(mkt_db))
        conn = sqlite3.connect(mkt_db)
        conn.execute(
            """CREATE TABLE market_prices (
                type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL,
                adjusted_price REAL, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT
            )"""
        )
        conn.commit()
        conn.close()

        class _FakeClient:
            def __init__(self, **_kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return None

            async def fetch_state(self, url: str):
                if "type_id=10" in url:
                    return None, None, {}
                return 200, [{"price": 100.0, "volume_remain": 5}], {}

        monkeypatch.setattr("services.client.APIClient", _FakeClient)
        worker = PlanPriceRefreshWorker({10, 200})
        saved = asyncio.run(worker._fetch_and_save())
        assert saved == 1
        assert worker._failed_count == 1

        conn = sqlite3.connect(mkt_db)
        rows = conn.execute("SELECT type_id FROM market_prices").fetchall()
        conn.close()
        assert rows == [(200,)]

    def test_lifecycle_deletes_detached_worker_and_cancels_consistently(self):
        class _FakeSignal:
            def __init__(self):
                self._callbacks = []

            def connect(self, cb):
                self._callbacks.append(cb)

            def emit(self):
                for cb in list(self._callbacks):
                    cb()

        class _FakeWorker:
            def __init__(self, running: bool = True, finish_on_wait: bool = False):
                self._running = running
                self._finish_on_wait = finish_on_wait
                self.cancelled = False
                self.interrupted = False
                self.deleted = False
                self.parent = object()
                self.finished = _FakeSignal()

            def isRunning(self):
                return self._running

            def cancel(self):
                self.cancelled = True

            def requestInterruption(self):
                self.interrupted = True

            def wait(self, _ms: int):
                if self._finish_on_wait:
                    self._running = False
                    return True
                return False

            def setParent(self, p):
                self.parent = p

            def deleteLater(self):
                self.deleted = True

        w1 = _FakeWorker(running=True, finish_on_wait=False)
        detach_worker(w1, cancel=True)
        assert w1.cancelled and w1.interrupted
        assert w1.parent is None
        assert w1 in _DETACHED

        w1._running = False
        w1.finished.emit()
        assert w1 not in _DETACHED
        assert w1.deleted

        w2 = _FakeWorker(running=True, finish_on_wait=False)
        drop_worker(w2, cancel=True, wait_ms=10)
        assert w2.cancelled and w2.interrupted
        assert w2 in _DETACHED
        w2._running = False
        assert wait_detached(timeout_ms=100) == 0
        assert w2.deleted
