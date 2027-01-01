"""选品持仓感知与产线对账差异忽略持久化回归测试。"""

from __future__ import annotations

import shutil
import tempfile
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.industry import esi_jobs as esi_jobs_route
from api.routes.inventory import assets as inv_assets_route
from services.industry import esi_job_sync_service as sync_svc
from services.infra import user_settings
from services.storage import inventory_awareness as aware_svc


def test_reconcile_diff_ignore_persistence_and_clear():
    """忽略对账差异后 reconcile_with_local 应过滤该条目，清空后可恢复。"""
    sync_svc.clear_ignored_reconcile_diffs()
    jobs = [
        {
            "job_id": 9001,
            "product_type_id": 34,
            "blueprint_type_id": 34,
            "product_name": "Tritanium",
            "activity_id": 1,
            "status": "active",
        }
    ]
    local_plans = [
        {
            "id": 77,
            "product_type_id": 587,
            "product_name": "Rifter",
            "status": "in_progress",
        }
    ]
    diffs_before = sync_svc.reconcile_with_local(jobs, local_plans, {})
    assert len(diffs_before) == 2
    target = next(d for d in diffs_before if d["kind"] == "local_only")
    assert target["diff_key"] == "local_only:77:0"

    sync_svc.ignore_reconcile_diff(target["diff_key"])
    diffs_after = sync_svc.reconcile_with_local(jobs, local_plans, {})
    assert len(diffs_after) == 1
    assert diffs_after[0]["kind"] == "esi_only"

    sync_svc.clear_ignored_reconcile_diffs(target["diff_key"])
    diffs_restored = sync_svc.reconcile_with_local(jobs, local_plans, {})
    assert len(diffs_restored) == 2


def test_inventory_awareness_aggregation_and_cache_invalidation(monkeypatch):
    """聚合库存、在售/在买挂单与在产数量，并验证去重与缓存失效。"""
    from services.infra.database_manager import DB_PATH_MAP, DatabaseManager, get_db
    from tests.conftest import _create_temp_databases

    tmpdir = tempfile.mkdtemp(prefix="eve_aware_")
    db_paths = _create_temp_databases(tmpdir)
    saved = dict(DB_PATH_MAP)
    DB_PATH_MAP.update(db_paths)
    db = DatabaseManager()
    monkeypatch.setattr(aware_svc, "get_container", lambda: SimpleNamespace(db=db))
    user_settings.set_include_corp_wallet(True)
    aware_svc.invalidate_inventory_awareness_cache()

    try:
        with db.connect("user") as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS inventory_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    hangar_id INTEGER,
                    type_id INTEGER,
                    quantity INTEGER
                );
                CREATE TABLE IF NOT EXISTS open_orders (
                    order_id INTEGER PRIMARY KEY,
                    is_buy INTEGER DEFAULT 0,
                    volume_remain INTEGER DEFAULT 0,
                    type_id INTEGER DEFAULT 0,
                    is_corp INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS production_plans (
                    id INTEGER PRIMARY KEY,
                    product_type_id INTEGER,
                    runs INTEGER,
                    parallels INTEGER,
                    status TEXT
                );
                CREATE TABLE IF NOT EXISTS esi_industry_jobs (
                    job_id INTEGER PRIMARY KEY,
                    product_type_id INTEGER,
                    blueprint_type_id INTEGER,
                    runs INTEGER,
                    activity_id INTEGER,
                    status TEXT,
                    source TEXT
                );
                CREATE TABLE IF NOT EXISTS plan_esi_job_bindings (
                    plan_id INTEGER,
                    job_id INTEGER
                );
                INSERT INTO inventory_items (hangar_id, type_id, quantity) VALUES (1, 587, 5);
                INSERT INTO open_orders (order_id, is_buy, volume_remain, type_id, is_corp) VALUES (1, 0, 2, 587, 0);
                INSERT INTO open_orders (order_id, is_buy, volume_remain, type_id, is_corp) VALUES (2, 1, 3, 587, 0);
                INSERT INTO production_plans (id, product_type_id, runs, parallels, status) VALUES (10, 587, 4, 2, 'in_progress');
                INSERT INTO esi_industry_jobs (job_id, product_type_id, blueprint_type_id, runs, activity_id, status, source)
                    VALUES (501, 587, 588, 4, 1, 'active', 'personal');
                INSERT INTO esi_industry_jobs (job_id, product_type_id, blueprint_type_id, runs, activity_id, status, source)
                    VALUES (502, 587, 588, 6, 1, 'active', 'personal');
                INSERT INTO plan_esi_job_bindings (plan_id, job_id) VALUES (10, 501);
                """
            )
            conn.commit()

        data = aware_svc.get_inventory_awareness(force=True)
        entry = data[587]
        assert entry["on_hand_qty"] == 5
        assert entry["active_sell_qty"] == 2
        assert entry["active_buy_qty"] == 3
        assert entry["in_production_qty"] == 14

        with db.connect("user") as conn:
            conn.execute("UPDATE inventory_items SET quantity = 9 WHERE type_id = 587")
            conn.commit()
        assert aware_svc.get_inventory_awareness()[587]["on_hand_qty"] == 5
        aware_svc.invalidate_inventory_awareness_cache()
        assert aware_svc.get_inventory_awareness()[587]["on_hand_qty"] == 9
    finally:
        aware_svc.invalidate_inventory_awareness_cache()
        DB_PATH_MAP.clear()
        DB_PATH_MAP.update(saved)
        get_db().close_all()
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_awareness_and_ignore_diff_routes(monkeypatch):
    """验证 /api/inventory/awareness 与 /api/industry/esi-jobs/ignore-diff 路由契约。"""
    monkeypatch.setattr(
        aware_svc,
        "get_inventory_awareness",
        lambda: {34: {"on_hand_qty": 100, "active_sell_qty": 10, "active_buy_qty": 0, "in_production_qty": 0}},
    )
    app = FastAPI()
    app.include_router(inv_assets_route.router, prefix="/api/inventory")
    app.include_router(esi_jobs_route.router, prefix="/api/industry")
    client = TestClient(app)

    res = client.get("/api/inventory/awareness")
    assert res.status_code == 200
    assert res.json()["items"]["34"]["on_hand_qty"] == 100

    post = client.post("/api/industry/esi-jobs/ignore-diff", json={"kind": "local_only", "plan_ids": [42]})
    assert post.status_code == 200
    assert post.json()["ok"] is True
    assert "local_only:42:0" in post.json()["ignored_keys"]

    dele = client.delete("/api/industry/esi-jobs/ignore-diff?diff_key=local_only:42:0")
    assert dele.status_code == 200
    assert "local_only:42:0" not in dele.json()["ignored_keys"]
