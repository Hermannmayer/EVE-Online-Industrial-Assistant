#!/usr/bin/env python3
"""安全清理本地 ``database/`` 目录的 CLI 工具（默认 ``--dry-run``）。

支持操作：
1. 删除被 SQL 注入测试污染的异常数据库文件及 0 字节的 ``bp.db`` / ``ref.db``。
2. 将遗留的 ``items.db`` 归档至 ``database/archive/``。
3. 删除 ``reference.db`` 中未使用的 ``blueprint_*`` 表并执行 ``VACUUM``。
4. 按 ADR-003 清理 ``database/backups/`` 下的 ``market*.db`` 备份。
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_DIR = REPO_ROOT / "database"

#: 明确的 SQL 注入/异常测试库文件名特征
_POLLUTED_PATTERNS = (
    "';",
    "DROP TABLE",
    "UNION SELECT",
    "test_inject",
    "sqli",
)
_ZERO_BYTE_TARGETS = ("bp.db", "ref.db")


def _find_polluted_files(db_dir: Path) -> list[Path]:
    hits: list[Path] = []
    if not db_dir.exists():
        return hits
    for path in sorted(db_dir.iterdir()):
        if not path.is_file():
            continue
        name = path.name
        if name in _ZERO_BYTE_TARGETS and path.stat().st_size == 0:
            hits.append(path)
            continue
        if any(pat.lower() in name.lower() for pat in _POLLUTED_PATTERNS):
            hits.append(path)
    return hits


def _find_unused_blueprint_tables(ref_db: Path) -> list[str]:
    if not ref_db.exists():
        return []
    conn = sqlite3.connect(f"file:{ref_db}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'blueprint_%' ORDER BY name"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def _find_market_backups(backups_dir: Path) -> list[Path]:
    if not backups_dir.exists():
        return []
    return sorted(p for p in backups_dir.glob("market*.db") if p.is_file())


def run_cleanup(db_dir: Path, *, apply: bool) -> int:
    mode = "APPLY" if apply else "DRY-RUN"
    print(f"[cleanup_local_db] mode={mode} db_dir={db_dir}")

    actions = 0

    # 1. 污染测试库 & 0 字节 bp.db / ref.db
    for path in _find_polluted_files(db_dir):
        actions += 1
        print(f"  [delete] {path} ({path.stat().st_size} bytes)")
        if apply:
            path.unlink()

    # 2. 遗留 items.db -> database/archive/
    legacy_items = db_dir / "items.db"
    if legacy_items.exists() and legacy_items.is_file():
        archive_dir = db_dir / "archive"
        dest = archive_dir / legacy_items.name
        actions += 1
        print(f"  [archive] {legacy_items} -> {dest}")
        if apply:
            archive_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(legacy_items), str(dest))

    # 3. reference.db 中未使用的 blueprint_* 表 + VACUUM
    ref_db = db_dir / "reference.db"
    bp_tables = _find_unused_blueprint_tables(ref_db)
    if bp_tables:
        actions += 1
        print(f"  [drop+vacuum] {ref_db}: {bp_tables}")
        if apply:
            conn = sqlite3.connect(str(ref_db))
            try:
                for tbl in bp_tables:
                    safe_tbl = tbl.replace('"', '""')
                    conn.execute(f'DROP TABLE IF EXISTS "{safe_tbl}"')
                conn.commit()
                conn.execute("VACUUM")
            finally:
                conn.close()

    # 4. ADR-003: 清理 database/backups/market*.db
    for bkp in _find_market_backups(db_dir / "backups"):
        actions += 1
        print(f"  [purge-backup] {bkp} ({bkp.stat().st_size} bytes)")
        if apply:
            bkp.unlink()

    if actions == 0:
        print("  [clean] 未发现需要清理的项目。")
    elif not apply:
        print(f"\n共发现 {actions} 项待执行操作；如需实际执行请加上 --apply。")
    else:
        print(f"\n已完成 {actions} 项清理操作。")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="安全清理本地 database/ 目录（默认 --dry-run）")
    parser.add_argument("--db-dir", type=Path, default=DEFAULT_DB_DIR, help="数据库目录路径")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="仅预览将执行的清理操作（默认）")
    mode.add_argument("--apply", action="store_true", help="实际执行清理操作")
    args = parser.parse_args(argv)
    return run_cleanup(args.db_dir, apply=bool(args.apply))


if __name__ == "__main__":
    raise SystemExit(main())
