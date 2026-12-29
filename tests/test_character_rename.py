"""人物受控级联重命名与孤立产线角色修复回归测试。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from api.routes.system import characters as char_routes
from services.esi import char_config_resolver


class _DummyConnCtx:
    def __init__(self, db_path: Path) -> None:
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row

    def __enter__(self) -> sqlite3.Connection:
        return self._conn

    def __exit__(self, *args: Any) -> None:
        self._conn.close()


class _DummyDB:
    def __init__(self, db_path: Path) -> None:
        self._path = db_path

    def connect(self, *_args: Any) -> _DummyConnCtx:
        return _DummyConnCtx(self._path)

    def query_all(self, _alias: str, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return list(conn.execute(sql, params).fetchall())


def _setup_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, dict[str, Any]]:
    db_path = tmp_path / "user.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE production_plans (id INTEGER PRIMARY KEY, char_name TEXT)")
    conn.execute("CREATE TABLE esi_tokens (character_id INTEGER PRIMARY KEY, character_name TEXT)")
    conn.execute("INSERT INTO production_plans (id, char_name) VALUES (1, 'Meyer Hermann')")
    conn.execute("INSERT INTO production_plans (id, char_name) VALUES (2, 'Meyer Hermann')")
    conn.execute("INSERT INTO esi_tokens (character_id, character_name) VALUES (12345, 'Meyer Hermann')")
    conn.commit()
    conn.close()

    store: dict[str, Any] = {
        "current": "Meyer Hermann",
        "characters": {
            "Meyer Hermann": {
                "skills": {"工业理论": 5},
                "implants": [None, None, None],
                "market": {"jita": {"faction_standing": 5.0, "corp_standing": 5.0}},
            }
        },
    }

    dummy_db = _DummyDB(db_path)
    monkeypatch.setattr(char_routes, "get_db", lambda: dummy_db)
    monkeypatch.setattr(char_config_resolver, "load_all_data", lambda: store)

    def _save(data: dict[str, Any]) -> None:
        store.clear()
        store.update(data)

    monkeypatch.setattr(char_config_resolver, "save_all_data", _save)
    monkeypatch.setattr(
        char_routes.esi_oauth_service,
        "list_token_rows",
        lambda: [{"character_id": 12345, "character_name": "Meyer Hermann"}],
    )
    return db_path, store


def test_rename_character_cascades_plans_and_preserves_esi_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path, store = _setup_env(tmp_path, monkeypatch)
    res = char_routes.rename_character({"old_name": "Meyer Hermann", "new_name": "主号-工业"})

    assert res["ok"] is True
    assert res["updated_plans"] == 2
    assert "主号-工业" in store["characters"]
    assert "Meyer Hermann" not in store["characters"]
    assert store["characters"]["主号-工业"]["esi_name"] == "Meyer Hermann"
    assert store["characters"]["主号-工业"]["esi_character_id"] == 12345
    assert store["current"] == "主号-工业"

    conn = sqlite3.connect(str(db_path))
    names = [r[0] for r in conn.execute("SELECT char_name FROM production_plans ORDER BY id").fetchall()]
    conn.close()
    assert names == ["主号-工业", "主号-工业"]


def test_detect_and_adopt_orphan_merge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _db_path, store = _setup_env(tmp_path, monkeypatch)
    store["current"] = "1"
    store["characters"] = {
        "1": {
            "skills": {"工业理论": 5},
            "implants": [None, None, None],
            "market": {"jita": {"faction_standing": 5.0, "corp_standing": 5.0}},
        }
    }

    listing = char_routes.get_characters()
    assert listing["orphan_names"] == ["Meyer Hermann"]
    assert listing["orphan_counts"]["Meyer Hermann"] == 2

    merged = char_routes.adopt_orphan_character({"orphan_name": "Meyer Hermann", "merge_from": "1"})
    assert merged["ok"] is True
    assert merged["orphan_names"] == []
    assert "Meyer Hermann" in store["characters"]
    assert "1" not in store["characters"]
    assert store["characters"]["Meyer Hermann"]["skills"]["工业理论"] == 5
