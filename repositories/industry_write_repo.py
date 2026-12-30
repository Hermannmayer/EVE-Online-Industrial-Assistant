"""ESI 工业作业与计划绑定轻量写入仓储（权限撤销/失败时保留历史记录）。"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from repositories.uow import UnitOfWork

_UPSERT_JOB_SQL = """
INSERT INTO esi_industry_jobs (
    job_id, source, character_id, installer_id, installer_name, corporation_id,
    activity_id, blueprint_id, blueprint_type_id, product_type_id, runs,
    status, start_date, end_date, facility_id, cost, synced_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(job_id) DO UPDATE SET
    status = excluded.status,
    end_date = excluded.end_date,
    installer_name = COALESCE(NULLIF(excluded.installer_name, ''), esi_industry_jobs.installer_name),
    synced_at = excluded.synced_at
"""


class IndustryWriteRepository:
    """封装 ``esi_industry_jobs`` 与 ``plan_esi_job_bindings`` 的幂等写入操作。"""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)

    def upsert_jobs(
        self,
        jobs: Sequence[dict[str, Any]],
        *,
        source: str,
        fetch_ok: bool = True,
        conn: sqlite3.Connection | None = None,
    ) -> int:
        """幂等写入 ESI 作业；当 ``fetch_ok=False``（如军团权限 403 撤销）时直接跳过，保护历史记录。"""
        if not fetch_ok or not jobs:
            return 0
        if conn is not None:
            for job in jobs:
                conn.execute(
                    _UPSERT_JOB_SQL,
                    (
                        int(job["job_id"]),
                        str(job.get("source") or source),
                        job.get("character_id"),
                        job.get("installer_id"),
                        str(job.get("installer_name") or ""),
                        job.get("corporation_id"),
                        int(job.get("activity_id") or 1),
                        job.get("blueprint_id"),
                        int(job.get("blueprint_type_id") or 0),
                        int(job.get("product_type_id") or 0),
                        int(job.get("runs") or 1),
                        str(job.get("status") or "active"),
                        job.get("start_date"),
                        job.get("end_date"),
                        job.get("facility_id"),
                        job.get("cost"),
                        job.get("synced_at"),
                    ),
                )
            return len(jobs)
        with UnitOfWork(self._db_path) as uow:
            return self.upsert_jobs(jobs, source=source, fetch_ok=fetch_ok, conn=uow.conn)

    def count_jobs(self, *, source: str | None = None, conn: sqlite3.Connection | None = None) -> int:
        """统计已落盘的 ESI 作业数量（可按 personal/corp 来源过滤）。"""
        own_conn = conn is None
        c = sqlite3.connect(self._db_path, timeout=30.0) if conn is None else conn
        try:
            if source is None:
                row = c.execute("SELECT COUNT(*) FROM esi_industry_jobs").fetchone()
            else:
                row = c.execute("SELECT COUNT(*) FROM esi_industry_jobs WHERE source = ?", (source,)).fetchone()
            return int(row[0]) if row else 0
        finally:
            if own_conn:
                c.close()
