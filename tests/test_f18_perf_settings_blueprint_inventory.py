"""F18 性能回归：load_settings 进程内缓存与蓝图产物名批量查询（消除 N+1）。"""

import json

import pytest

import services.infra.name_resolver as name_resolver
import services.infra.user_settings as us
from services.storage import blueprint_inventory_service as bis


@pytest.fixture
def settings_path(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(us, "SETTINGS_PATH", str(path))
    monkeypatch.setattr(us, "_SETTINGS_CACHE", None)
    return path


def _write_settings(path, data):
    payload = {"settings_version": us.SETTINGS_SCHEMA_VERSION, **data}
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_load_settings_cache_hit_returns_deep_copy(settings_path, monkeypatch):
    """同 stat 的第二次读取命中缓存；调用方修改返回值不污染缓存。"""
    _write_settings(settings_path, {"theme": "dark", "nested": {"a": 1}})
    reads = []
    real_read = us._read_raw
    monkeypatch.setattr(us, "_read_raw", lambda: reads.append(1) or real_read())

    first = us.load_settings()
    second = us.load_settings()

    assert len(reads) == 1, "同 stat 的重复读取应命中缓存"
    assert first == second

    first["theme"] = "mutated"
    first["nested"]["a"] = 999
    third = us.load_settings()

    assert len(reads) == 1
    assert third["theme"] == "dark"
    assert third["nested"]["a"] == 1, "缓存命中必须返回深拷贝"


def test_save_settings_refreshes_cache(settings_path, monkeypatch):
    """save_settings 写盘后立即刷新缓存，紧随其后的读取不再回读文件。"""
    _write_settings(settings_path, {"theme": "dark"})
    reads = []
    real_read = us._read_raw
    monkeypatch.setattr(us, "_read_raw", lambda: reads.append(1) or real_read())

    assert us.load_settings()["theme"] == "dark"
    assert len(reads) == 1

    us.save_settings({"theme": "light"})
    assert len(reads) == 2, "save_settings 自身做一次 read-modify-write"

    assert us.load_settings()["theme"] == "light"
    assert len(reads) == 2, "save_settings 后应直接命中刷新过的缓存"


def test_load_settings_cache_invalidated_when_file_changes(settings_path):
    """文件被外部改写（stat 变化）后，缓存不再返回旧值。"""
    _write_settings(settings_path, {"theme": "dark"})
    assert us.load_settings()["theme"] == "dark"

    _write_settings(settings_path, {"theme": "light", "extra": "x" * 100})
    data = us.load_settings()

    assert data["theme"] == "light"
    assert data["extra"] == "x" * 100


def test_load_settings_cache_not_used_after_file_removed(settings_path):
    """文件删除后返回 {}，不得回落到缓存里的旧内容。"""
    _write_settings(settings_path, {"theme": "dark"})
    assert us.load_settings()["theme"] == "dark"

    settings_path.unlink()

    assert us.load_settings() == {}


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, sql, params=()):
        return self

    def fetchall(self):
        return list(self._rows)


class _FakeConn:
    def __init__(self, rows):
        self._rows = rows

    def cursor(self):
        return _FakeCursor(self._rows)

    def execute(self, sql, params=()):
        return _FakeCursor(self._rows)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeDb:
    def __init__(self, rows):
        self.rows = rows

    def connect(self, *aliases):
        return _FakeConn(self.rows)


def test_get_blueprint_product_info_batch_uses_single_name_batch(monkeypatch):
    """多张蓝图只做一次批量查名，不再在循环内逐条 resolve_item_name。"""
    rows = [(100, 2001, 2, 3600), (101, 2002, 1, 7200)]
    single_calls = []
    batch_calls = []

    def _single(conn, type_id):
        single_calls.append(type_id)
        return f"single-{type_id}"

    def _batch(conn, type_ids):
        batch_calls.append(list(type_ids))
        return {2001: "产物甲", 2002: "产物乙"}

    monkeypatch.setattr(name_resolver, "resolve_item_name", _single)
    monkeypatch.setattr(name_resolver, "resolve_item_names_batch", _batch)

    result = bis.get_blueprint_product_info_batch([100, 101], _db=_FakeDb(rows))

    assert single_calls == [], "不得回退到逐条查名"
    assert batch_calls == [[2001, 2002]], "一次批量查询应覆盖全部产物"
    assert result[100] == {
        "product_type_id": 2001,
        "product_name": "产物甲",
        "product_quantity": 2,
        "base_time": 3600,
    }
    assert result[101]["product_name"] == "产物乙"
