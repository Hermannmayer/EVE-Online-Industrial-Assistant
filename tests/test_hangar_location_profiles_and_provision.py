"""阶段 2：建筑级设施配置共享与从 ESI 一键发现/迁移机库回归测试。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from api.routes.system import hangars as hangars_route
from services.storage import hangar_service, inventory_manager


class _ConnCtx:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def __enter__(self) -> sqlite3.Connection:
        return self._conn

    def __exit__(self, exc_type: Any, _exc: Any, _tb: Any) -> None:
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        self._conn.close()


class _FakeDB:
    def __init__(self, path: Path) -> None:
        self._path = str(path)

    def connect(self, alias: str, *_args: Any, **_kwargs: Any) -> _ConnCtx:
        assert alias == "user"
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        return _ConnCtx(conn)


def _setup_hangars_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_path = tmp_path / "user.db"
    cfg_path = tmp_path / "hangar_config.json"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE hangars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                notes TEXT DEFAULT '',
                solar_system_id INTEGER,
                facility_type TEXT,
                facility_tax REAL,
                rigs TEXT
            )
            """
        )
        conn.commit()
    finally:
        conn.close()

    fake_db: Any = _FakeDB(db_path)
    monkeypatch.setattr(hangar_service, "HANGAR_CONFIG_PATH", str(cfg_path))
    monkeypatch.setattr(hangar_service, "_default_db", lambda: fake_db)
    monkeypatch.setattr(inventory_manager, "get_hangars", lambda: hangar_service.get_hangars(_db=fake_db))
    monkeypatch.setattr(
        inventory_manager,
        "create_hangar",
        lambda name, solar_system_id=None: hangar_service.create_hangar(
            name, solar_system_id=solar_system_id, _db=fake_db
        ),
    )
    monkeypatch.setattr(
        inventory_manager,
        "update_hangar_system",
        lambda hid, sid: hangar_service.update_hangar_system(hid, sid, _db=fake_db),
    )
    monkeypatch.setattr(
        inventory_manager,
        "update_hangar_config",
        lambda hid, ft, tax, rigs: hangar_service.update_hangar_config(hid, ft, tax, rigs, _db=fake_db),
    )
    return db_path


def test_location_profile_syncs_all_bound_hangars_in_same_structure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_hangars_db(tmp_path, monkeypatch)
    h1 = inventory_manager.create_hangar("Freeport Mats", solar_system_id=30000145)
    h2 = inventory_manager.create_hangar("Freeport BPC", solar_system_id=30000145)
    h3 = inventory_manager.create_hangar("Jita Store", solar_system_id=30000142)

    hangar_service.save_hangar_esi_binding(
        h1, {"mode": "corp", "corporation_id": 99, "location_id": 1030000000001, "location_flag": "CorpSAG3"}
    )
    hangar_service.save_hangar_esi_binding(
        h2, {"mode": "corp", "corporation_id": 99, "location_id": 1030000000001, "location_flag": "CorpSAG4"}
    )
    hangar_service.save_hangar_esi_binding(
        h3, {"mode": "personal", "char_id": 1001, "location_id": 60003760, "location_flag": "Hangar"}
    )

    res = hangar_service.save_location_profile_and_sync_hangars(
        1030000000001,
        location_name="New Caldari - Freeport",
        solar_system_id=30000145,
        facility_type="azbel",
        facility_tax=1.5,
        rigs=[37180],
    )
    assert res["ok"] is True
    assert res["synced_hangar_ids"] == sorted([h1, h2])

    by_id = {int(h["id"]): h for h in inventory_manager.get_hangars()}
    assert by_id[h1]["facility_type"] == "azbel"
    assert by_id[h1]["facility_tax"] == pytest.approx(1.5)
    assert by_id[h2]["facility_type"] == "azbel"
    assert by_id[h2]["facility_tax"] == pytest.approx(1.5)
    assert by_id[h3]["facility_type"] is None


def test_provision_from_esi_creates_migrates_inherits_and_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_hangars_db(tmp_path, monkeypatch)
    old_manual = inventory_manager.create_hangar("旧矿仓")
    hangar_service.save_location_profile_and_sync_hangars(
        1030000000001,
        location_name="New Caldari - Freeport",
        solar_system_id=30000145,
        facility_type="raitaru",
        facility_tax=2.0,
        rigs=[],
    )
    events: list[tuple[str, Any]] = []
    monkeypatch.setattr(hangars_route.get_event_bus(), "publish", lambda evt, payload: events.append((evt, payload)))

    payload: dict[str, Any] = {
        "scope": "corp",
        "char_id": 1001,
        "corp_id": 98795184,
        "items": [
            {
                "location_id": 1030000000001,
                "location_name": "New Caldari - Freeport",
                "solar_system_id": 30000145,
                "location_flag": "CorpSAG3",
                "division_label": "CorpSAG3 · 制造材料",
                "hangar_name": "Freeport · 制造材料",
                "migrate_hangar_id": old_manual,
            },
            {
                "location_id": 1030000000001,
                "location_name": "New Caldari - Freeport",
                "solar_system_id": 30000145,
                "location_flag": "CorpSAG4",
                "division_label": "CorpSAG4 · T1蓝图copy",
                "hangar_name": "Freeport · T1蓝图copy",
            },
        ],
    }

    first = hangars_route.provision_hangars_from_esi(payload)
    assert first["ok"] is True
    assert len(first["migrated"]) == 1
    assert first["migrated"][0]["hangar_id"] == old_manual
    assert len(first["created"]) == 1
    new_hid = first["created"][0]["hangar_id"]

    by_id = {int(h["id"]): h for h in inventory_manager.get_hangars()}
    assert by_id[old_manual]["facility_type"] == "raitaru"
    assert by_id[old_manual]["solar_system_id"] == 30000145
    assert by_id[new_hid]["facility_type"] == "raitaru"
    assert hangar_service.get_hangar_esi_binding(old_manual)["location_flag"] == "CorpSAG3"
    assert hangar_service.get_hangar_esi_binding(new_hid)["location_flag"] == "CorpSAG4"

    # 重复执行幂等跳过新建
    second = hangars_route.provision_hangars_from_esi(
        {"scope": "corp", "char_id": 1001, "corp_id": 98795184, "items": [payload["items"][1]]}
    )
    assert len(second["created"]) == 0
    assert len(second["skipped"]) == 1


def test_provision_from_esi_multi_char_same_station_and_missing_migrate_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _setup_hangars_db(tmp_path, monkeypatch)
    monkeypatch.setattr(hangars_route.get_event_bus(), "publish", lambda *_a, **_kw: None)

    item = {
        "location_id": 60003760,
        "location_name": "Jita IV - Moon 4",
        "solar_system_id": 30000142,
        "location_flag": "Hangar",
        "division_label": "Hangar",
        "hangar_name": "Jita Personal",
    }
    res_a = hangars_route.provision_hangars_from_esi({"scope": "personal", "char_id": 1001, "items": [item]})
    res_b = hangars_route.provision_hangars_from_esi({"scope": "personal", "char_id": 1002, "items": [item]})
    assert len(res_a["created"]) == 1
    assert len(res_b["created"]) == 1
    assert res_a["created"][0]["hangar_id"] != res_b["created"][0]["hangar_id"]

    res_bad = hangars_route.provision_hangars_from_esi(
        {
            "scope": "personal",
            "char_id": 1003,
            "items": [{**item, "migrate_hangar_id": 99999}],
        }
    )
    assert res_bad["ok"] is False
    assert len(res_bad["migrated"]) == 0
    assert len(res_bad["errors"]) == 1
    assert "99999" not in hangar_service.get_all_hangar_esi_bindings()
