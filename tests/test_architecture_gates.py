"""架构门禁测试 & 三阶段重构核心回归测试。

覆盖：
1. 静态门禁：禁止生产代码裸继承 `QThread`（必须走 `ManagedWorker`）。
2. 静态门禁：禁止 QML 委托 `onClicked` 同步调用会销毁自身的列表删除/切换方法（必须 `Qt.callLater`）。
3. 静态门禁：核心 AI / 市场 / 生产链路禁止新增静默 `except Exception: pass/return/continue`。
4. 运行时测试：`ManagedWorker`（强制 `close_thread_connections`）、`WorkerSupervisor`（槽位退场）、
   `DictListModel`（O(N) 增量 diff 不触发 modelReset）、`ai_sessions`/`ai_proposals` 显式结果契约。
"""

from __future__ import annotations

import ast
import pathlib
import re
import time
from unittest.mock import MagicMock, patch

import pytest

from ui_qml.models.dict_list_model import DictListModel
from ui_qml.workers.managed_worker import ManagedWorker, WorkerSupervisor

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


# ── 1. 静态架构门禁 ──────────────────────────────────────────────────────


def test_no_raw_qthread_subclasses_in_production_code() -> None:
    """所有生产代码的后台线程必须继承 ManagedWorker（或其子类），禁止裸继承 QThread。"""
    offenders: list[str] = []
    for p in sorted(REPO_ROOT.rglob("*.py")):
        rel = p.relative_to(REPO_ROOT)
        if any(part in rel.parts for part in (".venv", ".git", "tests", "__pycache__", "build", "dist", "scripts")):
            continue
        if rel.as_posix() == "ui_qml/workers/managed_worker.py":
            continue
        src = p.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(src, filename=str(rel))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                bases = [ast.unparse(b) for b in node.bases]
                if any(b == "QThread" or b.endswith(".QThread") for b in bases):
                    offenders.append(f"{rel}:{node.lineno} class {node.name}({', '.join(bases)})")
    assert offenders == [], "发现裸继承 QThread 的生产线程类（请改为继承 ManagedWorker）:\n" + "\n".join(offenders)


def test_no_sync_delegate_self_destruction_in_qml() -> None:
    """已知会触发委托自毁的列表删除/切换信号在 QML onClicked 中必须使用 Qt.callLater。"""
    guarded_calls = (
        "deleteSessionRequested(",
        "switchSessionRequested(",
        "removeContextPillRequested(",
        "page.cmp.removeItem(",
    )
    offenders: list[str] = []
    qml_root = REPO_ROOT / "ui_qml" / "qml"
    for p in sorted(qml_root.rglob("*.qml")):
        rel = p.relative_to(REPO_ROOT)
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        for idx, line in enumerate(lines, start=1):
            for call in guarded_calls:
                if call not in line:
                    continue
                # 检查当前行及前 4 行（同一 onClicked 块内）是否包含 Qt.callLater
                window = "\n".join(lines[max(0, idx - 5) : idx])
                if re.search(r"\bonClicked\b", window) and "Qt.callLater" not in window:
                    offenders.append(f"{rel}:{idx}: {line.strip()}")
    assert offenders == [], "发现 QML 委托 onClicked 同步调用自毁删除/切换（请包 Qt.callLater）:\n" + "\n".join(
        offenders
    )


def test_no_silent_exception_swallows_in_core_pipelines() -> None:
    """全仓生产代码（core / services / ui_qml）禁止单行静默 `except Exception: pass/return/continue`。"""
    offenders: list[str] = []
    for top in ("core", "services", "ui_qml"):
        for p in sorted((REPO_ROOT / top).rglob("*.py")):
            rel_str = p.relative_to(REPO_ROOT).as_posix()
            src = p.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(src, filename=rel_str)
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler):
                    if node.type is None or (isinstance(node.type, ast.Name) and node.type.id == "Exception"):
                        if len(node.body) == 1 and isinstance(node.body[0], (ast.Pass, ast.Continue, ast.Return)):
                            offenders.append(f"{rel_str}:{node.lineno}")
    assert offenders == [], "全仓生产代码发现静默吞异常（请至少记录 log.debug(..., exc_info=True)）:\n" + "\n".join(
        offenders
    )


# ── 2. ManagedWorker & WorkerSupervisor 运行时测试 ───────────────────────


class _OkWorker(ManagedWorker):
    def __init__(self) -> None:
        super().__init__()
        self.ran = False

    def run(self) -> None:
        self.ran = True


class _BoomWorker(ManagedWorker):
    def run(self) -> None:
        raise RuntimeError("boom")


class _LoopWorker(ManagedWorker):
    def run(self) -> None:
        deadline = time.monotonic() + 2.0
        while not self.is_cancelled() and time.monotonic() < deadline:
            self.msleep(10)


def test_managed_worker_always_closes_thread_db_connections(qapp) -> None:
    fake_db = MagicMock()
    with patch("services.database_manager.get_db", return_value=fake_db):
        w = _OkWorker()
        w.run()
        assert w.ran is True
        assert fake_db.close_thread_connections.call_count == 1

        w_boom = _BoomWorker()
        with pytest.raises(RuntimeError, match="boom"):
            w_boom.run()
        assert fake_db.close_thread_connections.call_count == 2


def test_worker_supervisor_replaces_and_retires_running_slots(qapp) -> None:
    sup = WorkerSupervisor()
    w1 = _LoopWorker()
    sup.start("slot_a", w1)
    assert sup.is_running("slot_a")

    w2 = _LoopWorker()
    sup.start("slot_a", w2)
    assert w1.is_cancelled()
    assert sup.active("slot_a") is w2

    sup.retire_all()
    assert w2.is_cancelled()
    assert sup.active_slots() == []


# ── 3. DictListModel 增量 diff 测试 ──────────────────────────────────────


def test_dict_list_model_incremental_diff_avoids_reset(qapp) -> None:
    model = DictListModel(
        [
            {"id": "s1", "title": "会话 1", "active": True},
            {"id": "s2", "title": "会话 2", "active": False},
        ],
        role_fields=("id", "title"),
    )
    reset_calls: list[int] = []
    changed_rows: list[int] = []
    model.modelReset.connect(lambda: reset_calls.append(1))
    model.dataChanged.connect(lambda top, _bot, _roles: changed_rows.append(top.row()))

    # 仅第 1 行内容变化，主键顺序一致 → 应触发 dataChanged(row=1)，不触发 modelReset
    model.set_items(
        [
            {"id": "s1", "title": "会话 1", "active": True},
            {"id": "s2", "title": "会话 2（已改名）", "active": False},
        ],
        key_field="id",
    )
    assert reset_calls == []
    assert changed_rows == [1]
    assert model.count == 2
    assert model.get(1)["title"] == "会话 2（已改名）"

    # 追加与删除
    model.append({"id": "s3", "title": "会话 3", "active": False})
    assert model.count == 3
    assert model.remove_row(0) is True
    assert model.count == 2
    assert model.get(0)["id"] == "s2"


# ── 4. 显式结果契约测试（ai_sessions） ─────────────────────────────────


def test_ai_sessions_delete_last_session_returns_explicit_ok_result(qapp, monkeypatch) -> None:
    from ui_qml.bridge import ai_sessions

    class _DummySignal:
        def __init__(self) -> None:
            self.count = 0

        def emit(self) -> None:
            self.count += 1

    class _DummyBridge:
        def __init__(self) -> None:
            self._busy = False
            self._worker = None
            self._sessions_model = DictListModel([{"id": "only", "title": "唯一会话", "active": True}])
            self.sessionsChanged = _DummySignal()
            self.reloaded = 0

        def _detach_active_worker(self) -> None:
            pass

        def _reload_active_session_messages(self) -> None:
            self.reloaded += 1

    bridge = _DummyBridge()
    monkeypatch.setattr(ai_sessions.ai_chat_store, "delete_session", lambda sid: [])
    monkeypatch.setattr(ai_sessions.ai_chat_store, "list_sessions", lambda: [])

    res = ai_sessions.delete_session_action(bridge, "only")
    assert res.ok is True
    assert res.sessions == []
    assert bridge.reloaded == 1
    assert bridge.sessionsChanged.count == 1
    assert bridge._sessions_model.count == 0


def test_no_markdown_text_format_in_qml() -> None:
    """禁止在 QML 中使用 TextEdit.MarkdownText / Text.MarkdownText，避免 Qt 6 递归布局卡死主线程。"""
    offenders: list[str] = []
    qml_root = REPO_ROOT / "ui_qml" / "qml"
    for p in sorted(qml_root.rglob("*.qml")):
        rel = p.relative_to(REPO_ROOT)
        for idx, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
            code = line.split("//", 1)[0]
            if "MarkdownText" in code:
                offenders.append(f"{rel}:{idx}: {line.strip()}")
    assert offenders == [], (
        "发现 QML 使用 MarkdownText（Qt 6 存在 QTextDocumentLayout 递归卡死缺陷，请改用安全扁平 RichText）:\n"
        + "\n".join(offenders)
    )
