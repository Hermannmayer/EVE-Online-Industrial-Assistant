"""Regression tests for the 3402e2db full audit (Track 1 & Track 2)."""

from __future__ import annotations

import csv
import math
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

from api.routes.pulse._mer_helpers import _range_stats_from_points
from api.routes.pulse.watchlist import add_watchlist_item
from api.routes.query._dashboard_helpers import _build_asset_summary, _normalize_asset_row
from api.routes.system import characters as sys_characters
from api.routes.system import diagnostics as sys_diagnostics
from api.routes.system import esi_auth as sys_esi_auth
from api.routes.system import hangars as sys_hangars
from api.routes.system import init as sys_init
from api.routes.system import search as sys_search
from api.routes.system import settings as sys_settings
from core import eve_formulas, export_helper, formatting, search_history, single_instance
from core.cache import TtlLRUCache
from domain import bom, formulas, market_depth, research_value
from services.storage import inventory_import, wallet_import


class _StubBomReader:
    def product(self, product_type_id: int, activity: str = "manufacturing") -> tuple[int, int] | None:
        if product_type_id == 100:
            return (1000, 1)
        if product_type_id == 200:
            return (2000, 1)
        return None

    def materials(self, blueprint_type_id: int, activity: str = "manufacturing") -> list[tuple[int, int, int]]:
        if blueprint_type_id == 1000:
            return [(200, 10, 10)]
        if blueprint_type_id == 2000:
            return [(300, 100, 10)]
        return []


def test_export_formula_injection_sanitized(tmp_path: Path) -> None:
    csv_path = tmp_path / "out.csv"
    xlsx_path = tmp_path / "out.xlsx"
    headers = ["=SUM(A1:A2)", "Name"]
    rows = [["+cmd|' /C calc'!A0", "@evil", "-1+1", "\t=1", "\r=2", 42, "Normal"]]

    export_helper.export_to_csv(headers, rows, str(csv_path))
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        parsed = list(csv.reader(f))
    assert parsed[0][0] == "'=SUM(A1:A2)"
    assert parsed[1][0].startswith("'")
    assert parsed[1][1].startswith("'")
    assert parsed[1][2].startswith("'")
    assert parsed[1][3].startswith("'")
    assert parsed[1][4].startswith("'")
    assert parsed[1][5] == "42"
    assert parsed[1][6] == "Normal"

    export_helper.export_to_excel(headers, rows, str(xlsx_path))
    wb = load_workbook(xlsx_path, data_only=False)
    ws = wb.active
    assert ws["A1"].value == "'=SUM(A1:A2)"
    assert ws["A2"].value.startswith("'")
    assert ws["A2"].data_type == "s"
    assert ws["F2"].value == 42


def test_single_instance_mutex_name_uses_resolved_path(tmp_path: Path) -> None:
    p1 = tmp_path / "sub" / ".." / "inst.lock"
    p2 = tmp_path / "inst.lock"
    assert single_instance._mutex_name(p1) == single_instance._mutex_name(p2)


def test_walk_bom_zero_qty_and_sub_me() -> None:
    reader = _StubBomReader()
    zero_steps = list(bom.walk_bom(reader, 100, 0, me_level=10))
    assert len(zero_steps) == 1
    assert zero_steps[0].runs == 0
    assert zero_steps[0].blueprint is None

    nan_steps = list(bom.walk_bom(reader, 100, math.nan, me_level=10))
    assert len(nan_steps) == 1
    assert nan_steps[0].runs == 0

    # Root ME=10 applies to 100->200 (10*0.9=9), sub-component defaults to sub_me_level=0 (9*100=900)
    steps = list(bom.walk_bom(reader, 100, 1, me_level=10))
    leaf = [s for s in steps if s.type_id == 300][0]
    assert leaf.qty == 900


def test_research_value_exponential_hours() -> None:
    steps = research_value.research_steps(
        base_qty=1000,
        unit_price=100.0,
        base_first_level_seconds=1050.0,
    )
    assert len(steps) == 10
    assert steps[0].isk_per_hour is not None
    assert steps[-1].isk_per_hour is not None
    assert steps[0].isk_per_hour > steps[-1].isk_per_hour * 500


def test_search_history_atomic_and_corrupt_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "history.json"
    monkeypatch.setattr(search_history, "HISTORY_FILE", target)
    target.write_text('{"not": "a list"}', encoding="utf-8")
    assert search_history.load_search_history() == []
    search_history.add_search_history("Tritanium")
    loaded = search_history.load_search_history()
    assert len(loaded) == 1 and loaded[0]["query"] == "Tritanium"


def test_formatting_and_formulas_nan_inf_guards() -> None:
    assert formatting.fmt_isk_exact(math.nan) == "0"
    assert formatting.fmt_isk_exact(math.inf) == "0"
    assert formatting.fmt_tag(math.nan) == "0万 D"

    assert eve_formulas.calc_broker_rate({}, {}, structure_broker_fee_pct=math.nan) == eve_formulas.BROKER_FEE_BASE
    assert eve_formulas.calc_relist_fee(1000.0, 0.0, 3.0, math.nan) == pytest.approx(30.0)
    assert math.isfinite(eve_formulas.calc_refining_yield({}, station_base=math.nan))

    assert (
        market_depth.sell_price_reliable(
            {"sell_price": 100.0, "buy_price": 90.0, "sell_volume": math.inf, "buy_volume": 100}
        )
        is False
    )
    with pytest.raises(ValueError):
        market_depth.depth_price([(100.0, 10)], "invalid")
    assert market_depth.depth_price([(math.nan, 10), (100.0, -5), (120.0, 2)], market_depth.SELL) == 120.0

    assert formulas.calc_material_per_run(0, me_level=10) == 0
    assert formulas.calc_material_per_run(-5, me_level=10) == 0
    fees = formulas.calc_job_cost_fees(12345.67, 0.0432, 0.99, 0.0025, 0.04, 0.0025)
    assert fees["total_fee"] == round(fees["system_cost"] + fees["facility_tax"] + fees["scc"] + fees["alpha_tax"], 2)


def test_ttl_cache_monotonic_and_eviction() -> None:
    cache = TtlLRUCache(max_size=2, ttl_seconds=60)
    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.get("a") == 1
    cache.set("c", 3)
    assert cache.get("b") is None
    assert cache.get("a") == 1 and cache.get("c") == 3


def test_import_parsers_reject_negative_values() -> None:
    parsed = inventory_import.split_clipboard_lines("Tritanium\t-50")
    assert parsed[0]["qty"] == 1
    rows, _ = wallet_import.parse_purchase_records("2026.01.01 12:00\t10\tTritanium*\t-50 ISK\t-500 ISK\tSeller")
    assert len(rows) == 1
    assert rows[0]["unit_price"] == pytest.approx(50.0)


def test_api_system_validation_guards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(HTTPException) as exc:
        sys_characters.calc_character_market({"standings": {"jita": {"faction_standing": "bad"}}})
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc:
        sys_characters.calc_character_market({"standings": {"jita": {"faction_standing": True}}})
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc:
        sys_characters.calc_character_market({"skills": {"Accounting": True}})
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc:
        sys_hangars.create_hangar({"name": "H1", "facility_tax": math.nan})
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc:
        sys_hangars.set_default_hangars({"mat": True})
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc:
        add_watchlist_item({"type_id": True})
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc:
        add_watchlist_item({"type_id": "abc"})
    assert exc.value.status_code == 400

    # diagnostics restore_backup rejects directory / missing file with 400/404 instead of 500
    monkeypatch.setattr(sys_diagnostics.db_backup, "backup_dir", lambda: str(tmp_path))
    with pytest.raises(HTTPException) as exc:
        sys_diagnostics.restore_backup({"path": "."})
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        sys_diagnostics.restore_backup({"path": "missing.db"})
    assert exc.value.status_code == 404

    # ui-layout rejects invalid key and oversized payload
    with pytest.raises(HTTPException) as exc:
        sys_settings.set_ui_layout("bad key with spaces!", {"value": 1})
    assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        sys_settings.set_ui_layout("valid_key", {"value": "x" * 20000})
    assert exc.value.status_code == 400


def test_search_items_rejects_unicode_digits_and_huge_ints(monkeypatch: pytest.MonkeyPatch) -> None:
    called_sql: list[str] = []

    class _FakeDb:
        def query_all(self, db_name: str, sql: str, params: tuple = ()):
            called_sql.append(sql)
            return []

    monkeypatch.setattr(sys_search, "get_db", lambda: _FakeDb())
    assert sys_search.search_items("²", limit=40) == []
    assert sys_search.search_items("9" * 40, limit=40) == []
    assert all("LIKE ?" in s for s in called_sql)


def test_mer_and_dashboard_helpers_filter_non_finite() -> None:
    stats = _range_stats_from_points([{"value": math.nan}, {"value": 100.0}, {"value": math.inf}, {"value": 120.0}])
    assert stats["count"] == 2
    assert stats["start"] == 100.0
    assert stats["end"] == 120.0

    row = _normalize_asset_row({"date": "2026-01-01", "total": math.nan, "wallet": math.inf})
    assert row["total"] == 0.0 and row["wallet"] == 0.0
    summary = _build_asset_summary([row], None)
    assert all(item["latest"] == 0.0 for item in summary)


def test_init_wizard_does_not_overwrite_finished_state(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeSignal:
        def connect(self, _slot):
            pass

        def disconnect(self, _slot):
            pass

    class _FakeInitSvc:
        step_started = _FakeSignal()
        step_progress = _FakeSignal()
        step_completed = _FakeSignal()

        def start(self, targets, use_seed=True):
            return {k: {"ok": True} for k in targets}

        def cancel(self):
            pass

        def get_errors(self):
            return {}

    class _SyncJobMgr:
        def submit(self, kind, title, fn, dedup_key=None):
            fn(SimpleNamespace(cancelled=False), lambda *a, **k: None)
            return SimpleNamespace(id="job-sync-1", to_dict=lambda: {"id": "job-sync-1", "status": "completed"})

    monkeypatch.setattr(sys_init, "get_job_manager", lambda: _SyncJobMgr())
    monkeypatch.setattr(sys_init, "publish_event", lambda *a, **k: None)
    monkeypatch.setattr(sys_init, "get_init_status", lambda **k: {"running": False})
    monkeypatch.setattr(sys_init.init_service, "InitService", _FakeInitSvc)
    first_key = sys_init.init_service.STEPS[0].key
    sys_init.run_init_wizard({"action": "start", "step_keys": [first_key]})
    with sys_init._INIT_STATE_LOCK:
        assert sys_init._INIT_STATE["running"] is False


def test_esi_auth_persist_rejects_bool_and_nan_cid(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[dict] = []
    monkeypatch.setattr(sys_esi_auth.char_config_resolver, "load_all_data", lambda: {"characters": {}})
    monkeypatch.setattr(sys_esi_auth.char_config_resolver, "save_all_data", lambda d: saved.append(d))
    monkeypatch.setattr(sys_esi_auth, "get_event_bus", lambda: SimpleNamespace(publish=lambda *a, **k: None))
    monkeypatch.setattr(sys_esi_auth, "_implants_to_three_slots", lambda _raw: ([None, None, None], []))

    res = sys_esi_auth._persist_esi_character(
        {"character_name": "PilotA", "character_id": math.nan, "skills": {}, "implants": []}, None
    )
    assert res["character_id"] is None
    res2 = sys_esi_auth._persist_esi_character(
        {"character_name": "PilotB", "character_id": True, "skills": {}, "implants": []}, None
    )
    assert res2["character_id"] is None


def test_hangar_delete_propagates_non_missing_table_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    from services.storage import hangar_service

    class _LockedConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self):
            return self

        def execute(self, *args, **kwargs):
            raise sqlite3.OperationalError("database is locked")

    fake_db = SimpleNamespace(connect=lambda *_a, **_k: _LockedConn())
    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        hangar_service.delete_hangar(1, _db=fake_db)  # type: ignore[arg-type]
