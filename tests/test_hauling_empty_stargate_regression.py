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
    from services.market import logistics_routing as lr

    monkeypatch.setattr(lr, "_load_gate_graph", lambda: ({}, {}))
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


def test_ensure_universe_cache_and_write_universe_persist_regions_and_stargates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    from contextlib import asynccontextmanager

    import aiosqlite

    from services.importers import sde_cache, sde_loader

    zip_path = tmp_path / "sde.zip"
    cache_path = tmp_path / "universe_data.json"
    db_path = tmp_path / "reference.db"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("universe/eve/TheForge/region.yaml", "regionID: 10000002\n")
        zf.writestr("universe/eve/TheForge/Kimotoro/constellation.yaml", "constellationID: 20000020\n")
        zf.writestr(
            "universe/eve/TheForge/Kimotoro/Jita/solarsystem.yaml",
            "solarSystemID: 30000142\nsecurity: 0.9459\nstargates:\n  50001248:\n    destination: 50001249\n",
        )
        zf.writestr(
            "universe/eve/TheForge/Kimotoro/Perimeter/solarsystem.yaml",
            "solarSystemID: 30000144\nsecurity: 0.9074\nstargates:\n  50001249:\n    destination: 50001248\n",
        )

    async def _noop_cache(_progress_cb=None) -> None:
        return None

    from services.importers import sde_constants, sde_download, sde_universe

    monkeypatch.setattr(sde_constants, "SDE_ZIP_PATH", str(zip_path))
    monkeypatch.setattr(sde_constants, "UNIVERSE_CACHE_PATH", str(cache_path))
    monkeypatch.setattr(sde_download, "ensure_sde_cache", _noop_cache)
    monkeypatch.setattr(
        sde_universe,
        "_build_name_map",
        lambda _p: {10000002: "The Forge", 30000142: "Jita", 30000144: "Perimeter"},
    )

    @asynccontextmanager
    async def _fake_ref_db():
        async with aiosqlite.connect(str(db_path)) as conn:
            await conn.execute("CREATE TABLE IF NOT EXISTS region (region_id INTEGER PRIMARY KEY, region_name TEXT)")
            await conn.execute(
                "CREATE TABLE IF NOT EXISTS solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, region_id INTEGER, constellation_id INTEGER, security REAL)"
            )
            await conn.execute(
                "CREATE TABLE IF NOT EXISTS stargate (stargate_id INTEGER PRIMARY KEY, solar_system_id INTEGER, destination_system_id INTEGER)"
            )
            yield conn

    from services.importers import sde_loader_universe

    monkeypatch.setattr(sde_loader_universe, "_ref_db", _fake_ref_db)
    monkeypatch.setattr(sde_loader_universe, "ensure_universe_cache", sde_cache.ensure_universe_cache)

    regions, _const, systems, stargates = asyncio.run(sde_cache.ensure_universe_cache())
    assert len(regions) == 1 and regions[0]["region_id"] == 10000002
    assert len(systems) == 2
    assert len(stargates) == 2

    asyncio.run(sde_loader.write_universe())
    conn = sqlite3.connect(str(db_path))
    try:
        assert conn.execute("SELECT COUNT(*) FROM region").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM solar_system").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM stargate").fetchone()[0] == 2
    finally:
        conn.close()
