"""NPC 空间站查询服务（LP 兑换地点、原图市场分类树 & NPC 卖家）与路由契约测试。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from services.importers import npc_store_locations as mod
from services.market.logistics_routing import clear_gate_cache


class _FakeDbManager:
    """面向单元测试的轻量多库连接管理器。"""

    def __init__(self, ref_path: Path, bp_path: Path, user_path: Path) -> None:
        self._paths = {"ref": str(ref_path), "bp": str(bp_path), "user": str(user_path)}

    def db_path(self, alias: str) -> str:
        return self._paths[alias]

    def connect(self, alias: str) -> sqlite3.Connection:
        return sqlite3.connect(self._paths[alias])


def _build_fixture_dbs(tmp_path: Path) -> _FakeDbManager:
    ref_path = tmp_path / "reference.db"
    bp_path = tmp_path / "blueprint.db"
    user_path = tmp_path / "user.db"

    ref = sqlite3.connect(ref_path)
    ref.executescript(
        """
        CREATE TABLE item (
            type_id INTEGER PRIMARY KEY,
            en_name TEXT,
            zh_name TEXT,
            category_id INTEGER,
            market_group_id INTEGER
        );
        CREATE TABLE market_tree (
            market_group_id INTEGER PRIMARY KEY,
            parent_group_id INTEGER,
            en_name TEXT,
            zh_name TEXT
        );
        CREATE TABLE npc_corporation (
            corporation_id INTEGER PRIMARY KEY,
            en_name TEXT,
            zh_name TEXT
        );
        CREATE TABLE region (
            region_id INTEGER PRIMARY KEY,
            region_name TEXT,
            zh_name TEXT
        );
        CREATE TABLE solar_system (
            solar_system_id INTEGER PRIMARY KEY,
            solar_system_name TEXT,
            region_id INTEGER,
            constellation_id INTEGER,
            security REAL
        );
        CREATE TABLE stargate (
            stargate_id INTEGER PRIMARY KEY,
            solar_system_id INTEGER,
            destination_system_id INTEGER
        );
        CREATE TABLE station (
            station_id INTEGER PRIMARY KEY,
            station_name TEXT,
            solar_system_id INTEGER,
            operation_id INTEGER,
            station_type_id INTEGER,
            corporation_id INTEGER
        );
        CREATE TABLE station_operation_service (
            operation_id INTEGER,
            service_id INTEGER,
            PRIMARY KEY (operation_id, service_id)
        );
        """
    )
    ref.executemany(
        "INSERT INTO market_tree VALUES (?, ?, ?, ?)",
        [
            (2, None, "Blueprints & Reactions", "蓝图和反应"),
            (204, 2, "Ships", "舰船"),
            (2041, 204, "Battleships", "战列舰"),
            (209, 2, "Ship Equipment", "舰船装备"),
        ],
    )
    ref.executemany(
        "INSERT INTO item (type_id, en_name, zh_name, category_id, market_group_id) VALUES (?, ?, ?, ?, ?)",
        [
            (638, "Raven", "渡鸦级", 6, None),
            (688, "Raven Blueprint", "渡鸦级蓝图", 9, 2041),
            (786, "Light Missile Launcher I Blueprint", "轻型导弹发射器蓝图 I", 9, 209),
        ],
    )
    ref.executemany(
        "INSERT INTO npc_corporation VALUES (?, ?, ?)",
        [
            (1000035, "Caldari Navy", "加达里海军"),
            (1000002, "CBD Corporation", "CBD公司"),
        ],
    )
    ref.executemany(
        "INSERT INTO region VALUES (?, ?, ?)",
        [
            (10000002, "The Forge", "伏尔戈"),
            (10000069, "Black Rise", "黑渊"),
        ],
    )
    ref.executemany(
        "INSERT INTO solar_system VALUES (?, ?, ?, ?, ?)",
        [
            (30000142, "Jita", 10000002, 20000020, 0.95),
            (30000144, "Perimeter", 10000002, 20000020, 0.90),
            (30045344, "Tama", 10000069, 20000700, 0.28),
        ],
    )
    ref.executemany(
        "INSERT INTO stargate VALUES (?, ?, ?)",
        [
            (50000001, 30000142, 50000002),
            (50000002, 30000144, 50000001),
            (50000003, 30000144, 50000004),
            (50000004, 30045344, 50000003),
        ],
    )
    ref.executemany(
        "INSERT INTO station VALUES (?, ?, ?, ?, ?, ?)",
        [
            (60003760, "Jita IV - Moon 4 - Caldari Navy Assembly Plant", 30000142, 14, 52678, 1000035),
            (60003761, "Perimeter - Caldari Navy Testing Facilities", 30000144, 14, 52678, 1000035),
            (60003762, "Tama - Caldari Navy Lowsec Outpost", 30045344, 14, 52678, 1000035),
            (60003763, "Jita - No Service Depot", 30000142, 99, 52678, 1000035),
            (60000004, "Perimeter - CBD Storage", 30000144, 14, 1531, 1000002),
        ],
    )
    ref.executemany(
        "INSERT INTO station_operation_service VALUES (?, ?)",
        [
            (14, 7),
            (14, 25),
        ],
    )
    ref.commit()
    ref.close()

    bp = sqlite3.connect(bp_path)
    bp.execute(
        "CREATE TABLE blueprint_products (blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER)"
    )
    bp.execute("INSERT INTO blueprint_products VALUES (688, 'manufacturing', 638, 1)")
    bp.commit()
    bp.close()

    user = sqlite3.connect(user_path)
    user.execute(
        "CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY, hangar_id INTEGER, blueprint_type_id INTEGER, is_copy INTEGER)"
    )
    user.execute("INSERT INTO user_blueprints VALUES (1, 10, 688, 0)")
    user.commit()
    user.close()

    return _FakeDbManager(ref_path, bp_path, user_path)


def test_lp_corp_stations_bpo_tree_and_npc_sellers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """验证 LP 军团空间站查询、BPO 市场分类树汇总、子树递归过滤、机库已有标记与产物反查。"""
    fake_db = _build_fixture_dbs(tmp_path)
    seed_file = tmp_path / "npc_bpo_sellers_seed.json"
    seed_file.write_text(
        json.dumps(
            {
                "version": 1,
                "bpo_count": 2,
                "bpos": {
                    "688": [8795138.0, [1000035]],
                    "786": [60000.0, [1000002, 1000035]],
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "_seed_json_candidates", lambda: [seed_file])
    monkeypatch.setattr("services.market.logistics_routing._default_db", lambda: fake_db)
    mod.clear_npc_bpo_seed_cache()
    clear_gate_cache()

    # 1. LP 空间站查询
    lp_res = mod.get_lp_corp_stations(1000035, region_id=10000002, _db=fake_db)
    assert lp_res["corp_name"] == "加达里海军"
    assert lp_res["total_stations"] == 3
    assert lp_res["highsec_stations"] == 2
    assert [s["station_id"] for s in lp_res["stations"]] == [60003760, 60003761, 60003762]

    lp_hs = mod.get_lp_corp_stations(1000035, region_id=10000002, highsec_only=True, _db=fake_db)
    assert [s["station_id"] for s in lp_hs["stations"]] == [60003760, 60003761]

    # 2. 原图市场分类树汇总（去掉单根 2，保留 204 -> 2041 与 209）
    tree = mod.get_bpo_npc_market_tree(_db=fake_db)
    assert tree["total_bpos"] == 2
    by_id = {n["market_group_id"]: n for n in tree["nodes"]}
    assert 2 not in by_id
    assert by_id[204]["count"] == 1
    assert by_id[204]["has_children"] is True
    assert by_id[2041]["parent_group_id"] == 204
    assert by_id[2041]["depth"] == 1
    assert by_id[209]["count"] == 1

    # 3. 点击父分类 204（舰船）应递归命中子分类 2041 下的渡鸦级蓝图，并标记 hangar_id=10 已拥有
    ships_res = mod.search_bpo_npc_sellers(market_group_id=204, hangar_id=10, region_id=10000002, _db=fake_db)
    assert ships_res["total"] == 1
    assert ships_res["items"][0]["type_id"] == 688
    assert ships_res["items"][0]["owned_in_hangar"] is True
    assert ships_res["selected"] is not None
    assert ships_res["selected"]["owned_in_hangar"] is True

    # 4. 传入成品 type_id=638 时自动反查到 BPO type_id=688
    by_prod = mod.search_bpo_npc_sellers(type_id=638, region_id=10000002, _db=fake_db)
    assert by_prod["selected"] is not None
    assert by_prod["selected"]["type_id"] == 688

    clear_gate_cache()
    mod.clear_npc_bpo_seed_cache()


def test_lp_and_query_bpo_npc_http_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    """验证 /api/pulse/lp/corp-stations、/api/query/bpo-npc-tree 与 /api/query/bpo-npc-sellers 契约。"""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.routes.pulse.lp_store import router as lp_router
    from api.routes.query.bpo_npc import router as bpo_router

    app = FastAPI()
    app.include_router(lp_router, prefix="/api/pulse")
    app.include_router(bpo_router, prefix="/api/query")
    client = TestClient(app)

    monkeypatch.setattr(
        mod,
        "get_lp_corp_stations",
        lambda corp_id, **kwargs: {
            "corp_id": corp_id,
            "corp_name": "加达里海军",
            "en_corp_name": "Caldari Navy",
            "origin_system_id": 30000142,
            "origin_system_name": "Jita",
            "total_stations": 1,
            "highsec_stations": 1,
            "stations": [
                {
                    "station_id": 60003760,
                    "station_name": "Jita IV - Moon 4 - Caldari Navy Assembly Plant",
                    "solar_system_id": 30000142,
                    "solar_system_name": "Jita",
                    "security": 0.95,
                    "security_band": "highsec",
                    "region_id": 10000002,
                    "region_name": "伏尔戈",
                    "corp_id": corp_id,
                    "corp_name": "加达里海军",
                    "highsec_jumps": 0,
                    "shortest_jumps": 0,
                }
            ],
        },
    )
    monkeypatch.setattr(
        mod,
        "get_bpo_npc_market_tree",
        lambda: {
            "total_bpos": 1772,
            "uncategorized_count": 0,
            "nodes": [
                {
                    "market_group_id": 204,
                    "parent_group_id": None,
                    "name": "舰船",
                    "en_name": "Ships",
                    "count": 123,
                    "depth": 0,
                    "has_children": True,
                }
            ],
        },
    )
    monkeypatch.setattr(
        mod,
        "search_bpo_npc_sellers",
        lambda **kwargs: {
            "origin_system_id": 30000142,
            "origin_system_name": "Jita",
            "total": 1,
            "items": [
                {
                    "type_id": 688,
                    "name": "渡鸦级蓝图",
                    "en_name": "Raven Blueprint",
                    "base_price": 8795138.0,
                    "corp_count": 1,
                    "market_group_id": 2041,
                    "owned_in_hangar": False,
                    "icon_url": "/api/icons/688.png",
                }
            ],
            "selected": None,
        },
    )

    r1 = client.get("/api/pulse/lp/corp-stations", params={"corp_id": 1000035, "highsec_only": "true"})
    assert r1.status_code == 200
    assert r1.json()["stations"][0]["station_id"] == 60003760

    r2 = client.get("/api/query/bpo-npc-tree")
    assert r2.status_code == 200
    assert r2.json()["total_bpos"] == 1772

    r3 = client.get("/api/query/bpo-npc-sellers", params={"market_group_id": 204, "sort_by": "price_asc"})
    assert r3.status_code == 200
    assert r3.json()["items"][0]["type_id"] == 688
