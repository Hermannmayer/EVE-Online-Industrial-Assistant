"""Milestone 1 & 3: Qt 官方 QAbstractItemModelTester 模型契约测试 + TaskPoolSupervisor 世代号测试。"""

from __future__ import annotations

import time
from typing import Any

from PySide6.QtCore import QAbstractItemModel, QCoreApplication
from PySide6.QtTest import QAbstractItemModelTester

from ui_qml.models.all_items_models import AModel
from ui_qml.models.chat_message_model import ChatMessageModel
from ui_qml.models.compare_models import CompareTableModel
from ui_qml.models.contract_models import (
    AUCTION_VIEW,
    COURIER_VIEW,
    EXCHANGE_VIEW,
    ContractItemTableModel,
    ContractTableModel,
)
from ui_qml.models.dict_list_model import DictListModel
from ui_qml.models.estimate_models import EstimateTableModel
from ui_qml.models.industry_models import PlanTableModel
from ui_qml.models.inventory_helpers import BlueprintTableModel, InvTableModel
from ui_qml.models.trade_rank_model import TradeRankQmlModel
from ui_qml.models.watchlist_models import WatchlistTableModel
from ui_qml.workers.managed_worker import CancelToken, TaskPoolSupervisor


def _attach_tester(model: QAbstractItemModel) -> QAbstractItemModelTester:
    return QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Warning)


def test_dict_list_model_contract_with_qt_tester(qapp: Any) -> None:
    """DictListModel 增删改查/增量 diff/清空全流程通过 QAbstractItemModelTester。"""
    model = DictListModel([{"id": "1", "name": "A"}, {"id": "2", "name": "B"}], role_fields=("id", "name"))
    tester = _attach_tester(model)
    assert model.rowCount() == 2

    model.append({"id": "3", "name": "C"})
    assert model.count == 3

    assert model.update_row(1, {"id": "2", "name": "B2"})
    assert model.get(1)["name"] == "B2"

    # key_field 相同顺序走增量 dataChanged
    model.set_items(
        [{"id": "1", "name": "A"}, {"id": "2", "name": "B3"}, {"id": "3", "name": "C"}],
        key_field="id",
    )
    assert model.get(1)["name"] == "B3"

    assert model.remove_row(0)
    assert model.count == 2

    model.clear()
    assert model.count == 0
    del tester


def test_chat_message_model_contract_with_qt_tester(qapp: Any) -> None:
    """ChatMessageModel 追加、流式增量更新、移除 pending、重置全流程通过 QAbstractItemModelTester。"""
    model = ChatMessageModel([{"role": "user", "text": "hi"}])
    tester = _attach_tester(model)
    model.append_message({"role": "assistant", "text": "", "pending": True})
    model.update_last_pending(reasoning_delta="thinking...", content_delta="hello")
    model.remove_pending()
    model.append_message({"role": "assistant", "text": "done", "pending": False})
    model.trim_head(1)
    model.reset_messages([{"role": "user", "text": "new"}])
    model.reset_messages([])
    assert model.rowCount() == 0
    del tester


def test_all_table_models_pass_qt_model_tester(qapp: Any) -> None:
    """全仓核心 QAbstractTableModel 实例化与空态/基本接口通过 QAbstractItemModelTester。"""
    models: list[QAbstractItemModel] = [
        AModel(),
        CompareTableModel(),
        ContractTableModel(AUCTION_VIEW),
        ContractTableModel(EXCHANGE_VIEW),
        ContractTableModel(COURIER_VIEW),
        ContractItemTableModel(),
        EstimateTableModel(),
        PlanTableModel([]),
        InvTableModel([]),
        BlueprintTableModel([]),
        TradeRankQmlModel(),
        WatchlistTableModel(),
    ]
    testers = [_attach_tester(m) for m in models]
    for m in models:
        assert m.rowCount() >= 0
        assert m.columnCount() >= 0
    del testers


def test_task_pool_supervisor_generation_cancellation(qapp: Any) -> None:
    """TaskPoolSupervisor：同槽位新提交自动取消旧任务并丢弃旧世代过期结果。"""
    sup = TaskPoolSupervisor()
    results: list[str] = []

    def _slow_old(token: CancelToken) -> str:
        for _ in range(20):
            if token.is_cancelled():
                return "cancelled"
            time.sleep(0.01)
        return "stale"

    def _fast_new(_token: CancelToken) -> str:
        return "fresh"

    sup.submit("search", _slow_old, on_result=results.append)
    sup.submit("search", _fast_new, on_result=results.append)

    deadline = time.monotonic() + 5.0
    while ("fresh" not in results or sup.active_slots()) and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)

    assert sup.wait_all(3000)
    QCoreApplication.processEvents()
    assert results == ["fresh"]
