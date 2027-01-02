"""后端审计 P0/P1 回归测试：ESI 产线按成功主体标 delivered 与 AI 组合提案防嵌套/异常回滚。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from api.routes.ai import proposal_handlers
from services.industry import esi_job_sync_service


class _ConnCtx:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def __enter__(self) -> sqlite3.Connection:
        return self._conn

    def __exit__(self, exc_type: Any, _exc: Any, _tb: Any) -> None:
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        self._conn.close()


class _FakeDB:
    def __init__(self, path: Path) -> None:
        self._path = str(path)

    def connect(self, alias: str, *_args: Any, **_kwargs: Any) -> _ConnCtx:
        assert alias == "user"
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        return _ConnCtx(conn)


class _FakeContainer:
    def __init__(self, path: Path) -> None:
        self.db = _FakeDB(path)


def test_fetch_sync_and_reconcile_skips_mark_delivered_for_failed_owners(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """角色 A 成功、角色 B 和军团拉取失败时，仅角色 A 消失的作业标 delivered，失败主体保留 active。"""
    db_path = tmp_path / "user.db"
    conn = sqlite3.connect(str(db_path))
    esi_job_sync_service.ensure_tables(conn)
    conn.executemany(
        """
        INSERT INTO esi_industry_jobs (
            job_id, source, character_id, installer_id, installer_name, corporation_id,
            activity_id, blueprint_id, blueprint_type_id, product_type_id, runs,
            status, start_date, end_date, facility_id, cost, synced_at
        ) VALUES (?, ?, ?, ?, ?, ?, 1, 1, 600, 601, 1, 'active', '2026-12-20T00:00:00Z', '2026-12-30T00:00:00Z', 1, 0, '2026-12-20T00:00:00Z')
        """,
        [
            (101, "personal", 1001, 1001, "CharA", None),
            (102, "personal", 1002, 1002, "CharB", None),
            (103, "corp", 1001, 1001, "CharA", 990001),
        ],
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(esi_job_sync_service, "get_container", lambda: _FakeContainer(db_path))
    monkeypatch.setattr("core.paths.USR_DB_PATH", str(db_path))
    monkeypatch.setattr(esi_job_sync_service, "load_local_plans_for_reconcile", lambda **_kw: [])
    monkeypatch.setattr(esi_job_sync_service, "auto_bind_matching_jobs", lambda _j, _p: {})
    monkeypatch.setattr(esi_job_sync_service, "_resolve_type_names", lambda _t: {})
    monkeypatch.setattr(
        esi_job_sync_service.esi_oauth_service,
        "list_token_rows",
        lambda: [
            {"character_id": 1001, "character_name": "CharA"},
            {"character_id": 1002, "character_name": "CharB"},
        ],
    )
    monkeypatch.setattr(
        esi_job_sync_service.esi_oauth_service,
        "get_character_corporation_id",
        lambda _cid: 990001,
    )
    monkeypatch.setattr(
        esi_job_sync_service.esi_oauth_service,
        "fetch_corp_industry_jobs",
        lambda _cid: {"ok": False, "error": "HTTP 403"},
    )

    def _fake_personal(cid: int) -> dict[str, Any]:
        if cid == 1001:
            return {"ok": True, "character_name": "CharA", "items": []}
        return {"ok": False, "error": "timeout"}

    monkeypatch.setattr(esi_job_sync_service.esi_oauth_service, "fetch_personal_industry_jobs", _fake_personal)

    res = esi_job_sync_service.fetch_sync_and_reconcile(scope="all")
    assert res["ok"] is True
    assert len(res["errors"]) == 2

    check = sqlite3.connect(str(db_path))
    statuses = dict(check.execute("SELECT job_id, status FROM esi_industry_jobs").fetchall())
    check.close()
    assert statuses[101] == "delivered"
    assert statuses[102] == "active"
    assert statuses[103] == "active"


def test_composite_rejects_app_control_and_rolls_back_on_sub_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    """组合提案拒绝嵌套不可撤销的 app_control，并在子项抛异常时回滚已成功子项。"""
    nested_ctrl = {
        "kind": "composite",
        "items": [{"proposal": {"kind": "app_control", "proposal_id": "p1", "items": []}}],
    }
    res_ctrl = proposal_handlers.dispatch_proposal(nested_ctrl, [0])
    assert res_ctrl["ok"] is False
    assert res_ctrl["error_code"] == "app_control_not_composable"

    rolled_back: list[dict[str, Any]] = []
    monkeypatch.setattr(proposal_handlers, "_rollback_undo_record", lambda rec: rolled_back.append(rec))

    call_idx = {"n": 0}
    orig_dispatch = proposal_handlers.dispatch_proposal

    def _fake_dispatch(prop: dict[str, Any], indices: list[int], raw_overrides: Any = None) -> dict[str, Any]:
        if prop.get("kind") == "composite":
            return orig_dispatch(prop, indices, raw_overrides)
        call_idx["n"] += 1
        if call_idx["n"] == 1:
            return {
                "ok": True,
                "kind": "watchlist",
                "ids": [11],
                "note": "ok",
                "undo_record": {"kind": "watchlist", "ids": [11]},
            }
        raise RuntimeError("db locked")

    monkeypatch.setattr(proposal_handlers, "dispatch_proposal", _fake_dispatch)
    comp = {
        "kind": "composite",
        "items": [
            {"proposal": {"kind": "watchlist", "items": [{"type_id": 34}]}},
            {"proposal": {"kind": "watchlist", "items": [{"type_id": 35}]}},
        ],
    }
    res_exc = proposal_handlers._handle_composite(comp, [0, 1], None)
    assert res_exc["ok"] is False
    assert res_exc["error_code"] == "composite_sub_exception"
    assert rolled_back == [{"kind": "watchlist", "ids": [11]}]
