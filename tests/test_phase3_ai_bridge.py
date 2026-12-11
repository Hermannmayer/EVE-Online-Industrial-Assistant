"""Phase 3 AiBridge 流式输出、生成取消、滑动窗口裁剪、提案幂等与 QML 加载的回归测试。"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtWidgets import QApplication

from services import ai_chat_store, ai_settings, plan_service
from services.ai_client import AiResponse, AiUsage
from ui_qml.bridge import ai_bridge

pytestmark = pytest.mark.fast

REPO_ROOT = Path(__file__).resolve().parents[1]


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def _wait_until(app: QApplication, predicate, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("等待异步对话完成超时")


def test_trim_history_respects_context_window_budget() -> None:
    long_text = "矿石" * 500
    messages = [{"role": "user", "content": f"msg-{i}-{long_text}"} for i in range(6)]
    trimmed = ai_bridge._trim_history(messages, context_window=2000)
    assert 1 <= len(trimmed) < len(messages)
    assert trimmed[-1]["content"].startswith("msg-5-")

    single_over = [{"role": "user", "content": long_text * 5}]
    assert len(ai_bridge._trim_history(single_over, context_window=100)) == 1


def test_truncate_tool_result_produces_valid_json() -> None:
    big_payload = {
        "ok": True,
        "data": [{"type_id": i, "name": f"物料-{i}", "qty": i * 10} for i in range(500)],
    }
    truncated = ai_bridge._truncate_tool_result(big_payload, max_chars=600)
    assert len(truncated) <= 600
    parsed = json.loads(truncated)
    assert parsed["ok"] is True
    assert len(parsed["data"]) < 500


def test_streaming_updates_pending_message_incrementally() -> None:
    app = _ensure_app()
    cfg = ai_settings.AiConfig(base_url="https://api.deepseek.com/v1", api_key="sk-test")

    class _StreamClient:
        def __init__(self, _cfg: ai_settings.AiConfig) -> None:
            pass

        def chat_stream(self, _messages, **_kwargs):
            yield {"type": "reasoning", "delta": "先看库存"}
            time.sleep(0.02)
            yield {"type": "content", "delta": "第一段"}
            time.sleep(0.02)
            yield {"type": "content", "delta": "第二段"}
            yield {
                "type": "done",
                "response": AiResponse(
                    content="第一段第二段",
                    reasoning="先看库存",
                    usage=AiUsage(12, 8),
                ),
            }

    with (
        patch.object(ai_chat_store, "load_messages", return_value=[]),
        patch.object(ai_settings, "load_ai_config", return_value=cfg),
        patch.object(ai_bridge, "AiClient", _StreamClient),
    ):
        bridge = ai_bridge.AiBridge()
        try:
            snapshots: list[str] = []
            bridge.messagesChanged.connect(
                lambda: snapshots.append(str(bridge.messages[-1].get("text") or "")) if bridge.messages else None
            )
            bridge.send("测试流式")
            _wait_until(app, lambda: not bridge.busy)

            assert any(s == "第一段" for s in snapshots)
            assert bridge.messages[-1]["text"] == "第一段第二段"
            assert bridge.messages[-1]["reasoning"] == "先看库存"
        finally:
            bridge.shutdown()


def test_cancel_preserves_partial_output_and_marks_aborted() -> None:
    app = _ensure_app()
    cfg = ai_settings.AiConfig(base_url="https://api.deepseek.com/v1", api_key="sk-test")
    first_chunk_sent = threading.Event()

    class _CancellableClient:
        def __init__(self, _cfg: ai_settings.AiConfig) -> None:
            pass

        def chat_stream(self, _messages, *, cancel_event: threading.Event, **_kwargs):
            yield {"type": "content", "delta": "部分输出"}
            first_chunk_sent.set()
            for _ in range(100):
                if cancel_event.is_set():
                    return
                time.sleep(0.01)
            yield {"type": "content", "delta": "不应出现"}

    with (
        patch.object(ai_chat_store, "load_messages", return_value=[]),
        patch.object(ai_settings, "load_ai_config", return_value=cfg),
        patch.object(ai_bridge, "AiClient", _CancellableClient),
    ):
        bridge = ai_bridge.AiBridge()
        try:
            bridge.send("测试取消")
            assert first_chunk_sent.wait(timeout=2.0)
            _wait_until(app, lambda: bool(bridge.messages and bridge.messages[-1].get("text") == "部分输出"))
            bridge.cancel()
            _wait_until(app, lambda: not bridge.busy)

            last = bridge.messages[-1]
            assert last["role"] == "assistant"
            assert last["text"] == "部分输出"
            assert "已中止" in last["meta"]
        finally:
            bridge.shutdown()


def test_proposal_idempotency_and_dismiss() -> None:
    _ensure_app()
    with (
        patch.object(ai_chat_store, "load_messages", return_value=[]),
        patch.object(plan_service, "insert_plans_batch", return_value=[101]) as mock_insert,
    ):
        bridge = ai_bridge.AiBridge()
        try:
            bridge._last_proposal = {
                "kind": "build",
                "proposal_id": "prop-abc-123",
                "hangar_id": 1,
                "title": "能造什么",
                "summary": "1 种",
                "items": [{"type_id": 587, "name": "裂谷者级", "runs": 2, "missing_count": 0}],
            }
            first = bridge.applyProposal([0])
            second = bridge.applyProposal([0])

            assert "已新增 1 条计划" in first
            assert "勿重复提交" in second
            assert mock_insert.call_count == 1

            bridge.dismissProposal()
            assert bridge.lastProposal == {}
            assert bridge.proposalNote == ""
        finally:
            bridge.shutdown()


def test_ai_chat_overlay_qml_compiles_ready() -> None:
    _ensure_app()
    engine = QQmlEngine()
    engine.addImportPath(str((REPO_ROOT / "ui_qml" / "qml").resolve()))
    qml_path = (REPO_ROOT / "ui_qml" / "qml" / "shell" / "AiChatOverlay.qml").resolve()
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(qml_path)))
    assert component.status() == QQmlComponent.Status.Ready, [e.toString() for e in component.errors()]
