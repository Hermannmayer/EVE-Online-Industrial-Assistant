"""构建预导入静态 SDE 种子库压缩包（reference.db + blueprint.db + seed_manifest.json）。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_OUTPUT = ROOT / "desktop-electron" / "resources" / "backend" / "seed" / "sde-seed.zip"
STATIC_SEED_STEPS = ("schema", "items", "blueprints", "sde_core", "sde_data", "implants", "rigs", "industry")


def _compact_sqlite(src: Path, dst: Path) -> None:
    """复制 SQLite 数据库并执行 VACUUM 与 DELETE 日志模式，去除 WAL 与空闲页。"""
    shutil.copy2(src, dst)
    for suffix in ("-wal", "-shm"):
        side = src.with_name(src.name + suffix)
        if side.is_file():
            shutil.copy2(side, dst.with_name(dst.name + suffix))
    conn = sqlite3.connect(str(dst), timeout=30)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("PRAGMA journal_mode=DELETE")
        conn.execute("VACUUM")
        conn.commit()
    finally:
        conn.close()
    for suffix in ("-wal", "-shm"):
        dst.with_name(dst.name + suffix).unlink(missing_ok=True)


def _count_table(conn: sqlite3.Connection, table: str) -> int:
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    if not row:
        return 0
    return int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])


def _validate_seed_dbs(ref_db: Path, bp_db: Path) -> dict[str, int]:
    """校验两库核心静态表非空并返回统计计数。"""
    counts: dict[str, int] = {}
    conn = sqlite3.connect(str(ref_db), timeout=15)
    try:
        counts["item"] = _count_table(conn, "item")
        counts["solar_system"] = _count_table(conn, "solar_system")
        counts["stargate"] = _count_table(conn, "stargate")
        counts["region"] = _count_table(conn, "region")
        counts["market_tree"] = _count_table(conn, "market_tree")
        counts["structure_rigs"] = _count_table(conn, "structure_rigs")
    finally:
        conn.close()
    conn = sqlite3.connect(str(bp_db), timeout=15)
    try:
        counts["blueprint_products"] = _count_table(conn, "blueprint_products")
        counts["blueprint_materials"] = _count_table(conn, "blueprint_materials")
    finally:
        conn.close()

    if counts["item"] < 10_000:
        raise RuntimeError(f"种子库 item 表数据不足: {counts['item']}")
    if counts["solar_system"] <= 0:
        raise RuntimeError("种子库 solar_system 表为空")
    if counts["stargate"] < 5_000:
        raise RuntimeError(f"种子库 stargate 表数据不足: {counts['stargate']}")
    if counts["region"] < 50:
        raise RuntimeError(f"种子库 region 表数据不足: {counts['region']}")
    if counts["blueprint_products"] < 1_000:
        raise RuntimeError(f"种子库 blueprint_products 表数据不足: {counts['blueprint_products']}")
    return counts


def _build_fresh_in_temp(temp_root: Path) -> tuple[Path, Path]:
    """在临时隔离目录运行静态初始化步骤生成干净的 reference.db 与 blueprint.db。"""
    os.environ["EVE_ASSISTANT_APP_ROOT"] = str(temp_root)
    db_dir = temp_root / "database"
    db_dir.mkdir(parents=True, exist_ok=True)
    from services.infra.init_service import InitService

    svc = InitService()
    svc.start(list(STATIC_SEED_STEPS), use_seed=False)
    errors = svc.get_errors()
    if errors:
        print(f"[seed] 警告：部分步骤报告错误（继续校验核心表）: {errors}")
    return db_dir / "reference.db", db_dir / "blueprint.db"


def build_seed_zip(*, output: Path, from_existing: bool) -> Path:
    """构建并原子写出 sde-seed.zip。"""
    from core.version import __version__
    from services.infra.schema_migrations import DB_SCHEMA_VERSIONS

    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="eve-sde-seed-") as temp_name:
        temp = Path(temp_name)
        if from_existing:
            src_ref = ROOT / "database" / "reference.db"
            src_bp = ROOT / "database" / "blueprint.db"
        else:
            src_ref, src_bp = _build_fresh_in_temp(temp / "fresh_root")

        if not src_ref.is_file() or not src_bp.is_file():
            raise FileNotFoundError(f"缺少源数据库: {src_ref} / {src_bp}")

        staged_ref = temp / "reference.db"
        staged_bp = temp / "blueprint.db"
        _compact_sqlite(src_ref, staged_ref)
        _compact_sqlite(src_bp, staged_bp)
        counts = _validate_seed_dbs(staged_ref, staged_bp)

        manifest = {
            "version": __version__,
            "schema_versions": {
                "ref": DB_SCHEMA_VERSIONS.get("ref"),
                "bp": DB_SCHEMA_VERSIONS.get("bp"),
            },
            "built_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "counts": counts,
        }
        manifest_path = temp / "seed_manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        tmp_zip = output.with_suffix(".zip.tmp")
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            zf.write(staged_ref, arcname="reference.db")
            zf.write(staged_bp, arcname="blueprint.db")
            zf.write(manifest_path, arcname="seed_manifest.json")
        os.replace(tmp_zip, output)

    size_mb = output.stat().st_size / 1024 / 1024
    print(f"[seed] 已生成 {output} ({size_mb:.2f} MB) counts={counts}")
    return output


def main() -> int:
    """命令行入口：构建静态 SDE 种子库压缩包。"""
    parser = argparse.ArgumentParser(description="构建预导入静态 SDE 种子库 sde-seed.zip")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="输出 zip 路径")
    parser.add_argument("--from-existing", action="store_true", help="直接从当前 database/ 目录打包")
    args = parser.parse_args()
    build_seed_zip(output=args.output, from_existing=args.from_existing)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
