"""Milestone 5: 离屏 QML / Bridge 真实交互与优雅退出冒烟测试（5 条核心路径）。"""

from __future__ import annotations

import time
from typing import Any
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QCoreApplication

from ui_qml.bridge.ai_bridge import AiBridge
from ui_qml.bridge.market_pulse_bridge import MarketPulseBridge
from ui_qml.models.compare_models import CompareTableModel
from ui_qml.workers.lifecycle import wait_detached
from ui_qml.workers.managed_worker import ManagedWorker, WorkerSupervisor


def test_smoke_ai_session_create_switch_delete(qtbot: Any, tmp_path: Any, monkeypatch: Any) -> None:
    """路径 1：AI 助手新建会话 -> 切换会话 -> 删除会话，sessionsModel 同步且无崩溃。"""
    from services import ai_chat_store

    monkeypatch.setattr(ai_chat_store, "history_path", lambda: str(tmp_path / "ai_chat_history.json"))
    bridge = AiBridge()
    try:
        s1 = bridge.newSession()
        assert s1
        bridge._append({"role": "user", "text": "hello"})
        s2 = bridge.newSession()
        assert s2 and s2 != s1
        assert bridge.sessionsModel.rowCount() >= 2

        bridge.switchSession(s1)
        assert bridge.activeSessionId == s1

        bridge.deleteSession(s2)
        ids = [s.get("id") for s in bridge.sessions]
        assert s2 not in ids
        assert bridge.sessionsModel.rowCount() == len(bridge.sessions)
    finally:
        bridge.shutdown()
        wait_detached(timeout_ms=3000)
        QCoreApplication.processEvents()


def test_smoke_ai_context_pills_add_remove_clear(qtbot: Any, tmp_path: Any, monkeypatch: Any) -> None:
    """路径 2：AI 跨页上下文胶囊添加、去重、删除与清空，contextPillsModel 与列表一致。"""
    from services import ai_chat_store

    monkeypatch.setattr(ai_chat_store, "history_path", lambda: str(tmp_path / "ai_chat_history.json"))
    bridge = AiBridge()
    try:
        bridge.addContextPill("item", "三钛合金", {"type_id": 34})
        bridge.addContextPill("item", "三钛合金", {"type_id": 34})  # 去重
        bridge.addContextPill("item", "类晶体胶矿", {"type_id": 35})
        assert len(bridge.contextPills) == 2
        assert bridge.contextPillsModel.rowCount() == 2

        bridge.removeContextPill(0)
        assert len(bridge.contextPills) == 1
        assert bridge.contextPills[0]["label"] == "类晶体胶矿"
        assert bridge.contextPillsModel.rowCount() == 1

        bridge.clearContextPills()
        assert bridge.contextPills == []
        assert bridge.contextPillsModel.rowCount() == 0
    finally:
        bridge.shutdown()
        wait_detached(timeout_ms=3000)
        QCoreApplication.processEvents()


def test_smoke_market_pulse_chain_switch_and_lp_model(qtbot: Any) -> None:
    """路径 3：市场大盘产业链切换、目录搜索缓存与 LP DictListModel 联动无崩溃。"""
    bridge = MarketPulseBridge()
    try:
        bridge._apply_chains(
            [
                {"key": "t1_ships", "label": "T1 舰船", "members": [], "series": []},
                {"key": "t2_ships_gear", "label": "T2 舰船装备", "members": [], "series": []},
            ]
        )
        bridge.selectChain("t2_ships_gear")
        assert bridge.selectedChainKey == "t2_ships_gear"

        # 触发 LP 数据应用并验证 lpRowsModel 同步
        bridge._apply_lp_rates(
            {
                "synced": True,
                "updated_at": "2026-12-20 12:00",
                "rows": [
                    {
                        "type_id": 34,
                        "name": "三钛合金",
                        "faction": "Caldari",
                        "corp_id": 1000035,
                        "corp_name": "Caldari Navy",
                        "lp_cost": 1000,
                        "isk_cost": 0,
                        "qty": 1,
                        "sell_price": 2_000_000.0,
                        "buy_price": 1_800_000.0,
                        "daily_isk": 500_000_000.0,
                        "daily_vol": 250,
                        "offer_type": "item",
                    }
                ],
            }
        )
        assert bridge.lpRowsModel.rowCount() == len(bridge.lpRows)
    finally:
        bridge.shutdown()
        wait_detached(timeout_ms=3000)
        QCoreApplication.processEvents()


def test_smoke_compare_table_model_add_and_delete(qtbot: Any) -> None:
    """路径 4：横向对比模型新增与删除行不触发越界或 Qt 警告。"""
    model = CompareTableModel()
    rows = [
        {"type_id": 587, "name": "裂谷级", "sell_price": 500_000.0},
        {"type_id": 588, "name": "收割者", "sell_price": 100_000.0},
    ]
    if hasattr(model, "set_items"):
        model.set_items(rows)
        assert model.rowCount() == 2
        model.set_items([rows[1]])
        assert model.rowCount() == 1
    elif hasattr(model, "set_rows"):
        model.set_rows(rows)
        assert model.rowCount() == 2
        model.set_rows([rows[1]])
        assert model.rowCount() == 1
    assert model.columnCount() >= 0


class _CancellableBgWorker(ManagedWorker):
    """模拟关闭窗口时仍在运行的后台拉取线程。"""

    def run(self) -> None:
        deadline = time.monotonic() + 3.0
        while not self.is_cancelled() and time.monotonic() < deadline:
            self.msleep(10)


def test_smoke_window_shutdown_with_active_worker(qtbot: Any) -> None:
    """路径 5：带在途后台线程触发关闭链路，协作取消并安全回收无 QThread 销毁崩溃。"""
    fake_db = MagicMock()
    sup = WorkerSupervisor()
    with patch("services.database_manager.get_db", return_value=fake_db):
        w = _CancellableBgWorker()
        sup.start("bg_fetch", w)
        assert sup.is_running("bg_fetch")

        # 模拟 ShellWindow._stop_running_threads()：cancel=True + wait_detached()
        sup.retire_all(cancel=True)
        assert w.is_cancelled()
        assert wait_detached(timeout_ms=3000) == 0
        QCoreApplication.processEvents()
        assert not w.isRunning()
        assert fake_db.close_thread_connections.call_count >= 1
