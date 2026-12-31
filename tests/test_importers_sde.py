"""SDE 缓存、宇宙解析、区域回填与静态数据加载器测试。"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sqlite3
import time
import zipfile
from unittest.mock import AsyncMock, patch

import aiosqlite
import pytest
import yaml

from services.importers import getblueprints, sde_cache, sde_loader
from services.importers.sde_cache import (
    _universe_cache_has_names,
    clear_yaml_cache,
    ensure_universe_cache,
    load_yaml,
)
from services.importers.sde_loader import (
    initialize_database as init_sde_db,
)
from services.importers.sde_loader import (
    write_meta_groups,
    write_universe,
)


def _mini_universe_zip() -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "universe/eve/10000001/1000000001/30000142/solarsystem.yaml",
            "solarSystemID: 30000142\nsecurity: 0.9\nconstellationID: 1000000001\nregionID: 10000001\n"
            "stargates:\n  50000101:\n    destination: 30000143\n  50000102:\n    destination: 30000150\n",
        )
        zf.writestr("universe/eve/10000001/1000000001/region.yaml", "regionID: 10000001\n")
        zf.writestr("universe/eve/10000001/1000000001/constellation.yaml", "constellationID: 1000000001\n")
        zf.writestr(
            "bsd/invNames.yaml",
            "- itemID: 10000001\n  itemName: The Forge\n- itemID: 1000000001\n  itemName: Perimeter\n- itemID: 30000142\n  itemName: Jita\n",
        )
    buf.seek(0)
    return buf


def _mini_geo_zip(tmp_path) -> str:
    path = tmp_path / "sde_mini.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("universe/eve/10000002/region.yaml", yaml.safe_dump({"regionID": 10000002}))
        zf.writestr("universe/eve/10000002/20000020/constellation.yaml", yaml.safe_dump({"constellationID": 20000020}))
        zf.writestr("universe/eve/10000002/20000020/Jita/solarsystem.yaml", yaml.safe_dump({"solarSystemID": 30000142}))
        zf.writestr("universe/eve/10000003/region.yaml", yaml.safe_dump({"regionID": 10000003}))
        zf.writestr("universe/eve/10000003/20000021/constellation.yaml", yaml.safe_dump({"constellationID": 20000021}))
        zf.writestr(
            "universe/eve/10000003/20000021/OldManStar/solarsystem.yaml", yaml.safe_dump({"solarSystemID": 30000001})
        )
        zf.writestr("universe/eve/10000004/region.yaml", yaml.safe_dump({"regionID": 10000004}))
        zf.writestr(
            "universe/eve/10000004/20000022/Mystery/solarsystem.yaml", yaml.safe_dump({"solarSystemID": 30000999})
        )
        zf.writestr("universe/abyssal/12000001/region.yaml", yaml.safe_dump({"regionID": 12000001}))
        zf.writestr(
            "universe/abyssal/12000001/22000001/constellation.yaml", yaml.safe_dump({"constellationID": 22000001})
        )
        zf.writestr(
            "universe/abyssal/12000001/22000001/32000001/solarsystem.yaml", yaml.safe_dump({"solarSystemID": 32000001})
        )
        zf.writestr("universe/landmarks/landmarks.yaml", yaml.safe_dump({"1": {"x": 1}}))
    return str(path)


class TestSdeCache:
    def test_yaml_memory_and_disk_cache(self, tmp_path, monkeypatch):
        (tmp_path / "test.yaml").write_text("key: value", encoding="utf-8")
        from services.importers import sde_constants

        monkeypatch.setattr(sde_constants, "cache_path", lambda name: str(tmp_path / name))
        monkeypatch.setattr(sde_constants, "_DISK_CACHE_SIZE_THRESHOLD", 0)
        clear_yaml_cache()
        assert load_yaml("nonexistent.yaml") == {}

        calls = {"n": 0}
        real_load = yaml.load

        def counting_load(stream, Loader=None):
            calls["n"] += 1
            return real_load(stream, Loader=Loader)

        with patch("services.importers.sde_constants.yaml.load", side_effect=counting_load):
            first = load_yaml("test.yaml")
            second = load_yaml("test.yaml")
            assert first is second and calls["n"] == 1
            assert (tmp_path / "test.json").exists()
            clear_yaml_cache()
            third = load_yaml("test.yaml")
            assert third == first and calls["n"] == 1  # 命中 json 缓存
            future = time.time() + 10
            os.utime(tmp_path / "test.yaml", (future, future))
            clear_yaml_cache()
            load_yaml("test.yaml")
            assert calls["n"] == 2  # mtime 更新后重解析
        clear_yaml_cache()

    def test_universe_parsing_and_self_heal(self, tmp_path, monkeypatch):
        zip_path = tmp_path / "mini_sde.zip"
        zip_path.write_bytes(_mini_universe_zip().getvalue())
        name_map = sde_cache._build_name_map(str(zip_path))
        assert name_map[30000142] == "Jita"

        regions, consts, systems, stargates = sde_cache._parse_universe_chunk(
            [
                "universe/eve/10000001/1000000001/region.yaml",
                "universe/eve/10000001/1000000001/constellation.yaml",
                "universe/eve/10000001/1000000001/30000142/solarsystem.yaml",
            ],
            str(zip_path),
            name_map,
        )
        assert regions[0]["region_name"] == "The Forge"
        assert consts[0]["constellation_name"] == "Perimeter"
        assert systems[0]["solar_system_name"] == "Jita" and systems[0]["security"] == 0.9
        assert sorted(g["destination_system_id"] for g in stargates) == [30000143, 30000150]

        assert _universe_cache_has_names([{"solar_system_name": ""}, {"solar_system_name": None}]) is False
        assert _universe_cache_has_names([{"solar_system_name": ""}, {"solar_system_name": "Jita"}]) is True

        cache_file = tmp_path / "universe_data.json"
        cache_file.write_text(
            json.dumps(
                {
                    "regions": [],
                    "constellations": [],
                    "systems": [{"solar_system_id": 30000142, "solar_system_name": ""}],
                    "stargates": [],
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr("services.importers.sde_constants.UNIVERSE_CACHE_PATH", str(cache_file))
        monkeypatch.setattr("services.importers.sde_constants.SDE_ZIP_PATH", str(zip_path))
        monkeypatch.setattr("services.importers.sde_download.ensure_sde_cache", AsyncMock(return_value=None))
        _, _, systems_healed, _ = asyncio.run(ensure_universe_cache())
        assert [s for s in systems_healed if s["solar_system_id"] == 30000142][0]["solar_system_name"] == "Jita"

    def test_manifest_and_source_selection(self, tmp_path, monkeypatch):
        from services.importers import sde_constants

        monkeypatch.setattr(sde_constants, "CACHE_DIR", str(tmp_path))
        monkeypatch.setattr(sde_constants, "cache_path", lambda name: str(tmp_path / name))
        monkeypatch.setattr(sde_constants, "MANIFEST_PATH", str(tmp_path / "manifest.json"))
        zip_path = tmp_path / "sde.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            for fname in sde_cache.YAML_FILES:
                zf.writestr(f"fsd/{sde_cache.ZIP_LOOKUP.get(fname, fname)}", "key: value")
        monkeypatch.setattr(sde_constants, "SDE_ZIP_PATH", str(zip_path))

        for fname in sde_cache.YAML_FILES:
            (tmp_path / fname).write_text("key: value", encoding="utf-8")
        assert sde_cache._all_cached() is False
        assert sde_cache._backfill_manifest_from_zip() is True and sde_cache._all_cached() is True

        (tmp_path / sorted(sde_cache.YAML_FILES)[0]).write_text("", encoding="utf-8")
        assert sde_cache._all_cached() is False

        assert sde_cache.cached_sde_build() is None
        sde_cache._write_manifest(build=3607705)
        assert sde_cache.cached_sde_build() == 3607705
        assert sde_cache.is_sde_stale(3607706, 3607705) is True
        assert sde_cache.is_sde_stale(3607705, 3607705) is False
        assert sde_cache.is_sde_stale(None, None) is False

        monkeypatch.setenv(sde_cache.SDE_SOURCE_ENV, "static-data")
        assert sde_cache._all_cached() is False  # 换源后旧缓存失效
        assert sde_cache.sde_source() == "static-data"
        monkeypatch.setenv(sde_cache.SDE_SOURCE_ENV, "bogus")
        assert sde_cache.sde_source() == "legacy"

    def test_flat_name_map_and_zip_layout(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("types.yaml", "1: {}\n")
            zf.writestr("npcStations.yaml", "1: {}\n")
            zf.writestr("mapRegions.yaml", "10000001:\n  name:\n    en: Derelik\n    zh: 德勒里克\n")
            zf.writestr("mapConstellations.yaml", "20000001:\n  name:\n    en: San Matar\n")
            zf.writestr(
                "mapSolarSystems.yaml",
                "30000001:\n  regionID: 10000001\n  constellationID: 20000001\n  securityStatus: 0.9\n  name:\n    en: Tanoo\n",
            )
        buf.seek(0)
        with zipfile.ZipFile(buf) as zf:
            assert sde_cache._zip_layout_source(zf) == "static-data"
            assert sde_cache._zip_member_name(zf, "typeIDs.yaml", "static-data") == "types.yaml"
            assert sde_cache._zip_member_name(zf, "staStations.yaml", "static-data") == "npcStations.yaml"
            mapping = sde_cache._flat_name_map(zf)
            systems = sde_cache._flat_zip_systems(zf)
        assert (mapping[10000001], mapping[20000001], mapping[30000001]) == ("Derelik", "San Matar", "Tanoo")
        assert systems[0]["solar_system_id"] == 30000001 and systems[0]["region_id"] == 10000001


class TestSdeLoaderAndRegion:
    @pytest.mark.asyncio
    async def test_write_meta_groups_and_station_name_protection(self, tmp_path):
        db_path = str(tmp_path / "reference.db")
        async with aiosqlite.connect(db_path) as db:
            await db.execute(
                "CREATE TABLE item (type_id INTEGER PRIMARY KEY, en_name TEXT, zh_name TEXT, meta_group_id INTEGER)"
            )
            for tid in (12345, 12346, 12347):
                await db.execute("INSERT INTO item (type_id, en_name) VALUES (?, ?)", (tid, f"Item_{tid}"))
            await db.commit()

        yaml_map = {
            "metaGroups.yaml": {
                "1": {"nameID": {"en": "Tech I", "zh": "科技 I"}},
                "2": {"nameID": {"en": "Tech II", "zh": "科技 II"}},
            },
            "typeIDs.yaml": {"12345": {"metaGroupID": 1}, "12346": {"metaGroupID": 2}, "12347": {}},
            "staStations.yaml": {
                60000004: {"solarSystemID": 30002780, "operationID": 26, "typeID": 1531, "ownerID": 1000002},
                60000005: {"solarSystemID": 30000142, "operationID": 26, "typeID": 1531, "ownerID": 1000003},
            },
            "stationServices.yaml": {1: {"serviceName": {"en": "Bounty"}}},
            "stationOperations.yaml": {26: {"name": {"en": "Caldari Navy", "zh": "加达里海军"}, "services": [1]}},
        }

        async def fake_load(name):
            return yaml_map.get(name, {})

        with (
            patch("services.importers.sde_loader.DATABASE_PATH", db_path),
            patch("services.importers.sde_loader_universe.DATABASE_PATH", db_path),
            patch("services.importers.sde_loader.load_yaml_async", side_effect=fake_load),
            patch("services.importers.sde_loader_universe.load_yaml_async", side_effect=fake_load),
        ):
            await init_sde_db()
            await write_meta_groups()
            await write_meta_groups()
            conn = sqlite3.connect(db_path)
            conn.execute(
                "INSERT INTO station (station_id, station_name, solar_system_id) VALUES (60000004, '旧站名不要被清空', 30000142)"
            )
            conn.commit()
            conn.close()
            await sde_loader.write_stations()

        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT * FROM meta_group ORDER BY meta_group_id").fetchall() == [
            (1, "Tech I", "科技 I"),
            (2, "Tech II", "科技 II"),
        ]
        assert conn.execute("SELECT type_id, meta_group_id FROM item ORDER BY type_id").fetchall() == [
            (12345, 1),
            (12346, 2),
            (12347, None),
        ]
        kept = conn.execute(
            "SELECT station_name, solar_system_id, operation_id, station_type_id, corporation_id FROM station WHERE station_id = 60000004"
        ).fetchone()
        unnamed = conn.execute("SELECT station_name FROM station WHERE station_id = 60000005").fetchone()
        conn.close()
        assert kept == ("旧站名不要被清空", 30002780, 26, 1531, 1000002)
        assert unnamed == ("",)

    @pytest.mark.asyncio
    async def test_write_universe_repairs_empty_and_skips_present(self, tmp_path):
        db_path = str(tmp_path / "ref_u.db")
        async with aiosqlite.connect(db_path) as db:
            await db.execute(
                "CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, region_id INTEGER, constellation_id INTEGER, security REAL)"
            )
            await db.execute("INSERT INTO solar_system (solar_system_id, solar_system_name) VALUES (30000142, '')")
            await db.commit()

        fake = (
            [],
            [],
            [
                {
                    "solar_system_id": 30000142,
                    "solar_system_name": "Jita",
                    "region_id": 10000002,
                    "constellation_id": 20000020,
                    "security": 0.9,
                }
            ],
            [],
        )
        with (
            patch("services.importers.sde_loader_universe.DATABASE_PATH", db_path),
            patch(
                "services.importers.sde_loader_universe.ensure_universe_cache", new=AsyncMock(return_value=fake)
            ) as m,
        ):
            await write_universe()
            await write_universe()
        assert m.await_count == 1
        conn = sqlite3.connect(db_path)
        assert (
            conn.execute("SELECT solar_system_name FROM solar_system WHERE solar_system_id=30000142").fetchone()[0]
            == "Jita"
        )
        conn.close()

    def test_load_universe_geo_and_idempotent_backfill(self, tmp_path):
        zip_path = _mini_geo_zip(tmp_path)
        geo = sde_cache.load_universe_geo(zip_path, {"Jita": 30000142, "Old Man Star": 30000001})
        assert geo[30000142] == (10000002, 20000020)
        assert geo[30000001] == (10000003, 20000021)
        assert geo[30000999] == (10000004, None)
        assert geo[32000001] == (12000001, 22000001)

        conn = sqlite3.connect(":memory:")
        conn.execute(
            "CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, solar_system_name TEXT, region_id INTEGER, constellation_id INTEGER, security REAL)"
        )
        conn.executemany(
            "INSERT INTO solar_system VALUES (?, ?, ?, ?, 0.0)",
            [
                (30000142, "Jita", None, None),
                (30000001, "Old Man Star", None, None),
                (30000200, "Filled", 10000002, 20000020),
                (999999, "Unknown", None, None),
            ],
        )

        def existing():
            return [
                (int(r[0]), r[1], r[2])
                for r in conn.execute("SELECT solar_system_id, region_id, constellation_id FROM solar_system")
            ]

        rows = sde_loader._region_backfill_rows(existing(), geo)
        assert len(rows) == 2
        conn.executemany(sde_loader._SYSTEM_GEO_UPDATE_SQL, rows)
        got = {
            int(r[0]): (r[1], r[2])
            for r in conn.execute("SELECT solar_system_id, region_id, constellation_id FROM solar_system")
        }
        assert got == {
            30000142: (10000002, 20000020),
            30000001: (10000003, 20000021),
            30000200: (10000002, 20000020),
            999999: (None, None),
        }
        assert sde_loader._region_backfill_rows(existing(), geo) == []

    @pytest.mark.asyncio
    async def test_region_zh_column_helper_idempotent(self):
        async with aiosqlite.connect(":memory:") as db:
            await db.execute("CREATE TABLE region (region_id INTEGER PRIMARY KEY, region_name TEXT)")
            assert await sde_loader._ensure_region_zh_column(db) is True
            cols = {r[1] for r in await (await db.execute("PRAGMA table_info(region)")).fetchall()}
            assert "zh_name" in cols
            assert await sde_loader._ensure_region_zh_column(db) is False


def test_sde_cache_json_zip_validation_and_https_enforced(tmp_path, monkeypatch):
    monkeypatch.setenv(sde_cache.SDE_ZIP_URL_ENV, "http://insecure.example.com/sde.zip")
    with pytest.raises(ValueError, match="https://"):
        sde_cache._resolve_sde_zip_url_sync()

    from services.importers import sde_constants

    monkeypatch.setattr(sde_constants, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(sde_constants, "_DISK_CACHE_SIZE_THRESHOLD", 0)
    sde_cache.clear_yaml_cache()

    yaml_file = tmp_path / "sample.yaml"
    yaml_file.write_text("34:\n  name: Tritanium\n", encoding="utf-8")
    loaded = sde_cache.load_yaml("sample.yaml")
    assert loaded[34]["name"] == "Tritanium"
    assert (tmp_path / "sample.json").exists()
    assert not (tmp_path / "sample.pkl").exists()

    sde_cache.clear_yaml_cache()
    loaded_from_json = sde_cache.load_yaml("sample.yaml")
    assert loaded_from_json == loaded

    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("blueprints.yaml", "A" * 200_000)

    monkeypatch.setattr(sde_constants, "_MAX_ZIP_COMPRESSION_RATIO", 5)
    with zipfile.ZipFile(bomb_zip, "r") as zf:
        with pytest.raises(ValueError, match="压缩比过高"):
            sde_cache.extract_zip_member_atomic(zf, "blueprints.yaml", str(tmp_path / "out.yaml"))

    monkeypatch.setattr(sde_constants, "_MAX_ZIP_COMPRESSION_RATIO", 10000)
    monkeypatch.setattr(getblueprints, "SDE_ZIP_PATH", str(bomb_zip))
    monkeypatch.setattr(getblueprints, "CACHE_FILE", str(tmp_path / "bp.yaml"))
    out_path = getblueprints._extract_blueprints_yaml()
    assert (tmp_path / "bp.yaml").exists()
    assert out_path == str(tmp_path / "bp.yaml")
