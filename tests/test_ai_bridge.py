"""AiBridge 异步刷新、流式输出、生成取消、滑动窗口裁剪、提案幂等与 QML 加载测试。"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QThreadPool, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtWidgets import QApplication

from services import ai_chat_store, ai_settings, inventory_manager, plan_service
from services.ai_client import AiResponse, AiUsage
from ui_qml.bridge import ai_bridge

pytestmark = pytest.mark.fast

REPO_ROOT = Path(__file__).resolve().parents[1]


def _wait_until(app: QApplication, predicate, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("等待异步操作超时")


def _sample_snapshot(tag: str) -> dict:
    return {
        "appraisal_summary": [{"label": "总价值", "value": tag}],
        "appraisal_rows": [{"category": tag, "count": 1, "total": 100.0, "share": 1.0}],
        "startable_rows": [{"product_type_id": 1, "name": tag, "runs": 2, "missing_count": 0, "material_count": 1}],
        "blueprint_summary": {"total": 3, "bpo": 2, "bpc": 1, "unused": 1},
        "investment_rows": [
            {
                "type_id": 1,
                "name": tag,
                "verdict": "hold",
                "label": "观望",
                "reason": "样本",
                "margin": 0.1,
                "order_ratio": 0.2,
            }
        ],
    }


@contextmanager
def _patched_bridge(compute_fn, hangars: list[dict]):
    with (
        patch.object(ai_chat_store, "load_messages", return_value=[]),
        patch.object(inventory_manager, "get_hangars", return_value=hangars),
        patch.object(ai_bridge, "_compute_panel_snapshot", side_effect=compute_fn),
    ):
        bridge = ai_bridge.AiBridge()
        try:
            yield bridge
        finally:
            bridge.shutdown()


def test_p01_async_refresh_runs_in_worker_pool_and_toggles_refreshing(qapp) -> None:
    app = qapp
    main_tid = threading.get_ident()
    worker_tids: list[int] = []

    def _fake_compute(hangar_id: int) -> dict:
        worker_tids.append(threading.get_ident())
        time.sleep(0.02)
        return _sample_snapshot(f"hangar-{hangar_id}")

    with _patched_bridge(_fake_compute, [{"id": 7, "name": "主基地"}]) as bridge:
        bridge.mark_dirty()
        bridge.refresh()
        assert bridge.refreshing is True
        _wait_until(app, lambda: not bridge.refreshing)
        QThreadPool.globalInstance().waitForDone(2000)

        assert worker_tids and worker_tids[0] != main_tid
        assert bridge._dirty is False
        assert bridge.appraisalRows[0]["category"] == "hangar-7"
        assert bridge.startableRows[0]["name"] == "hangar-7"
        assert bridge.blueprintSummary["total"] == 3
        assert bridge.investmentRows[0]["name"] == "hangar-7"


def test_p01_refresh_seq_drops_stale_result(qapp) -> None:
    app = qapp
    first_entered = threading.Event()
    release_first = threading.Event()

    def _fake_compute(hangar_id: int) -> dict:
        if hangar_id == 1:
            first_entered.set()
            release_first.wait(timeout=2.0)
            return _sample_snapshot("stale-v1")
        return _sample_snapshot("fresh-v2")

    hangars = [{"id": 1, "name": "旧机库"}, {"id": 2, "name": "新机库"}]
    with _patched_bridge(_fake_compute, hangars) as bridge:
        try:
            bridge.refresh()
            assert first_entered.wait(timeout=2.0)

            bridge.setHangarIndex(1)
            _wait_until(app, lambda: not bridge.refreshing and bridge.startableRows[0]["name"] == "fresh-v2")

            release_first.set()
            QThreadPool.globalInstance().waitForDone(2000)
            app.processEvents()

            assert bridge.startableRows[0]["name"] == "fresh-v2"
            assert bridge.appraisalRows[0]["category"] == "fresh-v2"
            assert bridge.investmentRows[0]["name"] == "fresh-v2"
        finally:
            release_first.set()


def test_p01_page_context_dirty_filtering(qapp) -> None:
    app = qapp
    computed: list[int] = []

    def _fake_compute(hangar_id: int) -> dict:
        computed.append(hangar_id)
        return _sample_snapshot(f"h-{hangar_id}")

    with _patched_bridge(_fake_compute, [{"id": 5, "name": "基地"}]) as bridge:
        bridge.setPageContext("industry", "工业制造")
        app.processEvents()
        assert computed == []

        bridge.mark_dirty()
        bridge.setPageContext("query", "物品查询")
        app.processEvents()
        assert computed == []
        assert bridge._dirty is True

        bridge.setPageContext("industry", "工业制造")
        _wait_until(app, lambda: not bridge.refreshing and len(computed) == 1)
        assert bridge._dirty is False


def test_trim_history_respects_context_window_budget() -> None:
    long_text = "矿石" * 500
    messages = [{"role": "user", "content": f"msg-{i}-{long_text}"} for i in range(6)]
    trimmed = ai_bridge._trim_history(messages, context_window=2000)
    assert 1 <= len(trimmed) < len(messages)
    assert trimmed[-1]["content"].startswith("msg-5-")

    single_over = [{"role": "user", "content": long_text * 5}]
    assert len(ai_bridge._trim_history(single_over, context_window=100)) == 1


def test_streaming_updates_pending_message_incrementally(qapp) -> None:
    app = qapp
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
                lambda: snapshots.append(str(bridge._messages[-1].get("text") or "")) if bridge._messages else None
            )
            bridge.send("测试流式")
            _wait_until(app, lambda: not bridge.busy)

            assert any(s == "第一段" for s in snapshots)
            assert bridge._messages[-1]["text"] == "第一段第二段"
            assert bridge._messages[-1]["reasoning"] == "先看库存"
        finally:
            bridge.shutdown()


def test_cancel_preserves_partial_output_and_marks_aborted(qapp) -> None:
    app = qapp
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
            _wait_until(app, lambda: bool(bridge._messages and bridge._messages[-1].get("text") == "部分输出"))
            bridge.cancel()
            _wait_until(app, lambda: not bridge.busy)

            last = bridge._messages[-1]
            assert last["role"] == "assistant"
            assert last["text"] == "部分输出"
            assert "已中止" in last["meta"]
        finally:
            bridge.shutdown()


def test_proposal_idempotency_and_dismiss(qapp) -> None:
    with (
        patch.object(ai_chat_store, "load_messages", return_value=[]),
        patch.object(ai_bridge, "_compute_panel_snapshot", return_value=_sample_snapshot("noop")),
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


def test_ai_chat_overlay_qml_compiles_ready(qapp) -> None:
    engine = QQmlEngine()
    engine.addImportPath(str((REPO_ROOT / "ui_qml" / "qml").resolve()))
    qml_path = (REPO_ROOT / "ui_qml" / "qml" / "shell" / "AiChatOverlay.qml").resolve()
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(qml_path)))
    assert component.status() == QQmlComponent.Status.Ready, [e.toString() for e in component.errors()]


def test_chat_stream_on_delta_callback_no_attribute_error(qapp) -> None:
    """回归 P0-1：真实 AiClient.chat_stream 的 on_delta(kind, piece) 回调不得抛 AttributeError。"""
    app = qapp
    cfg = ai_settings.AiConfig(base_url="https://api.deepseek.com/v1", api_key="sk-test")

    class _CallbackStreamClient:
        def __init__(self, _cfg: ai_settings.AiConfig) -> None:
            pass

        def chat_stream(self, _messages, *, on_delta=None, **_kwargs):
            if on_delta:
                on_delta("reasoning", "先查库存")
                on_delta("content", "你好，指挥官")
            return AiResponse(content="你好，指挥官", reasoning="先查库存", usage=AiUsage(10, 5))

    with (
        patch.object(ai_chat_store, "load_messages", return_value=[]),
        patch.object(ai_settings, "load_ai_config", return_value=cfg),
        patch.object(ai_bridge, "AiClient", _CallbackStreamClient),
    ):
        bridge = ai_bridge.AiBridge()
        try:
            bridge.send("你好")
            _wait_until(app, lambda: not bridge.busy)
            assert bridge._messages[-1]["text"] == "你好，指挥官"
            assert bridge._messages[-1]["reasoning"] == "先查库存"
            assert bridge._message_model.rowCount() == len(bridge._messages)
        finally:
            bridge.shutdown()


def test_context_pills_evidence_navigation_and_proposal_undo(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(tmp_path))
    bridge = ai_bridge.AiBridge()
    try:
        nav_events: list[str] = []
        bridge.navigateRequested.connect(lambda page, _meta: nav_events.append(page))
        bridge.openEvidence("plan.readiness")
        assert nav_events == ["industry"]

        bridge.askAboutEntity("item", "三钛合金", {"type_id": 34}, "")
        assert bridge.chatOpened is True
        assert len(bridge._context_pills) == 1
        assert bridge._context_pills[0]["label"] == "三钛合金"
        bridge.removeContextPill(0)
        assert bridge.contextPills == []

        bridge._last_proposal = {
            "proposal_id": "undo-prop-1",
            "kind": "build",
            "hangar_id": 1,
            "title": "能造什么",
            "items": [{"type_id": 587, "name": "裂谷级", "blueprint_type_id": 787, "runs": 2, "missing_count": 0}],
        }
        deleted: list[int] = []

        def _fake_delete_many(_self, pids):
            deleted.extend(pids)
            return len(pids)

        fake_repo = type("FakePlanRepo", (), {"delete_many": _fake_delete_many})()
        fake_container = type("FakeContainer", (), {"plan_repo": fake_repo})()
        with (
            patch("services.plan_service.insert_plans_batch", return_value=[101]),
            patch("core.container.get_container", return_value=fake_container),
        ):
            note = bridge.applyProposalWithOverrides([0], {"0": {"runs": 5}})
            assert "#101" in note
            assert bridge.canUndoProposal is True
            undo_note = bridge.undoLastProposal()
            assert "已撤销" in undo_note
            assert deleted == [101]
            assert bridge.canUndoProposal is False
    finally:
        bridge.shutdown()


def test_chat_ok_deduplicates_evidence_chips(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("EVE_ASSISTANT_APP_ROOT", str(tmp_path))
    bridge = ai_bridge.AiBridge()
    try:
        bridge._on_chat_ok(
            {
                "content": "盘点完成",
                "used_tools": [
                    "analytics.appraise",
                    "inventory.summary",
                    "inventory.summary",
                    "inventory.summary",
                    "analytics.investment",
                ],
                "prompt_tokens": 100,
                "completion_tokens": 50,
            }
        )
        assert bridge._messages[-1]["evidence"] == [
            "analytics.appraise",
            "inventory.summary",
            "analytics.investment",
        ]
        assert "调了 5 个工具" in bridge._messages[-1]["meta"]
    finally:
        bridge.shutdown()


def test_worker_reasoning_exhausted_triggers_wrapup_and_clear_fallback(qapp) -> None:
    from services.ai_client import AiResponse, AiUsage
    from services.ai_settings import AiConfig

    cfg = AiConfig(
        provider="deepseek",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-reasoner",
        api_key="sk-test",
        max_tokens=4000,
    )

    # 场景 1：推理耗尽后自动收束一次并拿到最终正文
    calls_1 = iter(
        [
            AiResponse(
                content="",
                tool_calls=[{"id": "call_1", "function": {"name": "inventory.summary", "arguments": "{}"}}],
                usage=AiUsage(prompt_tokens=100, completion_tokens=30),
                reasoning="先查库存",
            ),
            AiResponse(
                content="",
                tool_calls=[],
                usage=AiUsage(prompt_tokens=200, completion_tokens=3900, reasoning_tokens=3900),
                reasoning="很长的思考过程" * 20,
            ),
            AiResponse(
                content="这是自动收束后的精简结论。",
                tool_calls=[],
                usage=AiUsage(prompt_tokens=250, completion_tokens=80),
                reasoning="",
            ),
        ]
    )
    worker_1 = ai_bridge._ChatWorker(cfg, [{"role": "user", "text": "可以"}])
    ok_1: list[dict] = []
    worker_1.finished_ok.connect(ok_1.append)
    with (
        patch.object(ai_bridge._ChatWorker, "_call_model", side_effect=lambda *_a, **_kw: (next(calls_1), False)),
        patch("ui_qml.bridge.ai_bridge.call_tool", return_value={"ok": True, "summary": "共 10 项"}),
    ):
        worker_1.run()
    assert len(ok_1) == 1
    assert ok_1[0]["content"] == "这是自动收束后的精简结论。"

    # 场景 2：收束后仍为空时，明确提示思考过程占满 max_tokens 上限
    calls_2 = iter(
        [
            AiResponse(
                content="",
                tool_calls=[{"id": "call_2", "function": {"name": "inventory.summary", "arguments": "{}"}}],
                usage=AiUsage(prompt_tokens=100, completion_tokens=30),
                reasoning="先查库存",
            ),
            AiResponse(
                content="",
                tool_calls=[],
                usage=AiUsage(prompt_tokens=200, completion_tokens=3900, reasoning_tokens=3900),
                reasoning="很长的思考过程" * 20,
            ),
            AiResponse(
                content="",
                tool_calls=[],
                usage=AiUsage(prompt_tokens=250, completion_tokens=3900, reasoning_tokens=3900),
                reasoning="再次思考耗尽",
            ),
        ]
    )
    worker_2 = ai_bridge._ChatWorker(cfg, [{"role": "user", "text": "可以"}])
    ok_2: list[dict] = []
    worker_2.finished_ok.connect(ok_2.append)
    with (
        patch.object(ai_bridge._ChatWorker, "_call_model", side_effect=lambda *_a, **_kw: (next(calls_2), False)),
        patch("ui_qml.bridge.ai_bridge.call_tool", return_value={"ok": True, "summary": "共 10 项"}),
    ):
        worker_2.run()
    assert len(ok_2) == 1
    assert "max_tokens（4000）" in ok_2[0]["content"]
    assert "最大输出 Token" in ok_2[0]["content"]
def test_generate_ai_market_brief_does_not_destroy_running_thread(qtbot) -> None:
    """_AiBriefWorker 发射 finished_ok 后仍在 finally 清理数据库连接，桥侧必须延后到 finished 再 deleteLater。"""
    from ui_qml.bridge.ai_bridge import AiBridge

    bridge = AiBridge()
    try:
        with qtbot.waitSignal(bridge.aiBriefChanged, timeout=5000):
            bridge.generateAiMarketBrief("all")
        qtbot.waitUntil(lambda: not bridge.aiBriefBusy, timeout=5000)
        qtbot.waitUntil(lambda: not bridge._retiring_workers, timeout=5000)
        assert not bridge.aiBriefBusy
    finally:
        bridge.shutdown()
def test_ai_sidebar_auto_context_compaction_and_stale_tool_folding() -> None:
    """长对话触发自动摘要压缩，同轮多步旧 tool 返回自动折叠以显著降低 prompt token。"""
    from ui_qml.workers.ai_workers import (
        _compact_stale_tool_messages,
        _extractive_compact_summary,
        _history_signature,
    )

    older = [
        {"role": "user", "content": f"第 {i} 轮：请分析乌鸦级（type_id 638）在吉他市场的制造利润与原料走势。"}
        if i % 2 == 0
        else {"role": "assistant", "content": f"第 {i} 轮结论：乌鸦级现价 165M ISK，毛利 +8.2%，建议保持排产。" * 5}
        for i in range(12)
    ]
    summary = _extractive_compact_summary(older, max_chars=800)
    assert summary
    assert len(summary) <= 800
    assert "乌鸦级" in summary
    sig = _history_signature(older)
    assert sig[0] == 12

    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]},
        {"role": "tool", "tool_call_id": "1", "content": '{"rows": [' + ("12345," * 500) + ']}'},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "2"}]},
        {"role": "tool", "tool_call_id": "2", "content": '{"rows": [1, 2, 3]}'},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "3"}]},
        {"role": "tool", "tool_call_id": "3", "content": '{"latest": "keep full"}'},
    ]
    folded = _compact_stale_tool_messages(msgs, keep_tail_count=4)
    assert folded == 1
    assert '"_compacted": true' in msgs[3]["content"]
    assert msgs[7]["content"] == '{"latest": "keep full"}'


def test_ai_bridge_context_banner_manual_compact_and_reset(qtbot, monkeypatch) -> None:
    """按模型真实上下文窗口计算用量，支持一键手动压缩，清空或新开会话后重置。"""
    from services import ai_settings
    from ui_qml.bridge.ai_bridge import AiBridge

    monkeypatch.setattr(
        ai_settings,
        "load_ai_config",
        lambda: ai_settings.AiConfig(provider="gemini", model="gemini-2.5-pro", context_window=0),
    )
    bridge = AiBridge()
    try:
        # 1M 模型下普通 10 轮对话不应被误判为上下文耗尽
        bridge._messages = [
            {"role": "user" if i % 2 == 0 else "assistant", "text": f"第 {i} 轮分析乌鸦级利润与吉他的矿产价格波动。" * 8}
            for i in range(10)
        ]
        bridge.messagesChanged.emit()
        assert bridge.suggestNewSession is False
        assert "上下文" in bridge.contextTokensText
        assert "800K" in bridge.contextTokensText

        before_ratio = bridge.contextUsageRatio
        bridge.compactContext()
        assert bridge.contextCompacted is True
        assert bridge.suggestNewSession is True
        assert "已压缩" in bridge.contextTokensText
        assert bridge.contextUsageRatio <= before_ratio

        bridge.dismissContextBanner()
        assert bridge.suggestNewSession is False

        bridge.clearHistory()
        assert bridge.contextCompacted is False
        assert bridge.contextTokensText == ""
    finally:
        bridge.shutdown()


def test_auto_context_window_and_opencode_budget() -> None:
    """自动上下文窗口应遵循 /models 实测与 LiteLLM 规格表（1M/128K），按百分比计算预算与工具截断上限。"""
    from services import ai_providers, ai_settings
    from ui_qml.workers.ai_workers import (
        compact_trigger_tokens,
        effective_context_window,
        history_token_budget,
        tool_result_max_chars,
    )

    assert ai_providers.resolve_context_window("gemini", "gemini-2.5-pro") == 1_000_000
    assert ai_providers.resolve_context_window("deepseek", "deepseek-reasoner") == 128_000
    assert (
        ai_providers.resolve_context_window(
            "openrouter",
            "custom/my-1m-model",
            detected_map={"custom/my-1m-model": 1_048_576},
        )
        == 1_048_576
    )

    cfg_1m = ai_settings.AiConfig(provider="gemini", model="gemini-2.5-pro")
    ctx_1m = effective_context_window(cfg_1m)
    assert ctx_1m == 1_000_000
    assert history_token_budget(ctx_1m) == 800_000
    assert compact_trigger_tokens(ctx_1m) == 640_000
    assert tool_result_max_chars(ctx_1m) == 64_000

    cfg_128k = ai_settings.AiConfig(provider="deepseek", model="deepseek-chat")
    ctx_128k = effective_context_window(cfg_128k)
    assert ctx_128k == 128_000
    assert history_token_budget(ctx_128k) == 102_400
    assert tool_result_max_chars(ctx_128k) == 32_000


def test_brief_truncated_json_repair_and_reasoning_max_tokens() -> None:
    """截断的 AI 研判 JSON 应自动修复闭合，推理模型应获得 16384 输出上限。"""
    from services import ai_settings
    from services.ai_brief_service import _parse_llm_brief_json
    from ui_qml.workers.ai_workers import _non_chat_max_tokens

    truncated = (
        '{"summary":["乌鸦级毛利扩张，建议维持排产"],'
        '"cards":[{"category":"产线调仓","categoryToken":"ACCENT_CYAN","direction":"long",'
        '"typeId":638,"itemName":"乌鸦级","title":"乌鸦级扩产","reason":"成品强于原料",'
        '"evidence":"+8.2%","actionHint":"继续排产"},{"category":"低位建仓","title":"未写完被截断'
    )
    parsed = _parse_llm_brief_json(truncated, snapshot={"candidates": [{"typeId": 638, "name": "乌鸦级"}]})
    assert parsed is not None
    summary, cards = parsed
    assert summary == ["乌鸦级毛利扩张，建议维持排产"]
    assert len(cards) >= 1
    assert cards[0]["typeId"] == 638

    r_cfg = ai_settings.AiConfig(provider="gemini", model="gemini-2.5-pro", max_tokens=8192)
    assert _non_chat_max_tokens(r_cfg) >= 8192
    r_cfg_big = ai_settings.AiConfig(provider="deepseek", model="deepseek-reasoner", max_tokens=16384)
    assert _non_chat_max_tokens(r_cfg_big) == 16384


def test_delete_and_switch_empty_session_updates_ui_and_defers_qml(qtbot) -> None:
    """删除或切换至空会话时必须正常刷新会话列表，且 QML 关闭按钮必须异步延迟发出信号防 delegate UAF 闪退。"""
    from pathlib import Path

    from ui_qml.bridge.ai_bridge import AiBridge

    qml_src = Path("ui_qml/qml/shell/AiChatOverlay.qml").read_text(encoding="utf-8")
    assert "Qt.callLater(function() { root.deleteSessionRequested(sid) })" in qml_src
    assert "Qt.callLater(function() { root.switchSessionRequested(sid) })" in qml_src

    bridge = AiBridge()
    try:
        sid1 = bridge.newSession()
        sid2 = bridge.newSession()
        assert len(bridge.sessions) >= 2

        fired = []
        bridge.sessionsChanged.connect(lambda: fired.append("sessions"))
        bridge.switchSession(sid1)
        assert bridge.activeSessionId == sid1
        assert "sessions" in fired

        fired.clear()
        bridge.deleteSession(sid2)
        assert all(s["id"] != sid2 for s in bridge.sessions)
        assert "sessions" in fired
    finally:
        bridge.shutdown()
