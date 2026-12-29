"""Playwright E2E 巡检服务启动器 — 在隔离临时目录下初始化演示库并托管 FastAPI + web/dist。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _bootstrap_minimal_dbs(app_root: Path) -> None:
    """在缺少本地 SDE 库的 CI 环境中构造最小可运行的合成 4 库与基础演示数据。"""
    db_dir = app_root / "database"
    db_dir.mkdir(parents=True, exist_ok=True)
    (app_root / "data" / "caches" / "icons").mkdir(parents=True, exist_ok=True)

    ref_conn = sqlite3.connect(str(db_dir / "reference.db"), timeout=30.0)
    try:
        ref_conn.executescript(
            """
            PRAGMA user_version = 1;
            CREATE TABLE IF NOT EXISTS item (
                type_id INTEGER PRIMARY KEY,
                zh_name TEXT,
                en_name TEXT,
                name TEXT,
                description TEXT DEFAULT '',
                volume REAL DEFAULT 1.0,
                packaged_volume REAL DEFAULT 1.0,
                base_price REAL DEFAULT 100.0,
                market_group_id INTEGER,
                en_market_group_name TEXT DEFAULT '',
                zh_market_group_name TEXT DEFAULT '',
                group_id INTEGER DEFAULT 18,
                en_group_name TEXT DEFAULT '',
                zh_group_name TEXT DEFAULT '',
                iconID INTEGER,
                category_id INTEGER DEFAULT 4,
                meta_group_id INTEGER DEFAULT 1,
                published INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS solar_system (
                solar_system_id INTEGER PRIMARY KEY,
                zh_name TEXT,
                en_name TEXT,
                region_id INTEGER,
                constellation_id INTEGER DEFAULT 20000020,
                security REAL DEFAULT 0.9
            );
            CREATE TABLE IF NOT EXISTS stargate (
                stargate_id INTEGER PRIMARY KEY,
                solar_system_id INTEGER,
                destination_system_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS region (
                region_id INTEGER PRIMARY KEY,
                zh_name TEXT,
                en_name TEXT
            );
            CREATE TABLE IF NOT EXISTS market_tree (
                market_group_id INTEGER PRIMARY KEY,
                parent_group_id INTEGER,
                zh_name TEXT,
                en_name TEXT,
                icon_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS structure_rigs (
                type_id INTEGER PRIMARY KEY,
                zh_name TEXT,
                en_name TEXT,
                me_bonus REAL DEFAULT 2.0,
                te_bonus REAL DEFAULT 20.0,
                cost_bonus REAL DEFAULT 0.0
            );
            CREATE TABLE IF NOT EXISTS industry_system_costs (
                solar_system_id INTEGER,
                activity TEXT,
                cost_index REAL,
                fetch_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (solar_system_id, activity)
            );
            CREATE TABLE IF NOT EXISTS industry_facilities (
                facility_id INTEGER PRIMARY KEY,
                solar_system_id INTEGER,
                type_id INTEGER,
                owner_id INTEGER,
                region_id INTEGER,
                tax REAL DEFAULT 0.0
            );
            INSERT OR IGNORE INTO region (region_id, zh_name, en_name) VALUES
                (10000002, '伏尔戈', 'The Forge'),
                (10000042, '美特伯里斯', 'Metropolis');
            INSERT OR IGNORE INTO solar_system (solar_system_id, zh_name, en_name, region_id, security) VALUES
                (30000142, '吉他', 'Jita', 10000002, 0.946),
                (30002053, '赫克', 'Hek', 10000042, 0.512);
            INSERT OR IGNORE INTO stargate (stargate_id, solar_system_id, destination_system_id) VALUES
                (50000001, 30000142, 30002053),
                (50000002, 30002053, 30000142);
            INSERT OR IGNORE INTO market_tree (market_group_id, parent_group_id, zh_name, en_name) VALUES
                (1, NULL, '飞船', 'Ships'),
                (2, NULL, '基础矿物', 'Minerals');
            INSERT OR IGNORE INTO item (type_id, zh_name, en_name, name, volume, market_group_id) VALUES
                (34, '三钛合金', 'Tritanium', '三钛合金', 0.01, 2),
                (35, '类银超金属', 'Pyerite', '类银超金属', 0.01, 2),
                (587, '裂谷级', 'Rifter', '裂谷级', 27289.0, 1),
                (687, '裂谷级蓝图', 'Rifter Blueprint', '裂谷级蓝图', 0.01, NULL);
            INSERT OR IGNORE INTO industry_system_costs (solar_system_id, activity, cost_index) VALUES
                (30000142, 'manufacturing', 0.05),
                (30002053, 'manufacturing', 0.03);
            """
        )
        ref_conn.commit()
    finally:
        ref_conn.close()

    bp_conn = sqlite3.connect(str(db_dir / "blueprint.db"), timeout=30.0)
    try:
        bp_conn.executescript(
            """
            PRAGMA user_version = 3;
            CREATE TABLE IF NOT EXISTS blueprint_products (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                product_type_id INTEGER,
                quantity INTEGER DEFAULT 1,
                probability REAL DEFAULT 1.0,
                PRIMARY KEY (blueprint_type_id, activity, product_type_id)
            );
            CREATE TABLE IF NOT EXISTS blueprint_activities (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                time INTEGER DEFAULT 600,
                max_production_limit INTEGER DEFAULT 1,
                PRIMARY KEY (blueprint_type_id, activity)
            );
            CREATE TABLE IF NOT EXISTS blueprint_materials (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                material_type_id INTEGER,
                quantity INTEGER DEFAULT 1,
                wastefactor INTEGER DEFAULT 10,
                PRIMARY KEY (blueprint_type_id, activity, material_type_id)
            );
            CREATE TABLE IF NOT EXISTS blueprint_skills (
                blueprint_type_id INTEGER,
                activity TEXT DEFAULT 'manufacturing',
                skill_type_id INTEGER,
                level INTEGER DEFAULT 1,
                PRIMARY KEY (blueprint_type_id, activity, skill_type_id)
            );
            INSERT OR IGNORE INTO blueprint_products (blueprint_type_id, activity, product_type_id, quantity, probability)
                VALUES (687, 'manufacturing', 587, 1, 1.0);
            INSERT OR IGNORE INTO blueprint_activities (blueprint_type_id, activity, time, max_production_limit)
                VALUES (687, 'manufacturing', 1200, 10);
            INSERT OR IGNORE INTO blueprint_materials (blueprint_type_id, activity, material_type_id, quantity, wastefactor)
                VALUES (687, 'manufacturing', 34, 24000, 10),
                       (687, 'manufacturing', 35, 6000, 10);
            """
        )
        bp_conn.commit()
    finally:
        bp_conn.close()

    mkt_conn = sqlite3.connect(str(db_dir / "market.db"), timeout=30.0)
    try:
        mkt_conn.executescript(
            """
            PRAGMA user_version = 1;
            CREATE TABLE IF NOT EXISTS market_prices (
                type_id INTEGER NOT NULL,
                region_id INTEGER NOT NULL,
                buy_price REAL DEFAULT 0,
                sell_price REAL DEFAULT 0,
                adjusted_price REAL DEFAULT 0.0,
                buy_volume INTEGER DEFAULT 0,
                sell_volume INTEGER DEFAULT 0,
                fetch_time TEXT,
                PRIMARY KEY (type_id, region_id)
            );
            INSERT OR IGNORE INTO market_prices
                (type_id, region_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume, fetch_time)
            VALUES
                (34, 10000002, 4.2, 4.5, 4.3, 4000000, 5000000, '2026-12-29T00:00:00'),
                (35, 10000002, 11.2, 12.0, 11.5, 1500000, 2000000, '2026-12-29T00:00:00'),
                (587, 10000002, 410000.0, 450000.0, 430000.0, 80, 120, '2026-12-29T00:00:00');
            """
        )
        mkt_conn.commit()
    finally:
        mkt_conn.close()


def _seed_onboarding_done(app_root: Path) -> None:
    """预设已完成新手引导与演示模式设置，避免弹窗遮罩阻挡 E2E 交互。"""
    data_dir = app_root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    settings_path = data_dir / "settings.json"
    existing: dict = {}
    if settings_path.exists():
        try:
            existing = json.loads(settings_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
    ui_layout = existing.get("ui_layout")
    if not isinstance(ui_layout, dict):
        ui_layout = {}
    ui_layout["onboarding.state"] = {
        "completed": True,
        "dismissed": True,
        "tourCompleted": True,
    }
    existing["ui_layout"] = ui_layout
    existing["splash_enabled"] = False
    settings_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_api_smoke_check(app) -> int:
    """对当前 FastAPI 应用执行快速冷启动 API 冒烟（与 CI e2e-smoke 写链路保持一致）。"""
    from fastapi.testclient import TestClient

    failures: list[str] = []
    with TestClient(app, raise_server_exceptions=False) as client:
        for route in app.routes:
            path = getattr(route, "path", "")
            methods: set[str] = getattr(route, "methods", None) or set()
            if path.startswith("/api/") and "GET" in methods and "{" not in path:
                resp = client.get(path)
                if resp.status_code >= 500:
                    failures.append(f"GET {path} -> {resp.status_code}: {resp.text[:200]}")

        create_resp = client.post(
            "/api/industry/plans",
            json={"product_type_id": 587, "runs": 1, "parallels": 1, "me_level": 10, "te_level": 20},
        )
        if create_resp.status_code >= 500:
            failures.append(f"POST /api/industry/plans -> {create_resp.status_code}: {create_resp.text[:200]}")
        else:
            body = create_resp.json()
            plan_id = body.get("id") or (body.get("plan") or {}).get("id")
            if isinstance(plan_id, int):
                list_resp = client.get("/api/industry/plans")
                if list_resp.status_code >= 500:
                    failures.append(f"GET /api/industry/plans -> {list_resp.status_code}: {list_resp.text[:200]}")
                del_resp = client.delete(f"/api/industry/plans/{plan_id}")
                if del_resp.status_code >= 500:
                    failures.append(f"DELETE /api/industry/plans/{plan_id} -> {del_resp.status_code}")

    if failures:
        print("❌ 合成库 API 冒烟发现 5xx 错误：", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("✅ 合成库 API 冒烟通过（全部无参 GET 与制造计划写链路均无 5xx）")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Playwright E2E 本地全栈服务启动器")
    parser.add_argument("--port", type=int, default=18765, help="监听端口")
    parser.add_argument("--host", default="127.0.0.1", help="监听主机")
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="强制使用 CI 同款最小合成库（忽略本地 database/），也可通过 E2E_FORCE_SYNTHETIC=1 启用",
    )
    parser.add_argument(
        "--smoke-check",
        action="store_true",
        help="不启动 HTTP 监听，直接执行进程内 API 冒烟并退出（供本地 check_all.py 调用）",
    )
    args = parser.parse_args(argv)

    force_synthetic = args.synthetic or os.environ.get("E2E_FORCE_SYNTHETIC") == "1"
    temp_root = Path(tempfile.mkdtemp(prefix="eve-e2e-")).resolve()
    os.environ["EVE_ASSISTANT_APP_ROOT"] = str(temp_root)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    try:
        src_ref = ROOT / "database" / "reference.db"
        src_bp = ROOT / "database" / "blueprint.db"
        if not force_synthetic and src_ref.exists() and src_bp.exists():
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "build_demo_data.py"), "--root", str(temp_root)],
                cwd=ROOT,
                check=False,
            )
            if proc.returncode != 0:
                print("⚠️ build_demo_data.py 失败，回退至最小合成库", file=sys.stderr)
                _bootstrap_minimal_dbs(temp_root)
        else:
            _bootstrap_minimal_dbs(temp_root)

        from api.routes.inventory.schemas import _ensure_tables as ensure_inventory_tables
        from core.container import get_container
        from services.infra.schema_migrations import ensure_all_schemas

        ensure_all_schemas()
        get_container().plan_repo.ensure_table()
        ensure_inventory_tables()
        _seed_onboarding_done(temp_root)

        from api.app import create_app

        app = create_app(web_dist=ROOT / "web" / "dist")
        if args.smoke_check:
            return _run_api_smoke_check(app)

        import uvicorn

        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
