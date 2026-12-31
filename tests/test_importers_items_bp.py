"""物品、蓝图、工业设施、图标、植入体、改装件与贸易技能加载测试。"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.importers import geticon, getitems, getrigdata, sde_cache
from services.importers.getblueprints import parse_activities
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


def test_geticon_main_ignores_sidecar_sys_argv(monkeypatch):
    """Sidecar 模式下 sys.argv 含 --port 0 --parent-pid <pid>，geticon.main 不得误读为 type_ids。"""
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
