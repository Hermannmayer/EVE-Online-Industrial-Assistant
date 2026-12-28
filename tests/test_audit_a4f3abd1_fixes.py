"""a4f3abd1 定向修复回归测试：scripts P1/P2、ESI 异步授权与分组、计划仓库联动。"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from api.routes.system import esi_auth
from scripts import bundle_python_sidecar, new_worktree
from services.esi import esi_oauth_scopes


def test_sidecar_ignore_excludes_reference_and_blueprint_db() -> None:
    db_dir = bundle_python_sidecar.ROOT / "database"
    ignore = bundle_python_sidecar._ignore_for(db_dir, is_database=True, is_data=False)
    ignored = ignore(
        str(db_dir),
        ["user.db", "market.db", "items.db", "reference.db", "blueprint.db", "reference.db-wal", "backups", "keep.py"],
    )
    assert "reference.db" in ignored
    assert "reference.db-wal" in ignored
    assert "blueprint.db" in ignored
    assert "user.db" in ignored
    assert "market.db" in ignored
    assert "items.db" in ignored
    assert "backups" in ignored
    assert "keep.py" not in ignored


def test_sidecar_bundle_rejects_root_and_parent_output() -> None:
    with pytest.raises(SystemExit):
        bundle_python_sidecar.bundle(
            output=bundle_python_sidecar.ROOT,
            python_version="3.13",
            system="linux",
            machine="x86_64",
        )
    with pytest.raises(SystemExit):
        bundle_python_sidecar.bundle(
            output=bundle_python_sidecar.ROOT.parent,
            python_version="3.13",
            system="linux",
            machine="x86_64",
        )


def test_new_worktree_long_path_non_windows(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(new_worktree, "IS_WINDOWS", False)
    result = new_worktree._long(tmp_path)
    assert not result.startswith("\\\\?\\")
    assert result == str(tmp_path.resolve())


def test_esi_scope_catalog_all_have_valid_group() -> None:
    valid_groups = {"core", "personal_industry", "corp_industry", "other_extensions"}
    for entry in esi_oauth_scopes.SCOPE_CATALOG:
        assert entry.get("group") in valid_groups, f"{entry.get('scope')} missing valid group"


def test_esi_format_error_actionable_messages() -> None:
    msg_scope = esi_auth._format_esi_error(RuntimeError("invalid_scope: esi-ui.open_window.v1"))
    assert "invalid_scope" in msg_scope
    msg_port = esi_auth._format_esi_error(RuntimeError("回调端口 8721 被占用"))
    assert "8721" in msg_port
    msg_cancel = esi_auth._format_esi_error(RuntimeError("已取消授权"))
    assert "取消" in msg_cancel


def test_esi_async_authorize_partial_and_cancel() -> None:
    # Partial success: token saved, skills sync failed
    with (
        patch.object(
            esi_auth.esi_oauth_service,
            "import_character_esi_payload",
            return_value={
                "character_id": 99001,
                "character_name": "PilotOne",
                "skills": {},
                "implants": [],
                "token_saved": True,
                "skills_synced": False,
                "skills_error": "HTTP 503",
            },
        ),
        patch.object(
            esi_auth.esi_oauth_service,
            "list_esi_auth_status",
            return_value=[{"character_id": 99001, "character_name": "PilotOne"}],
        ),
    ):
        started = esi_auth.start_authorize_esi_job({"scopes": ["esi-skills.read_skills.v1"], "import_skills": True})
        jid = started["job_id"]
        deadline = time.monotonic() + 2.0
        snap = started
        while snap["state"] == "running" and time.monotonic() < deadline:
            time.sleep(0.02)
            snap = esi_auth.get_authorize_esi_status(jid)
        assert snap["state"] == "partial"
        assert snap["token_saved"] is True
        assert snap["skills_synced"] is False
        assert snap["account"]["character_id"] == 99001

    # Cancel flow releases running job
    started_evt = threading.Event()

    def _blocking_import(**kwargs):
        cancel_event = kwargs["cancel_event"]
        started_evt.set()
        cancel_event.wait(timeout=2.0)
        raise RuntimeError("已取消授权")

    with patch.object(esi_auth.esi_oauth_service, "import_character_esi_payload", side_effect=_blocking_import):
        started2 = esi_auth.start_authorize_esi_job({"scopes": ["esi-skills.read_skills.v1"], "import_skills": True})
        jid2 = started2["job_id"]
        assert started_evt.wait(timeout=1.0)
        cancelled = esi_auth.cancel_authorize_esi_job(jid2)
        assert cancelled["state"] == "cancelled"
        assert cancelled["stage"] == "cancelled"
