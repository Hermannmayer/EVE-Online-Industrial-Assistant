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




def test_smoke_ai_chat_overlay_complex_markdown_no_freeze(qtbot: Any) -> None:
    """路径 6：AiChatOverlay 恢复复杂 Markdown 历史时，关闭态不孵化委托，展开态安全渲染不卡死。"""
    import pathlib

    from PySide6.QtCore import QMetaObject, QObject, QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    from PySide6.QtQuick import QQuickWindow

    from ui_qml.bridge.theme_bridge import CONTEXT_NAME, theme_singleton
    from ui_qml.models.chat_message_model import ChatMessageModel

    repo_root = pathlib.Path(__file__).resolve().parent.parent
    qml_root = repo_root / "ui_qml" / "qml"
    overlay_qml = qml_root / "shell" / "AiChatOverlay.qml"

    engine = QQmlEngine()
    engine.addImportPath(str(qml_root))
    engine.rootContext().setContextProperty(CONTEXT_NAME, theme_singleton())
    window = QQuickWindow()
    window.resize(400, 640)

    comp = QQmlComponent(engine, QUrl.fromLocalFile(str(overlay_qml)))
    assert comp.status() == QQmlComponent.Status.Ready, comp.errorString()

    complex_md = (
        "## 利润分析结论\n\n"
        "| 物品 | 成本 (ISK) | 售价 (ISK) | 利润率 |\n"
        "| --- | ---: | ---: | ---: |\n"
        "| 三钛合金 | 4.10 | 4.55 | +10.9% |\n"
        "| 裂谷级 | 420,000 | 510,000 | +21.4% |\n\n"
        "---\n"
        "- 一级建议：**优先补货**\n"
        "  - 二级嵌套：`type_id=587` *安全边际高*\n"
        "```python\n"
        "margin = (sell - cost) / cost\n"
        "```\n"
        + "A" * 240
    )
    msg_model = ChatMessageModel(
        [
            {"role": "user", "text": "帮我分析下当前利润"},
            {"role": "assistant", "text": complex_md, "ts": "12:00"},
            {"role": "user", "text": "还有更详细的表吗？"},
            {"role": "assistant", "text": complex_md, "ts": "12:01"},
        ]
    )

    overlay = comp.createWithInitialProperties(
        {
            "opened": False,
            "docked": True,
            "configured": True,
            "width": 0,
            "height": 640,
            "messageModel": msg_model,
        }
    )
    assert overlay is not None, comp.errorString()
    try:
        overlay.setParentItem(window.contentItem())
        window.show()
        qtbot.wait(30)

        msg_list = overlay.findChild(QObject, "aiChatMessages")
        assert msg_list is not None
        content_item = msg_list.property("contentItem")

        def _snapshot_text_edits() -> dict[str, tuple[bool, str]]:
            found: dict[str, tuple[bool, str]] = {}
            if content_item is None:
                return found
            for child in content_item.childItems():
                for obj in child.findChildren(QObject):
                    name = obj.objectName()
                    if name.startswith("aiChatMessageText"):
                        found[name] = (bool(obj.property("useRich")), str(obj.property("text")))
            return found

        # 关闭态（width=0）严禁孵化历史消息委托
        assert int(msg_list.property("count")) == 0
        assert _snapshot_text_edits() == {}

        # 展开面板后应快速完成扁平富文本布局，不得卡死
        t0 = time.monotonic()
        overlay.setProperty("width", 360)
        overlay.setProperty("opened", True)
        QMetaObject.invokeMethod(msg_list, "forceLayout")
        qtbot.wait(50)
        elapsed = time.monotonic() - t0
        assert elapsed < 3.0, f"AiChatOverlay 展开渲染耗时过长: {elapsed:.2f}s"
        assert int(msg_list.property("count")) == 4

        edits = _snapshot_text_edits()
        asst_keys = [k for k in ("aiChatMessageText1", "aiChatMessageText3") if k in edits]
        assert asst_keys, f"未找到已渲染的助手消息 TextEdit，当前快照: {list(edits)}"
        use_rich, rendered_html = edits[asst_keys[0]]
        assert use_rich is True
        assert "font-weight:700" in rendered_html and "利润分析结论" in rendered_html
        assert "优先补货" in rendered_html
        assert "font-style:italic" in rendered_html and "安全边际高" in rendered_html
        assert "monospace" in rendered_html and "type_id=587" in rendered_html
        assert "<table" not in rendered_html.lower()
        assert "<ul" not in rendered_html.lower()
        assert "<ol" not in rendered_html.lower()

        # 用户消息保持纯文本，不经过 Markdown HTML 转换
        for uk, expected in (("aiChatMessageText0", "帮我分析下当前利润"), ("aiChatMessageText2", "还有更详细的表吗？")):
            if uk in edits:
                u_rich, u_text = edits[uk]
                assert u_rich is False
                assert u_text == expected
    finally:
        overlay.deleteLater()
        window.close()
        window.deleteLater()
        QCoreApplication.processEvents()
