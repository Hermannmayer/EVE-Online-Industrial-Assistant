"""采集器（SDE/物品/蓝图/合同/价格/历史/图标/植入体/改装件）核心测试。"""

from __future__ import annotations

import asyncio
import io
import json
import os
import sqlite3
import time
import zipfile
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import aiosqlite
import pytest
import yaml

from services.importers import getblueprints, getcontracts, getitems, getprices, getrigdata, sde_cache, sde_loader
from services.importers.getblueprints import parse_activities
from services.importers.getcontracts import (
    CONTRACT_TYPE_MAP,
    _fetch_issuer_names_async,
    list_contracts_needing_items,
    save_contract_list,
    save_items_batch,
)
from services.importers.getcontracts import init_db as init_contracts_db
from services.importers.geticon import _pending_groups
from services.importers.getimplantdata import (
    fetch_attribute_name,
    fetch_type_dogma,
    get_industry_type_ids,
)
from services.importers.getimplantdata import init_db as init_implant_db
from services.importers.getindustry import _facility_row, industry_data_is_fresh
from services.importers.getitems import (
    _esi_name,
    write_items,
    write_market_tree,
)
from services.importers.getitems import initialize_database as init_items_db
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
from services.market import price_refresh_service as prs
from services.market.price_history import NOT_MODIFIED

# ════════════════════════════════════════════════════════════════
#  3. SDE 缓存与加载器（sde_cache / sde_loader / region）
# ════════════════════════════════════════════════════════════════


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
            await write_meta_groups()  # 已有数据时跳过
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
            await write_universe()  # 第二次已有名字 → 跳过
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


# ════════════════════════════════════════════════════════════════
#  4. 采集器与价格历史（Items / Blueprints / Industry / Contracts / Prices / History）
# ════════════════════════════════════════════════════════════════


class TestItemsAndBlueprintsAndIndustry:
    @pytest.mark.asyncio
    async def test_items_init_write_and_market_tree(self, tmp_path):
        db_path = str(tmp_path / "items.db")
        yaml_map = {
            "typeIDs.yaml": {
                "16": {"name": {"en": "Old"}, "groupID": 100, "volume": 1.0},
                "12345": {
                    "name": {"en": "Tritanium", "zh": "三钛合金"},
                    "groupID": 100,
                    "volume": 0.5,
                    "marketGroupID": 200,
                    "iconID": 42,
                },
            },
            "groupIDs.yaml": {"100": {"name": {"en": "Mineral", "zh": "矿物"}}},
            "marketGroups.yaml": {
                "100": {"nameID": {"en": "Raw", "zh": "原料"}, "parentGroupID": None, "iconID": 10},
                "200": {
                    "name": {"en": "Raw Materials", "zh": "原材料"},
                    "nameID": {"en": "Raw Materials", "zh": "原材料"},
                    "parentGroupID": 100,
                    "iconID": 11,
                },
            },
        }

        async def fake_load(name):
            return yaml_map[name]

        with (
            patch("services.importers.getitems.DATABASE_PATH", db_path),
            patch("services.importers.getitems.load_yaml_async", side_effect=fake_load),
        ):
            await init_items_db()
            await init_items_db()
            await write_items()
            await write_market_tree()

        conn = sqlite3.connect(db_path)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(item)").fetchall()]
        assert cols == [
            "type_id",
            "en_name",
            "zh_name",
            "group_id",
            "en_group_name",
            "zh_group_name",
            "market_group_id",
            "en_market_group_name",
            "zh_market_group_name",
            "volume",
            "iconID",
            "meta_group_id",
            "category_id",
            "portion_size",
        ]
        assert conn.execute("SELECT type_id FROM item").fetchall() == [(12345,)]
        row = conn.execute(
            "SELECT en_name, zh_name, en_group_name, en_market_group_name, volume, iconID FROM item WHERE type_id=12345"
        ).fetchone()
        assert row == ("Tritanium", "三钛合金", "Mineral", "Raw Materials", 0.5, 42)
        assert conn.execute("SELECT * FROM market_tree ORDER BY market_group_id").fetchall() == [
            (100, None, "Raw", "原料", 10),
            (200, 100, "Raw Materials", "原材料", 11),
        ]
        conn.close()

        assert _esi_name({"name": "Jita"}) == "Jita"
        assert _esi_name({"name": {"en": "Jita"}}) == ""
        assert _esi_name(None) == ""

    def test_parse_blueprint_activities(self):
        a, m, p, s = parse_activities(
            3001,
            {
                "maxProductionLimit": 10,
                "activities": {
                    "manufacturing": {
                        "time": 3600,
                        "materials": [{"typeID": 34, "quantity": 100}],
                        "products": [{"typeID": 587, "quantity": 1, "probability": 1.0}],
                        "skills": [{"typeID": 3380, "level": 1}],
                    }
                },
            },
        )
        assert a[0] == (3001, "manufacturing", 3600, 10)
        assert m[0] == (3001, "manufacturing", 34, 100, 10)
        assert p[0] == (3001, "manufacturing", 587, 1, 1.0)
        assert s[0] == (3001, "manufacturing", 3380, 1)

        inv_a, _, inv_p, inv_s = parse_activities(
            20414,
            {
                "maxProductionLimit": 1,
                "activities": {
                    "invention": {
                        "time": 14400,
                        "materials": [],
                        "products": [{"typeID": 20416, "quantity": 1, "probability": 0.2}],
                        "skills": [{"typeID": 3413, "level": 5}],
                    }
                },
            },
        )
        assert inv_a[0] == (20414, "invention", 14400, 1) and inv_p[0][4] == 0.2 and len(inv_s) == 1

        ca, cm, cp, cs = parse_activities(3001, {"maxProductionLimit": 30, "activities": {"copying": {"time": 24000}}})
        assert ca == [(3001, "copying", 24000, 30)] and cm == [] and cp == [] and cs == []
        assert parse_activities(5000, {"maxProductionLimit": 1})[0] == []

    def test_industry_freshness_and_facility_tax(self, tmp_path):
        assert industry_data_is_fresh(str(tmp_path / "none.db")) is False
        db_path = str(tmp_path / "ref.db")
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE other (id INTEGER)")
        conn.commit()
        conn.close()
        assert industry_data_is_fresh(db_path) is False

        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE industry_system_costs (solar_system_id INTEGER, activity TEXT, cost_index REAL, fetch_time TIMESTAMP, PRIMARY KEY (solar_system_id, activity))"
        )
        conn.commit()
        assert industry_data_is_fresh(db_path) is False
        recent = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("INSERT INTO industry_system_costs VALUES (1, 'manufacturing', 0.03, ?)", (recent,))
        conn.commit()
        assert industry_data_is_fresh(db_path, max_age_days=1) is True
        old = (datetime.now(UTC) - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE industry_system_costs SET fetch_time = ?", (old,))
        conn.commit()
        conn.close()
        assert industry_data_is_fresh(db_path, max_age_days=1) is False

        assert _facility_row({"facility_id": 1, "solar_system_id": 30000142, "type_id": 1928}, "2026-10-17")[5] is None
        assert (
            _facility_row({"facility_id": 2, "solar_system_id": 30000142, "type_id": 1928, "tax": 0.02}, "2026-10-17")[
                5
            ]
            == 0.02
        )

    def test_icon_pending_groups_and_implants_and_rigs(self, tmp_path):
        (tmp_path / "100.png").touch()
        (tmp_path / "300.noicon").touch()
        names = {p.name for p in tmp_path.iterdir()}
        assert [
            (gid, miss) for gid, _tids, miss in _pending_groups({500: [100, 101], 600: [200], 700: [300]}, names)
        ] == [(500, 1), (600, 1)]

        # 植入体与改装件真实 SQLite + 解析
        db_path = str(tmp_path / "ref_imp_rig.db")
        conn = sqlite3.connect(db_path)
        conn.executescript(
            """
            CREATE TABLE item (type_id INTEGER PRIMARY KEY, en_name TEXT, en_group_name TEXT, group_id INTEGER);
            INSERT INTO item VALUES (48112, 'Implant A', 'Cyber Production', 1);
            INSERT INTO item VALUES (48116, 'Implant C', 'Cyber Resource Processing', 1);
            INSERT INTO item VALUES (48118, 'Implant D', 'Cyber Science', 1);
            INSERT INTO item VALUES (2001, 'Raven', 'Ship', 25);
            INSERT INTO item VALUES (43920, 'M Mat Rig', 'Rig', 1816);
            INSERT INTO item VALUES (999, 'Strong Box', 'Box', 1818);
            """
        )
        conn.commit()
        conn.close()

        init_implant_db(db_path)
        init_implant_db(db_path)
        assert get_industry_type_ids(db_path) == [48112, 48116, 48118]

        getrigdata.init_db(db_path)
        getrigdata.init_db(db_path)
        rig_ids = getrigdata.get_rig_type_ids(db_path)
        assert 43920 in rig_ids and 999 not in rig_ids

        client = MagicMock()
        client.fetch = AsyncMock(
            side_effect=[
                {"type_id": 48112, "dogma_attributes": [{"attribute_id": 164, "value": 3}], "dogma_effects": []},
                None,
                {
                    "dogma_attributes": [
                        {"attribute_id": 2594, "value": -2.0},
                        {"attribute_id": 2593, "value": -20.0},
                        {"attribute_id": 2595, "value": -10.0},
                    ]
                },
                None,
            ]
        )
        dogma = asyncio.run(fetch_type_dogma(client, 48112))
        assert dogma is not None and json.loads(dogma["dogma_attrs"]) == [{"attribute_id": 164, "value": 3}]
        assert asyncio.run(fetch_attribute_name(client, 999999)) == (999999, "unknown")
        assert asyncio.run(getrigdata.fetch_rig_bonuses(client, 43920)) == {
            "type_id": 43920,
            "mat_bonus": -2.0,
            "time_bonus": -20.0,
            "cost_bonus": -10.0,
            "sec_high_mult": 1.0,
            "sec_low_mult": 1.9,
            "sec_null_mult": 2.1,
        }
        assert asyncio.run(getrigdata.fetch_rig_bonuses(client, 43920)) is None


_MOCK_CONTRACT = {
    "contract_id": 100001,
    "type": "item_exchange",
    "title": "Test",
    "price": 5000000.0,
    "reward": 0.0,
    "collateral": 1000000.0,
    "volume": 5000.0,
    "days_to_complete": 7,
    "issuer_id": 90000001,
    "issuer_corporation_id": 98000001,
    "date_issued": "2026-06-01T12:00:00Z",
    "date_expired": "2026-07-01T12:00:00Z",
    "start_location_id": 60003760,
    "end_location_id": 60008494,
    "for_corporation": False,
}
_MOCK_ITEM = {
    "record_id": 1,
    "item_id": 1234567890,
    "type_id": 2001,
    "quantity": 100,
    "is_blueprint_copy": False,
    "is_included": True,
    "material_efficiency": 0,
    "time_efficiency": 0,
    "runs": 1,
}


class TestContractsAndPrices:
    @pytest.mark.asyncio
    async def test_contracts_schema_rebuild_relist_and_runs(self, tmp_path):
        db_path = str(tmp_path / "market_c.db")
        conn = sqlite3.connect(db_path)
        conn.execute(
            "CREATE TABLE public_contracts (contract_id INTEGER PRIMARY KEY, region_id INTEGER, type TEXT, status TEXT NOT NULL, days_completed INTEGER, fetch_time TEXT NOT NULL)"
        )
        conn.execute("INSERT INTO public_contracts VALUES (1, 10000002, 'item_exchange', '', 0, 'old')")
        conn.commit()
        conn.close()

        with patch("services.importers.getcontracts.DATABASE_PATH", db_path):
            await init_contracts_db()
            conn = sqlite3.connect(db_path)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(public_contracts)")}
            assert "buyout" in cols and "status" not in cols
            assert conn.execute("SELECT COUNT(*) FROM public_contracts").fetchone()[0] == 0
            conn.close()

            keep = {**_MOCK_CONTRACT, "contract_id": 1}
            gone = {**_MOCK_CONTRACT, "contract_id": 2, "type": "auction", "buyout": 9e9, "price": 9e9}
            courier = {**_MOCK_CONTRACT, "contract_id": 3, "type": "courier"}
            await save_contract_list(10000002, [keep, gone, courier], complete=True, fetch_time="T1")
            await save_items_batch({1: [{**_MOCK_ITEM, "is_blueprint_copy": True, "runs": 42}]}, "T1-items")
            # 不完整拉取保留旧数据
            assert await save_contract_list(10000002, [], complete=False, fetch_time="T2") == 0
            # 重拉保留已取物品
            await save_contract_list(10000002, [keep, gone, courier], complete=True, fetch_time="T2")

            assert list_contracts_needing_items(10000002, "item_exchange", limit=10) == []
            assert list_contracts_needing_items(10000002, "auction", limit=10) == [2]
            assert list_contracts_needing_items(10000002, "courier", limit=10) == []

        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT items_fetched_at FROM public_contracts WHERE contract_id=1").fetchone() == (
            "T1-items",
        )
        assert conn.execute("SELECT runs, item_id FROM contract_items WHERE contract_id=1").fetchone() == (
            42,
            1234567890,
        )
        conn.close()
        assert CONTRACT_TYPE_MAP["item_exchange"] == "物品交换"

    @pytest.mark.asyncio
    async def test_contract_issuer_names_fallback(self, tmp_path):
        db_path = str(tmp_path / "issuers.db")
        client = MagicMock()
        client.post = AsyncMock(side_effect=[None, [{"id": 11, "name": "张三", "category": "character"}], None])
        session = MagicMock()
        session.__aenter__ = AsyncMock(return_value=client)
        session.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("services.importers.getcontracts.DATABASE_PATH", db_path),
            patch("services.importers.getcontracts_fetch.APIClient", MagicMock(return_value=session)),
        ):
            await init_contracts_db()
            written = await _fetch_issuer_names_async([11, 12])

        assert written == 1
        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT name FROM contract_issuers WHERE issuer_id = 11").fetchone() == ("张三",)
        assert conn.execute("SELECT COUNT(*) FROM contract_issuers").fetchone() == (1,)
        conn.close()

    @pytest.mark.asyncio
    async def test_prices_aggregation_and_failed_region_protection(self, tmp_path):
        getprices._PAGE_CACHE.clear()
        buy_data = [
            {"type_id": 1001, "price": 4.5, "volume_remain": 100, "is_buy_order": True},
            {"type_id": 1001, "price": 5.0, "volume_remain": 200, "is_buy_order": True},
            {"type_id": 2002, "price": 10.0, "volume_remain": 50, "is_buy_order": True},
        ]
        sell_data = [
            {"type_id": 1001, "price": 7.0, "volume_remain": 150, "is_buy_order": False},
            {"type_id": 1001, "price": 6.0, "volume_remain": 300, "is_buy_order": False},
        ]
        client = MagicMock()
        with (
            patch(
                "services.importers.getprices_orders.discover_pages",
                AsyncMock(return_value={"10000002_buy": 1, "10000002_sell": 1}),
            ),
            patch(
                "services.importers.getprices_orders._fetch_order_pages_detailed",
                AsyncMock(side_effect=lambda c, r, ot, tp: (buy_data if ot == "buy" else sell_data, True)),
            ),
            patch("services.importers.getprices_orders.APIClient") as mock_api,
        ):
            mock_api.return_value.__aenter__ = AsyncMock(return_value=client)
            mock_api.return_value.__aexit__ = AsyncMock(return_value=False)
            res = await getprices.fetch_orders(regions=[("Jita", 10000002)])
        assert res[10000002][1001] == {"buy_price": 5.0, "sell_price": 6.0, "buy_volume": 300, "sell_volume": 450}
        assert res[10000002][2002]["sell_price"] == 0.0

        # save_prices: 失败区域与空数据区域不删除旧数据
        db_path = str(tmp_path / "prices.db")
        with (
            patch("services.importers.getprices.DATABASE_PATH", db_path),
            patch("services.importers.getprices_constants.DATABASE_PATH", db_path),
        ):
            await getprices.init_db()
            conn = sqlite3.connect(db_path)
            conn.execute("INSERT INTO market_prices VALUES (1, 10000043, 9.0, 10.0, 9.5, 1, 1, 'old')")
            conn.commit()
            conn.close()
            baseline = {
                1: {"buy_price": 1.0, "sell_price": 2.0, "adjusted_price": 1.5, "buy_volume": 10, "sell_volume": 20}
            }
            cnt = await getprices.save_prices(
                baseline,
                {
                    10000002: {
                        1: {
                            "buy_price": 1.1,
                            "sell_price": 2.1,
                            "adjusted_price": 1.6,
                            "buy_volume": 11,
                            "sell_volume": 21,
                        }
                    }
                },
                region_ids=[10000002, 10000043],
            )
            assert cnt == 1
            assert await getprices.save_prices(baseline, {10000002: {}}, region_ids=[10000002]) == 0

        conn = sqlite3.connect(db_path)
        assert conn.execute("SELECT buy_price FROM market_prices WHERE region_id=10000043").fetchone() == (9.0,)
        assert conn.execute("SELECT buy_price FROM market_prices WHERE region_id=10000002").fetchone() == (1.1,)
        conn.close()

        order_prices = {10000002: {"a": {}}, 10000043: {"b": {}}}
        assert list(getprices._complete_regions_only(order_prices, {10000002})) == [10000002]


_REGION = 10000002
_PLEX = getprices.PLEX_TYPE_ID
_HIST_CANDIDATES = [1, 2, 3, 4, 5, 6, _PLEX]
_GOOD_ENTRY = [{"date": "2026-09-30", "average": 5.5, "highest": 6.0, "lowest": 5.0, "volume": 120, "order_count": 8}]


class _HistoryHarness:
    def __init__(self, fetched_rows=None, history=None, active_by_region=None):
        def _cursor(rows):
            cur = MagicMock()
            cur.fetchall = AsyncMock(return_value=list(rows))
            cur.close = AsyncMock()
            return cur

        async def _execute(sql, params=()):
            if "FROM market_prices" in sql:
                return _cursor([(t,) for t in (active_by_region or {}).get(int(params[0]), [])])
            return _cursor(fetched_rows or [])

        self.db = MagicMock(execute=AsyncMock(side_effect=_execute), executemany=AsyncMock(), commit=AsyncMock())
        self.cm = AsyncMock(__aenter__=AsyncMock(return_value=self.db), __aexit__=AsyncMock(return_value=False))
        self.fetch_history = AsyncMock(side_effect=history)
        client = MagicMock(
            limiter=MagicMock(acquire=AsyncMock()),
            semaphore=MagicMock(__aenter__=AsyncMock(), __aexit__=AsyncMock(return_value=False)),
            session=MagicMock(),
        )
        self.api = MagicMock()
        self.api.return_value.__aenter__ = AsyncMock(return_value=client)
        self.api.return_value.__aexit__ = AsyncMock(return_value=False)
        bp_cur = MagicMock(fetchall=MagicMock(return_value=[(5,), (6,)]))
        bp_conn = MagicMock(execute=MagicMock(return_value=bp_cur))
        self.container = MagicMock()
        self.container.blueprint_repo.get_all_product_ids = MagicMock(
            side_effect=lambda act: [1, 2, 3] if act == "manufacturing" else [4]
        )
        self.container.db.connect.return_value.__enter__.return_value = bp_conn
        self._stack = ExitStack()

    def __enter__(self):
        self._stack.enter_context(patch("services.importers.getprices.aiosqlite.connect", return_value=self.cm))
        self._stack.enter_context(patch("services.importers.getprices_history.aiosqlite.connect", return_value=self.cm))
        self._stack.enter_context(patch("services.importers.getprices.APIClient", self.api))
        self._stack.enter_context(patch("services.importers.getprices_history.APIClient", self.api))
        self._stack.enter_context(patch("services.importers.getprices.fetch_history", self.fetch_history))
        self._stack.enter_context(patch("services.importers.getprices_history.fetch_history", self.fetch_history))
        self._stack.enter_context(patch("services.importers.getprices.get_container", return_value=self.container))
        self._stack.enter_context(
            patch("services.importers.getprices_history.get_container", return_value=self.container)
        )
        return self

    def __exit__(self, *exc):
        return self._stack.__exit__(*exc)


class TestHistoryImport:
    @pytest.mark.asyncio
    async def test_ttl_and_active_prefilter(self):
        now = datetime.now(UTC).isoformat()
        with _HistoryHarness(fetched_rows=[(t, now) for t in _HIST_CANDIDATES]) as h:
            assert (
                await getprices.fetch_and_save_histories(getprices.TRADE_REGIONS, use_everef=False, full_scan=True) == 0
            )
        h.fetch_history.assert_not_awaited()
        h.api.assert_not_called()

        stale = (datetime.now(UTC) - timedelta(days=30)).isoformat()
        with _HistoryHarness(
            fetched_rows=[(2, stale)], history=lambda *a, **kw: None, active_by_region={_REGION: [1]}
        ) as h2:
            await getprices.fetch_and_save_histories([("Jita", _REGION)], use_everef=False, full_scan=True)
        assert {(c.args[1], c.args[0]) for c in h2.fetch_history.await_args_list} == {
            (_REGION, 1),
            (_REGION, 2),
            (getprices.PLEX_REGION_ID, _PLEX),
        }

    @pytest.mark.asyncio
    async def test_failure_isolation_trim_and_304(self):
        async def _hist(tid, region_id, session=None, **kw):
            if tid == 1:
                return _GOOD_ENTRY
            if tid == 2:
                return None
            raise TimeoutError("timeout")

        with _HistoryHarness(history=_hist) as h:
            written = await getprices.fetch_and_save_histories(
                getprices.TRADE_REGIONS, use_everef=False, full_scan=True
            )
        assert written == len(getprices.TRADE_REGIONS)
        deletes = [c for c in h.db.execute.await_args_list if c.args and "DELETE FROM price_history" in c.args[0]]
        assert len(deletes) == len(getprices.TRADE_REGIONS)

        stale = (datetime.now(UTC) - timedelta(days=3)).isoformat()
        with _HistoryHarness(
            fetched_rows=[(t, stale, '"etag-1"') for t in _HIST_CANDIDATES],
            history=AsyncMock(return_value=NOT_MODIFIED),
        ) as h3:
            assert await getprices.fetch_and_save_histories([("Jita", _REGION)], use_everef=False, full_scan=True) == 0
        assert h3.db.executemany.await_count == 0
        updates = [
            c for c in h3.db.execute.await_args_list if c.args and "UPDATE price_history SET fetched_at" in c.args[0]
        ]
        assert len(updates) == len(_HIST_CANDIDATES)

    @pytest.mark.asyncio
    async def test_global_price_snapshot_only_writes_anchor_types(self):
        with _HistoryHarness() as h:
            baseline = {t: {"buy_price": 10.0 + t, "adjusted_price": 1.0} for t in (44992, 34, 999999)}
            written = await getprices.save_global_price_snapshot(baseline, day="2026-10-05")
        rows = h.db.executemany.await_args.args[1]
        assert (
            written == len(rows) == 1 and rows[0][:2] == (44992, "2026-10-05") and rows[0][2] == pytest.approx(45002.0)
        )

        with _HistoryHarness() as h2:
            assert await getprices.save_global_price_snapshot({}) == 0
        h2.db.executemany.assert_not_awaited()


# ── Merged from test_phase0_importers_workers.py ──


@pytest.mark.asyncio
async def test_save_prices_merges_fields_and_preserves_adjusted_price(tmp_path, monkeypatch):
    from services.importers import getprices_constants

    db_path = str(tmp_path / "market.db")
    monkeypatch.setattr(getprices, "DATABASE_PATH", db_path)
    monkeypatch.setattr(getprices_constants, "DATABASE_PATH", db_path)
    await getprices.init_db()

    baseline = {
        34: {
            "buy_price": 4.0,
            "sell_price": 5.0,
            "adjusted_price": 4.56,
            "buy_volume": 0,
            "sell_volume": 0,
        }
    }
    order_prices = {
        10000002: {
            34: {
                "buy_price": 4.2,
                "sell_price": 4.8,
                "buy_volume": 1000,
                "sell_volume": 2000,
            }
        }
    }
    written = await getprices.save_prices(baseline, order_prices, region_ids=[10000002], complete_regions={10000002})
    assert written == 1

    conn = sqlite3.connect(db_path)
    row = conn.execute(
        "SELECT buy_price, sell_price, adjusted_price FROM market_prices WHERE type_id = 34 AND region_id = 10000002"
    ).fetchone()
    conn.close()
    assert row == (4.2, 4.8, 4.56)


@pytest.mark.asyncio
async def test_fetch_orders_detailed_marks_incomplete_when_discover_pages_fails(tmp_path, monkeypatch):
    from services.importers import getprices_constants

    db_path = str(tmp_path / "market.db")
    monkeypatch.setattr(getprices, "DATABASE_PATH", db_path)
    monkeypatch.setattr(getprices_constants, "DATABASE_PATH", db_path)
    await getprices.init_db()

    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, adjusted_price) VALUES (34, 10000002, 5.0, 6.0, 5.5)"
    )
    conn.commit()
    conn.close()

    client = MagicMock()
    client.fetch_raw = AsyncMock(return_value=[])
    with (
        patch("services.importers.getprices_orders.APIClient") as mock_api,
        patch("services.importers.getprices_orders.discover_pages", AsyncMock(return_value={})),
    ):
        mock_api.return_value.__aenter__ = AsyncMock(return_value=client)
        mock_api.return_value.__aexit__ = AsyncMock(return_value=False)
        order_prices, complete_regions = await getprices.fetch_orders_detailed([("Jita", 10000002)])

    assert 10000002 not in complete_regions
    await getprices.save_prices({}, order_prices, region_ids=[10000002], complete_regions=complete_regions)

    conn = sqlite3.connect(db_path)
    row = conn.execute("SELECT buy_price, sell_price FROM market_prices WHERE type_id = 34").fetchone()
    conn.close()
    assert row == (5.0, 6.0)


@pytest.mark.asyncio
async def test_fetch_contract_pages_uses_fetch_state_once_and_fails_cleanly():
    session = MagicMock()
    session.fetch_raw = AsyncMock()
    session.get_headers = AsyncMock()
    session.fetch_state = AsyncMock(return_value=(200, [{"contract_id": 1}], {"X-Pages": "1"}))

    contracts, complete = await getcontracts._fetch_contract_pages_detailed(session, 10000002)
    assert complete is True
    assert len(contracts) == 1
    assert session.fetch_state.await_count == 1
    session.fetch_raw.assert_not_awaited()
    session.get_headers.assert_not_awaited()

    session.fetch_state = AsyncMock(return_value=(503, None, {}))
    contracts_fail, complete_fail = await getcontracts._fetch_contract_pages_detailed(session, 10000002)
    assert contracts_fail == []
    assert complete_fail is False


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

    from services.importers import sde_constants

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


# ── Merged from test_phase1_client_importers.py (importers/prices) ──


class TestGetItemsPhase1:
    def test_write_items_preserves_meta_and_resolves_int_mkt_group(self, tmp_path, monkeypatch):
        ref_db = tmp_path / "reference.db"
        monkeypatch.setattr(getitems, "DATABASE_PATH", str(ref_db))

        async def _fake_yaml(name: str):
            if name == "typeIDs.yaml":
                return {
                    34: {
                        "name": {"en": "Tritanium", "zh": "三钛合金"},
                        "groupID": 18,
                        "marketGroupID": 1857,
                        "volume": 0.01,
                    }
                }
            if name == "groupIDs.yaml":
                return {18: {"name": {"en": "Mineral", "zh": "矿物"}}}
            if name == "marketGroups.yaml":
                return {1857: {"name": {"en": "Minerals", "zh": "矿物"}, "iconID": 22}}
            return {}

        monkeypatch.setattr(getitems, "load_yaml_async", _fake_yaml)

        async def run():
            await getitems.initialize_database()
            conn = sqlite3.connect(ref_db)
            conn.execute("INSERT INTO item (type_id, en_name, meta_group_id, category_id) VALUES (34, '', 1, 4)")
            conn.commit()
            conn.close()

            await getitems.write_items()

            conn = sqlite3.connect(ref_db)
            row = conn.execute(
                "SELECT zh_name, iconID, meta_group_id, category_id FROM item WHERE type_id=34"
            ).fetchone()
            conn.close()
            assert row == ("三钛合金", 22, 1, 4)

        asyncio.run(run())

    def test_fill_missing_blueprint_names_chunks_and_attaches_safely(self, tmp_path, monkeypatch):
        ref_db = tmp_path / "reference.db"
        bp_db = tmp_path / "blueprint.db"
        monkeypatch.setattr(getitems, "DATABASE_PATH", str(ref_db))
        monkeypatch.setattr("core.paths.blueprint_db_path", lambda: str(bp_db))

        bp_ids = list(range(1000, 2100))
        bconn = sqlite3.connect(bp_db)
        bconn.execute("CREATE TABLE blueprint_activities (blueprint_type_id INTEGER)")
        bconn.executemany("INSERT INTO blueprint_activities VALUES (?)", [(i,) for i in bp_ids])
        bconn.commit()
        bconn.close()

        async def _fake_yaml(name: str):
            if name == "typeIDs.yaml":
                return {1000: {"name": {"en": "BP 1000", "zh": "蓝图 1000"}}}
            return {}

        monkeypatch.setattr(getitems, "load_yaml_async", _fake_yaml)

        async def run():
            await getitems.initialize_database()
            conn = sqlite3.connect(ref_db)
            conn.execute("INSERT INTO item (type_id, en_name, zh_name) VALUES (1000, '', '')")
            conn.commit()
            conn.close()

            await getitems.fill_missing_blueprint_names()

            conn = sqlite3.connect(ref_db)
            row = conn.execute("SELECT en_name, zh_name FROM item WHERE type_id=1000").fetchone()
            conn.close()
            assert row == ("BP 1000", "蓝图 1000")

        asyncio.run(run())


class TestPriceRefreshServicePhase1:
    def test_check_stale_type_ids_chunks_and_filters_region(self, tmp_path, monkeypatch):
        mkt_db = tmp_path / "market.db"
        monkeypatch.setattr(prs, "MKT_DB", str(mkt_db))

        conn = sqlite3.connect(mkt_db)
        conn.execute(
            """CREATE TABLE market_prices (
                type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL,
                adjusted_price REAL, buy_volume INTEGER, sell_volume INTEGER, fetch_time TEXT
            )"""
        )
        conn.execute("INSERT INTO market_prices VALUES (1, 10000002, 1.0, 2.0, 0.0, 10, 10, datetime('now'))")
        conn.execute("INSERT INTO market_prices VALUES (2, 10000043, 1.0, 2.0, 0.0, 10, 10, datetime('now'))")
        conn.commit()
        conn.close()

        all_ids = set(range(1, 1205))
        stale_jita = asyncio.run(prs.check_stale_type_ids(all_ids))
        assert 1 not in stale_jita
        assert 2 in stale_jita
        assert len(stale_jita) == len(all_ids) - 1

        stale_amarr = asyncio.run(prs.check_stale_type_ids(all_ids, region_id=10000043))
        assert 2 not in stale_amarr
        assert 1 in stale_amarr


def test_geticon_main_ignores_sidecar_sys_argv(monkeypatch):
    """Sidecar 模式下 sys.argv 含 --port 0 --parent-pid <pid>，geticon.main 不得误读为 type_ids。"""
    import sys

    from services.importers import geticon, sde_cache

    captured: list[int] = []

    async def _fake_load_yaml_async(_name: str):
        return {}

    async def _fake_download_all(_session, type_ids, _progress_cb=None):
        captured.extend(type_ids)

    monkeypatch.setattr(sys, "argv", ["server.py", "--host", "127.0.0.1", "--port", "0", "--parent-pid", "12345"])
    monkeypatch.setattr("services.infra.icon_seed_bootstrap.try_restore_icons_seed", lambda *_a, **_kw: (False, "skip"))
    monkeypatch.setattr(sde_cache, "load_yaml_async", _fake_load_yaml_async)
    monkeypatch.setattr(geticon, "_load_type_ids_with_icons", lambda: {34, 35})
    monkeypatch.setattr(geticon, "download_all", _fake_download_all)

    asyncio.run(geticon.main())
    assert sorted(captured) == [34, 35]


def test_load_trade_skills_supports_table_without_character_id(tmp_path, monkeypatch):
    """user_skills 仅有 (skill_type_id, level) 两列时，_load_trade_skills 仍须正常返回技能等级。"""
    from services.esi import character_trade_profile as ctp

    user_db = tmp_path / "user.db"
    conn = sqlite3.connect(str(user_db))
    conn.execute("CREATE TABLE esi_tokens (character_id INTEGER PRIMARY KEY, character_name TEXT)")
    conn.execute("INSERT INTO esi_tokens VALUES (1001, 'Tester')")
    conn.execute("CREATE TABLE user_skills (skill_type_id INTEGER PRIMARY KEY, level INTEGER DEFAULT 5)")
    conn.execute(
        "INSERT INTO user_skills VALUES (?, ?), (?, ?), (?, ?)",
        (ctp.SKILL_ACCOUNTING, 5, ctp.SKILL_BROKER_RELATIONS, 4, ctp.SKILL_ADVANCED_BROKER_RELATIONS, 3),
    )
    conn.commit()
    conn.close()

    class _FakeDb:
        def query_all(self, _alias: str, sql: str, params=()):
            c = sqlite3.connect(str(user_db))
            c.row_factory = sqlite3.Row
            try:
                return list(c.execute(sql, params).fetchall())
            finally:
                c.close()

    monkeypatch.setattr(ctp, "get_db", _FakeDb)
    assert ctp._load_trade_skills(1001) == (5, 4, 3, "Tester")
