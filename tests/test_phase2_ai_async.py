"""Phase 2 AiBridge 后台线程池异步 refresh()、版本号防过期覆盖与切页脏标记过滤的回归测试。"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from services import ai_chat_store, inventory_manager
from ui_qml.bridge import ai_bridge

pytestmark = pytest.mark.fast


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
    raise AssertionError("等待异步刷新超时")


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


def test_p01_async_refresh_runs_in_worker_pool_and_toggles_refreshing() -> None:
    app = _ensure_app()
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


def test_p01_refresh_seq_drops_stale_result() -> None:
    app = _ensure_app()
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


def test_p01_page_context_dirty_filtering() -> None:
    app = _ensure_app()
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
