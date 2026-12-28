"""跨区跑商星门表为空回归测试：路由兜底与本地种子库自动补全。"""

from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

import pytest

from core.constants import TRADE_HUB_SYSTEM_IDS
from services.infra import seed_bootstrap
from services.market import logistics


def _create_ref_db(path: Path, *, items: int, systems: int, stargates: int, regions: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY)")
        conn.execute(
            "CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, security REAL, solar_system_name TEXT)"
        )
        conn.execute(
            "CREATE TABLE stargate (stargate_id INTEGER PRIMARY KEY, solar_system_id INTEGER, destination_system_id INTEGER)"
        )
        conn.execute("CREATE TABLE region (region_id INTEGER PRIMARY KEY)")
        if items:
            conn.executemany("INSERT INTO item VALUES (?)", [(i,) for i in range(1, items + 1)])
        if systems:
            conn.executemany(
                "INSERT INTO solar_system VALUES (?, ?, ?)",
                [(30000000 + i, 0.9, f"Sys-{i}") for i in range(1, systems + 1)],
            )
        if stargates:
            conn.executemany(
                "INSERT INTO stargate VALUES (?, ?, ?)",
                [(50000000 + i, 30000001, 50000001) for i in range(1, stargates + 1)],
            )
        if regions:
            conn.executemany("INSERT INTO region VALUES (?)", [(10000000 + i,) for i in range(1, regions + 1)])
        conn.commit()
    finally:
        conn.close()


def _create_bp_db(path: Path, *, products: int = 1200) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("CREATE TABLE blueprint_products (blueprint_id INTEGER, product_id INTEGER)")
        conn.executemany("INSERT INTO blueprint_products VALUES (?, ?)", [(i, i) for i in range(1, products + 1)])
        conn.commit()
    finally:
        conn.close()


def test_compute_safe_route_falls_back_to_hub_distances_when_gate_graph_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(logistics, "_load_gate_graph", lambda: ({}, {}))
    res = logistics.compute_safe_route(TRADE_HUB_SYSTEM_IDS["Jita"], TRADE_HUB_SYSTEM_IDS["Amarr"], highsec_only=True)
    assert res["jumps"] == logistics.TRADE_HUB_DISTANCES[("Jita", "Amarr")]
    assert res["jumps"] is not None and res["jumps"] > 0
    assert res.get("fallback") is True

    unknown = logistics.compute_safe_route(30009998, 30009999, highsec_only=True)
    assert unknown["jumps"] is None


def test_try_repair_incomplete_ref_from_local_seed_restores_stargate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target_ref = tmp_path / "database" / "reference.db"
    target_bp = tmp_path / "database" / "blueprint.db"
    _create_ref_db(target_ref, items=50_005, systems=1_005, stargates=0, regions=0)
    _create_bp_db(target_bp, products=1_200)

    seed_ref = tmp_path / "seed_src" / "reference.db"
    seed_bp = tmp_path / "seed_src" / "blueprint.db"
    _create_ref_db(seed_ref, items=50_005, systems=1_005, stargates=5_005, regions=60)
    _create_bp_db(seed_bp, products=1_200)
    seed_zip = tmp_path / "seed" / "sde-seed.zip"
    seed_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(seed_zip, "w") as zf:
        zf.write(seed_ref, arcname="reference.db")
        zf.write(seed_bp, arcname="blueprint.db")

    cleared = {"count": 0}
    monkeypatch.setattr(seed_bootstrap, "reference_db_path", lambda: str(target_ref))
    monkeypatch.setattr(seed_bootstrap, "blueprint_db_path", lambda: str(target_bp))
    monkeypatch.setattr(seed_bootstrap, "find_local_seed_zip", lambda: seed_zip)
    monkeypatch.setattr(logistics, "clear_gate_cache", lambda: cleared.__setitem__("count", cleared["count"] + 1))

    repaired = seed_bootstrap.try_repair_incomplete_ref_from_local_seed()
    assert repaired is True
    assert cleared["count"] >= 1

    conn = sqlite3.connect(str(target_ref))
    try:
        assert conn.execute("SELECT COUNT(*) FROM stargate").fetchone()[0] == 5_005
        assert conn.execute("SELECT COUNT(*) FROM region").fetchone()[0] == 60
    finally:
        conn.close()
