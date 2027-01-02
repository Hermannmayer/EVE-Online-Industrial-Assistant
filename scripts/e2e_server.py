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
sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]


def _is_junction(path: Path) -> bool:
    """判断路径是否为 Windows NTFS 目录联结（兼容 Python 3.12+）。"""
    checker = getattr(path, "is_junction", None)
    return bool(checker()) if callable(checker) else False


def _bootstrap_minimal_dbs(app_root: Path) -> None:
    """在缺少本地 SDE 库的 CI 环境中构造最小可运行的合成 4 库（复用各 importer 权威 DDL，零手写建表）。"""
    db_dir = app_root / "database"
    db_dir.mkdir(parents=True, exist_ok=True)
    (app_root / "data" / "caches" / "icons").mkdir(parents=True, exist_ok=True)

    from services.importers import getblueprints, getindustry, getitems, getprices, getrigdata, sde_loader
    from services.infra.item_kind import item_name_index_sql
    from services.infra.schema_baseline_user import init_fresh_user_db
    from services.infra.schema_migrations import DB_SCHEMA_VERSIONS
    from services.market.price_history import PRICE_HISTORY_DDL
    from services.storage.blueprint_reader import blueprint_index_sql

    ref_db = db_dir / "reference.db"
    ref_conn = sqlite3.connect(str(ref_db), timeout=30.0)
    try:
        ref_conn.execute("PRAGMA user_version = 1")
        ref_conn.execute(getitems.ITEM_TABLE_DDL)
        ref_conn.execute(getitems.MARKET_TREE_TABLE_DDL)
        for ddl in sde_loader.REFERENCE_TABLE_DDLS:
            ref_conn.execute(ddl)
        ref_conn.execute(getindustry.INDUSTRY_SYSTEM_COSTS_DDL)
        ref_conn.execute(getindustry.INDUSTRY_FACILITIES_DDL)
        for idx_sql in item_name_index_sql():
            ref_conn.execute(idx_sql)
        ref_conn.executemany(
            "INSERT OR IGNORE INTO region (region_id, region_name, zh_name) VALUES (?, ?, ?)",
            [
                (10000002, "The Forge", "伏尔戈"),
                (10000042, "Metropolis", "美特伯里斯"),
            ],
        )
        ref_conn.executemany(
            "INSERT OR IGNORE INTO solar_system "
            "(solar_system_id, solar_system_name, region_id, constellation_id, security) VALUES (?, ?, ?, ?, ?)",
            [
                (30000142, "Jita", 10000002, 20000020, 0.946),
                (30002053, "Hek", 10000042, 20000300, 0.512),
            ],
        )
        ref_conn.executemany(
            "INSERT OR IGNORE INTO stargate (stargate_id, solar_system_id, destination_system_id) VALUES (?, ?, ?)",
            [
                (50000001, 30000142, 30002053),
                (50000002, 30002053, 30000142),
            ],
        )
        ref_conn.executemany(
            "INSERT OR IGNORE INTO station "
            "(station_id, station_name, solar_system_id, operation_id, station_type_id, corporation_id) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (60003760, "Jita IV - Moon 4 - Caldari Navy Assembly Plant", 30000142, 14, 52678, 1000035),
                (60005686, "Hek VIII - Moon 12 - Boundless Creation Factory", 30002053, 14, 2500, 1000049),
            ],
        )
        ref_conn.executemany(
            "INSERT OR IGNORE INTO market_tree (market_group_id, parent_group_id, en_name, zh_name) VALUES (?, ?, ?, ?)",
            [
                (1, None, "Ships", "飞船"),
                (2, None, "Minerals", "基础矿物"),
            ],
        )
        ref_conn.executemany(
            "INSERT OR IGNORE INTO item "
            "(type_id, en_name, zh_name, group_id, en_group_name, zh_group_name, "
            "market_group_id, en_market_group_name, zh_market_group_name, volume, portion_size, category_id, meta_group_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (34, "Tritanium", "三钛合金", 18, "Mineral", "矿物", 2, "Minerals", "基础矿物", 0.01, 1, 4, 1),
                (35, "Pyerite", "类银超金属", 18, "Mineral", "矿物", 2, "Minerals", "基础矿物", 0.01, 1, 4, 1),
                (587, "Rifter", "裂谷级", 25, "Frigate", "护卫舰", 1, "Ships", "飞船", 27289.0, 1, 6, 1),
                (
                    687,
                    "Rifter Blueprint",
                    "裂谷级蓝图",
                    105,
                    "Frigate Blueprint",
                    "护卫舰蓝图",
                    None,
                    "",
                    "",
                    0.01,
                    1,
                    9,
                    1,
                ),
            ],
        )
        ref_conn.executemany(
            "INSERT OR IGNORE INTO industry_system_costs (solar_system_id, activity, cost_index) VALUES (?, ?, ?)",
            [
                (30000142, "manufacturing", 0.05),
                (30002053, "manufacturing", 0.03),
            ],
        )
        ref_conn.commit()
    finally:
        ref_conn.close()
    getrigdata.init_db(str(ref_db))

    bp_conn = sqlite3.connect(str(db_dir / "blueprint.db"), timeout=30.0)
    try:
        bp_conn.execute("PRAGMA user_version = 3")
        bp_conn.executescript(getblueprints.CREATE_TABLES_SQL)
        for idx_sql in blueprint_index_sql():
            bp_conn.execute(idx_sql)
        bp_conn.execute(
            "INSERT OR IGNORE INTO blueprint_products "
            "(blueprint_type_id, activity, product_type_id, quantity, probability) VALUES (687, 'manufacturing', 587, 1, 1.0)"
        )
        bp_conn.execute(
            "INSERT OR IGNORE INTO blueprint_activities "
            "(blueprint_type_id, activity, time, max_production_limit) VALUES (687, 'manufacturing', 1200, 10)"
        )
        bp_conn.executemany(
            "INSERT OR IGNORE INTO blueprint_materials "
            "(blueprint_type_id, activity, material_type_id, quantity, wastefactor) VALUES (?, ?, ?, ?, ?)",
            [
                (687, "manufacturing", 34, 24000, 10),
                (687, "manufacturing", 35, 6000, 10),
            ],
        )
        bp_conn.commit()
    finally:
        bp_conn.close()

    mkt_conn = sqlite3.connect(str(db_dir / "market.db"), timeout=30.0)
    try:
        mkt_conn.execute(f"PRAGMA user_version = {DB_SCHEMA_VERSIONS['mkt']}")
        mkt_conn.execute(getprices.MARKET_PRICES_DDL)
        mkt_conn.execute(getprices.MARKET_VOLUME_SNAPSHOTS_DDL)
        mkt_conn.execute(PRICE_HISTORY_DDL)
        mkt_conn.execute(getprices.GLOBAL_PRICE_DDL)
        mkt_conn.executemany(
            "INSERT OR IGNORE INTO market_prices "
            "(type_id, region_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume, fetch_time) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (34, 10000002, 4.2, 4.5, 4.3, 4000000, 5000000, "2026-12-29T00:00:00"),
                (35, 10000002, 11.2, 12.0, 11.5, 1500000, 2000000, "2026-12-29T00:00:00"),
                (587, 10000002, 410000.0, 450000.0, 430000.0, 80, 120, "2026-12-29T00:00:00"),
            ],
        )
        mkt_conn.commit()
    finally:
        mkt_conn.close()

    init_fresh_user_db(db_dir / "user.db")


def _seed_onboarding_done(app_root: Path, demo_lang: str = "zh-CN") -> None:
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
    existing["language"] = demo_lang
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

        parameterized_gets = [
            "/api/contracts?region_id=10000002",
            "/api/contracts/regions",
            "/api/commerce/hauling/scan?src_region=Jita&dst_region=Amarr&strategy=hub_seeding&limit=50",
            "/api/trade/rank?from_region=10000002&to_region=10000042",
            "/api/trade/market-tree",
            "/api/hangars",
            "/api/blueprints",
            "/api/industry/plans",
            "/api/market-monitor/overview",
        ]
        for get_url in parameterized_gets:
            resp = client.get(get_url)
            if resp.status_code >= 500:
                failures.append(f"GET {get_url} -> {resp.status_code}: {resp.text[:200]}")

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
    demo_lang = os.environ.get("EVE_DEMO_LANG", "zh-CN").strip() or "zh-CN"
    temp_root = Path(tempfile.mkdtemp(prefix="eve-e2e-")).resolve()
    icons_linked = False
    os.environ["EVE_ASSISTANT_APP_ROOT"] = str(temp_root)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    try:
        src_ref = ROOT / "database" / "reference.db"
        src_bp = ROOT / "database" / "blueprint.db"
        if not force_synthetic and src_ref.exists() and src_bp.exists():
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "build_demo_data.py"),
                    "--root",
                    str(temp_root),
                    "--lang",
                    demo_lang,
                ],
                cwd=ROOT,
                check=False,
            )
            if proc.returncode != 0:
                print("⚠️ build_demo_data.py 失败，回退至最小合成库", file=sys.stderr)
                shutil.rmtree(temp_root / "database", ignore_errors=True)
                _bootstrap_minimal_dbs(temp_root)
        else:
            _bootstrap_minimal_dbs(temp_root)

        src_icons = ROOT / "data" / "caches" / "icons"
        dst_icons = temp_root / "data" / "caches" / "icons"
        icons_linked = False
        if src_icons.is_dir():
            if _is_junction(dst_icons):
                os.rmdir(dst_icons)
            elif dst_icons.is_symlink():
                dst_icons.unlink()
            elif dst_icons.is_dir():
                shutil.rmtree(dst_icons, ignore_errors=True)
            elif dst_icons.exists():
                dst_icons.unlink()
            dst_icons.parent.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                link_proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(dst_icons), str(src_icons)],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                if link_proc.returncode != 0:
                    err_msg = (link_proc.stderr or link_proc.stdout or "").strip()
                    print(f"⚠️ 创建图标目录联结失败 (rc={link_proc.returncode}): {err_msg}", file=sys.stderr)
            else:
                os.symlink(str(src_icons), str(dst_icons), target_is_directory=True)
            icons_linked = dst_icons.exists()

        from api.routes.inventory.schemas import _ensure_tables as ensure_inventory_tables
        from core.container import get_container
        from services.infra.schema_migrations import ensure_all_schemas

        ensure_all_schemas()
        get_container().plan_repo.ensure_table()
        ensure_inventory_tables()
        _seed_onboarding_done(temp_root, demo_lang=demo_lang)

        from api.app import create_app

        app = create_app(web_dist=ROOT / "web" / "dist")
        if args.smoke_check:
            return _run_api_smoke_check(app)

        import uvicorn

        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    finally:
        dst_icons = temp_root / "data" / "caches" / "icons"
        if icons_linked and (dst_icons.exists() or dst_icons.is_symlink() or _is_junction(dst_icons)):
            try:
                if dst_icons.is_symlink():
                    dst_icons.unlink()
                elif _is_junction(dst_icons):
                    os.rmdir(dst_icons)
                else:
                    # 非联结且非符号链接时仅移除临时空/本地目录，严禁跨联结删除源图标库
                    os.rmdir(dst_icons)
            except OSError:
                pass
        if not dst_icons.exists() and not dst_icons.is_symlink() and not _is_junction(dst_icons):
            shutil.rmtree(temp_root, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
