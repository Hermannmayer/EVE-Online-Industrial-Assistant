"""ESI 产线按总轮数弹性对账、来源软优先打分、校准与启动即时吸纳回归测试。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from services.industry import esi_job_matching, esi_job_sync_service
from services.infra.schema_migrations_user_late import ESI_INDUSTRY_JOBS_SQL, PLAN_ESI_JOB_BINDINGS_SQL


class _TempDB:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def connect(self, _alias: str) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def query_all(self, _alias: str, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self.connect("user") as conn:
            return conn.execute(sql, params).fetchall()


def _init_user_db(tmp_path: Path) -> _TempDB:
    db_path = tmp_path / "user.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_type_id INTEGER,
            product_name TEXT,
            runs INTEGER DEFAULT 1,
            parallels INTEGER DEFAULT 1,
            char_name TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            activity TEXT DEFAULT 'manufacturing',
            started_at TEXT,
            calculated_time INTEGER DEFAULT 0,
            mat_hangar_id INTEGER,
            deposit_hangar_id INTEGER
        )"""
    )
    conn.execute("CREATE TABLE hangars (id INTEGER PRIMARY KEY, name TEXT, esi_binding TEXT)")
    conn.execute(
        "CREATE TABLE kv_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT '')"
    )
    conn.execute(ESI_INDUSTRY_JOBS_SQL)
    conn.execute(PLAN_ESI_JOB_BINDINGS_SQL)
    conn.commit()
    conn.close()
    return _TempDB(db_path)


def test_split_lines_reuse_binds_all_three_jobs_by_total_runs() -> None:
    """拆线复用：计划 2×10=20 轮，ESI 开出 7+7+6=20 三线，应全部绑入同一计划且无 esi_only。"""
    plans = [
        {
            "id": 1,
            "product_type_id": 600,
            "product_name": "Ship",
            "activity": "manufacturing",
            "status": "in_progress",
            "runs": 10,
            "parallels": 2,
            "char_name": "Me",
        }
    ]
    jobs = [
        {
            "job_id": 101,
            "product_type_id": 600,
            "activity_id": 1,
            "runs": 7,
            "status": "active",
            "source": "personal",
            "is_mine": True,
        },
        {
            "job_id": 102,
            "product_type_id": 600,
            "activity_id": 1,
            "runs": 7,
            "status": "active",
            "source": "personal",
            "is_mine": True,
        },
        {
            "job_id": 103,
            "product_type_id": 600,
            "activity_id": 1,
            "runs": 6,
            "status": "active",
            "source": "personal",
            "is_mine": True,
        },
    ]
    pairs = esi_job_matching.allocate_jobs_to_plans(jobs, plans, {})
    assert sorted(pairs) == [(1, 101), (1, 102), (1, 103)]

    bindings = {jid: {"plan_id": pid, "bind_mode": "auto"} for pid, jid in pairs}
    diffs = esi_job_sync_service.reconcile_with_local(jobs, plans, bindings)
    assert diffs == []


def test_merged_line_reuse_does_not_double_count_in_unified_groups() -> None:
    """合线复用：计划 3×5=15 轮，ESI 1×15 一线绑定后，unified_groups 总轮数必须为 15 而非 25。"""
    plans = [
        {
            "id": 2,
            "product_type_id": 700,
            "product_name": "Module",
            "activity": "manufacturing",
            "status": "in_progress",
            "runs": 5,
            "parallels": 3,
            "char_name": "Me",
        }
    ]
    jobs = [
        {
            "job_id": 201,
            "product_type_id": 700,
            "product_name": "Module",
            "activity_id": 1,
            "runs": 15,
            "status": "active",
            "source": "corp",
            "is_mine": True,
            "installer_name": "Me",
        }
    ]
    bindings = {201: {"plan_id": 2, "bind_mode": "auto"}}
    groups = esi_job_sync_service.build_unified_groups(jobs, plans, bindings)
    assert len(groups) == 1
    assert groups[0]["total_runs"] == 15
    assert groups[0]["bound_esi_runs"] == 15
    assert groups[0]["planned_total_runs"] == 15
    assert groups[0]["runs_delta"] == 0
    assert groups[0]["items"] and all(it["kind"] == "esi_job" for it in groups[0]["items"])


def test_leftover_bpc_overrun_binds_reports_mismatch_and_calibrates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """剩图超开：计划 1×10 轮，ESI 1×12 轮弹性吸纳并报 runs_mismatch，校准后精确变为 12 轮。"""
    db = _init_user_db(tmp_path)
    monkeypatch.setattr(esi_job_matching, "get_container", lambda: type("C", (), {"db": db})())

    with db.connect("user") as conn:
        conn.execute(
            "INSERT INTO production_plans (id, product_type_id, product_name, runs, parallels, char_name, status, activity) "
            "VALUES (10, 800, 'Ammo', 10, 1, 'Me', 'in_progress', 'manufacturing')"
        )
        conn.execute(
            "INSERT INTO esi_industry_jobs (job_id, source, product_type_id, activity_id, runs, status, installer_id, installer_name) "
            "VALUES (301, 'personal', 800, 1, 12, 'active', 1, 'Me')"
        )
        conn.execute(
            "INSERT INTO plan_esi_job_bindings (plan_id, job_id, bind_mode, created_at) VALUES (10, 301, 'auto', '2027-01-01')"
        )
        conn.commit()

    plans = [
        {
            "id": 10,
            "product_type_id": 800,
            "product_name": "Ammo",
            "activity": "manufacturing",
            "status": "in_progress",
            "runs": 10,
            "parallels": 1,
            "char_name": "Me",
        }
    ]
    jobs = [
        {
            "job_id": 301,
            "product_type_id": 800,
            "activity_id": 1,
            "runs": 12,
            "status": "active",
            "source": "personal",
            "is_mine": True,
        }
    ]
    pairs = esi_job_matching.allocate_jobs_to_plans(jobs, plans, {})
    assert pairs == [(10, 301)]

    diffs = esi_job_sync_service.reconcile_with_local(jobs, plans, {301: {"plan_id": 10, "bind_mode": "auto"}})
    assert len(diffs) == 1
    assert diffs[0]["kind"] == "runs_mismatch"
    assert diffs[0]["planned_runs"] == 10
    assert diffs[0]["esi_runs"] == 12

    cal = esi_job_matching.calibrate_plan_to_esi_runs(10)
    assert cal["ok"] is True
    assert cal["total_runs"] == 12
    assert cal["runs"] * cal["parallels"] == 12

    with db.connect("user") as conn:
        row = conn.execute("SELECT runs, parallels FROM production_plans WHERE id = 10").fetchone()
    assert row[0] * row[1] == 12


def test_soft_priority_prefers_matching_source_and_structure_with_fallback() -> None:
    """软优先：军团机库计划优先绑军团线、个人机库优先绑个人线，跨来源仍可兜底。"""
    plans = [
        {
            "id": 1,
            "product_type_id": 900,
            "activity": "manufacturing",
            "status": "in_progress",
            "runs": 5,
            "parallels": 1,
            "char_name": "Me",
        },
        {
            "id": 2,
            "product_type_id": 900,
            "activity": "manufacturing",
            "status": "in_progress",
            "runs": 5,
            "parallels": 1,
            "char_name": "Me",
        },
    ]
    hints = {
        1: {"preferred_source": "personal", "preferred_location_id": 60003760, "bound_bp_ids": set()},
        2: {"preferred_source": "corp", "preferred_location_id": 1030000000001, "bound_bp_ids": set()},
    }
    jobs = [
        {
            "job_id": 401,
            "product_type_id": 900,
            "activity_id": 1,
            "runs": 5,
            "status": "active",
            "source": "corp",
            "facility_id": 1030000000001,
            "is_mine": True,
        },
        {
            "job_id": 402,
            "product_type_id": 900,
            "activity_id": 1,
            "runs": 5,
            "status": "active",
            "source": "personal",
            "facility_id": 60003760,
            "is_mine": True,
        },
    ]
    pairs = {jid: pid for pid, jid in esi_job_matching.allocate_jobs_to_plans(jobs, plans, {}, hints)}
    assert pairs[401] == 2
    assert pairs[402] == 1

    # 跨来源兜底：只有个人计划但只开了军团作业时仍能匹配
    fallback_pairs = esi_job_matching.allocate_jobs_to_plans([jobs[0]], [plans[0]], {}, {1: hints[1]})
    assert fallback_pairs == [(1, 401)]


def test_try_absorb_cached_esi_jobs_for_plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """计划启动后即时吸纳本地 esi_industry_jobs 缓存中未绑定的同成品本人作业。"""
    db = _init_user_db(tmp_path)
    monkeypatch.setattr(esi_job_matching, "get_container", lambda: type("C", (), {"db": db})())
    monkeypatch.setattr("services.industry.esi_job_queries.get_container", lambda: type("C", (), {"db": db})())

    with db.connect("user") as conn:
        conn.execute(
            "INSERT INTO kv_settings (key, value, updated_at) VALUES ('esi_job_ownership_config', '{\"mode\":\"solo_corp\",\"installer_bindings\":{}}', '2027-01-01')"
        )
        conn.execute(
            "INSERT INTO production_plans (id, product_type_id, product_name, runs, parallels, char_name, status, activity) "
            "VALUES (55, 950, 'Rig', 5, 2, 'Me', 'in_progress', 'manufacturing')"
        )
        conn.execute(
            "INSERT INTO esi_industry_jobs (job_id, source, product_type_id, activity_id, runs, status, installer_id, installer_name) "
            "VALUES (501, 'corp', 950, 1, 6, 'active', 999, 'Me')"
        )
        conn.execute(
            "INSERT INTO esi_industry_jobs (job_id, source, product_type_id, activity_id, runs, status, installer_id, installer_name) "
            "VALUES (502, 'corp', 950, 1, 4, 'active', 999, 'Me')"
        )
        conn.commit()

    absorbed = esi_job_matching.try_absorb_cached_esi_jobs_for_plan(55)
    assert sorted(absorbed) == [501, 502]
    with db.connect("user") as conn:
        rows = conn.execute("SELECT plan_id, job_id FROM plan_esi_job_bindings ORDER BY job_id").fetchall()
    assert [(r[0], r[1]) for r in rows] == [(55, 501), (55, 502)]
