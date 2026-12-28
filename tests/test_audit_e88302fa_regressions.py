"""e88302fa 全量审计修复回归测试集。"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from api.routes.estimate_calc import _resolve_discount
from api.routes.estimate_parser import _parse_float, _parse_int, _parse_opt_nonneg_float
from api.routes.market import estimate_batch
from services.importers import getrigdata
from services.infra import seed_bootstrap
from services.market import (
    contract_service,
    multibuy_helper,
    price_refresh_service,
    system_kills_service,
    trade_math,
)


def test_estimate_parser_rejects_nan_and_inf() -> None:
    """_parse_int / _parse_float / _parse_opt_nonneg_float 必须拦截 NaN/Inf 且不抛 OverflowError。"""
    assert _parse_int("inf", 7) == 7
    assert _parse_int("-inf", 7) == 7
    assert _parse_int("nan", 7) == 7
    assert _parse_float("nan", 1.5) == 1.5
    assert _parse_float("inf", 1.5) == 1.5
    assert _parse_float("-inf", 1.5) == 1.5
    assert _parse_opt_nonneg_float("nan") is None
    assert _parse_opt_nonneg_float("inf") is None
    assert _parse_opt_nonneg_float("-1") is None
    assert _parse_opt_nonneg_float("2.5") == 2.5


def test_resolve_discount_nan_falls_back_to_one() -> None:
    """discount 为 NaN/Inf 时不得被 min(10.0, nan) 静默放大为 10.0。"""
    assert _resolve_discount({"discount": "nan"}) == 1.0
    assert _resolve_discount({"discount": "inf"}) == 1.0
    assert _resolve_discount({"discount": float("nan")}) == 1.0
    assert _resolve_discount({"discount": 0.95}) == 0.95


def test_market_estimate_rejects_non_finite_quantity() -> None:
    """/api/market/estimate 对 NaN/Inf quantity 必须返回 HTTP 400。"""
    with pytest.raises(HTTPException) as exc_info:
        estimate_batch({"items": [{"type_id": 34, "quantity": "nan"}]})
    assert exc_info.value.status_code == 400

    with pytest.raises(HTTPException) as exc_info2:
        estimate_batch({"items": [{"type_id": 34, "quantity": "inf"}]})
    assert exc_info2.value.status_code == 400


def test_relist_fee_per_update_zero_inputs_return_zero() -> None:
    """订单额或费率 ≤ 0 时改单费应为 0.0，不应收取 100 ISK 最低费。"""
    assert trade_math.relist_fee_per_update(0.0, 0.03, 5) == 0.0
    assert trade_math.relist_fee_per_update(-100.0, 0.03, 5) == 0.0
    assert trade_math.relist_fee_per_update(10000.0, 0.0, 5) == 0.0
    assert trade_math.relist_fee_per_update(1000.0, 0.01, 5) == 100.0


def test_price_refresh_parses_iso8601_and_sqlite_timestamps() -> None:
    """_parse_fetch_time_utc 应兼容 SQLite 空格格式与 ISO-8601（含 T/微秒/Z/+00:00）。"""
    dt1 = price_refresh_service._parse_fetch_time_utc("2026-12-28 01:02:03")
    dt2 = price_refresh_service._parse_fetch_time_utc("2026-12-28T01:02:03.123456Z")
    dt3 = price_refresh_service._parse_fetch_time_utc("2026-12-28T01:02:03+00:00")
    assert dt1 is not None and dt1.tzinfo == UTC
    assert dt2 is not None and dt2.tzinfo == UTC
    assert dt3 is not None and dt3.tzinfo == UTC
    assert price_refresh_service._parse_fetch_time_utc("not-a-timestamp") is None


def test_system_kills_cache_returns_copy_and_respects_stale_db() -> None:
    """get_system_kill_map 必须返回浅拷贝，且过期 DB 数据不得被标记为全新缓存。"""
    old_ts = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    system_kills_service._KILL_MAP_MEM = {}
    system_kills_service._KILL_MAP_TS = 0.0
    with patch.object(system_kills_service, "_load_from_db", return_value=({30000142: (5, 1)}, old_ts)):
        first = system_kills_service.get_system_kill_map()
        assert first == {30000142: (5, 1)}
        assert system_kills_service._KILL_MAP_TS == 0.0
        first[30000142] = (999, 999)
        assert system_kills_service._KILL_MAP_MEM[30000142] == (5, 1)


def test_multibuy_estimate_hauling_guards_malformed_fields() -> None:
    """estimate_hauling 遇到非法 type_id/price/volume 时不抛异常。"""
    res = multibuy_helper.estimate_hauling(
        [
            {"type_id": "bad", "name": "Tritanium", "quantity": 10, "unit_price": "nan", "volume": "inf"},
            {"type_id": 34, "name": "Tritanium", "quantity": 5, "unit_price": 10.0, "volume": 0.01},
        ]
    )
    assert res["total_quantity"] == 15
    assert res["total_value"] == pytest.approx(50.0)


def test_contract_service_build_where_ignores_malformed_numeric_filters() -> None:
    """_build_where 遇到非法 price_min/price_max/min_hours_left 不抛 ValueError。"""
    clause, params = contract_service._build_where(
        10000002,
        "item_exchange",
        {"price_min": "not-a-num", "price_max": "nan", "min_hours_left": "inf", "hide_expired": False},
    )
    assert "region_id = ?" in clause
    assert params == [10000002, "item_exchange"]


def test_seed_bootstrap_uses_safe_urlopen_and_wal_guard(tmp_path: Path) -> None:
    """seed_bootstrap 必须经 safe_urlopen 下载，并用 WAL 守护原子替换。"""
    target = tmp_path / "reference.db"
    src = tmp_path / "seed_ref.db"
    target.write_bytes(b"old-db")
    wal = tmp_path / "reference.db-wal"
    wal.write_bytes(b"uncheckpointed-wal")
    src.write_bytes(b"new-db")

    # 模拟 os.replace 失败时 WAL 必须被回滚保留
    with patch("services.infra.db_backup.os.replace", side_effect=[None, OSError("disk full"), None]):
        with pytest.raises(OSError):
            seed_bootstrap._replace_db_atomic(src, target)
    assert wal.exists()
    assert wal.read_bytes() == b"uncheckpointed-wal"

    # 验证下载路径走 update_mirror_fallback.safe_urlopen
    with (
        patch.object(seed_bootstrap.update_service, "_validate_download_url", return_value=(True, "")),
        patch.object(
            seed_bootstrap.update_mirror_fallback,
            "safe_urlopen",
            side_effect=RuntimeError("blocked redirect"),
        ) as mock_safe,
    ):
        ok = seed_bootstrap._download_seed_zip(tmp_path / "s.zip")
        assert ok is False
        assert mock_safe.called


def test_getrigdata_persists_security_multipliers(tmp_path: Path) -> None:
    """getrigdata.main 必须写入 sec_high_mult/sec_low_mult/sec_null_mult。"""
    db_file = tmp_path / "ref.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        "CREATE TABLE item (type_id INTEGER PRIMARY KEY, group_id INTEGER, category_id INTEGER, zh_name TEXT, en_name TEXT)"
    )
    conn.execute("INSERT INTO item VALUES (37178, 1816, 66, 'Rig', 'Rig')")
    conn.commit()
    conn.close()

    fake_bonus = {
        "type_id": 37178,
        "mat_bonus": -2.0,
        "time_bonus": -20.0,
        "cost_bonus": -10.0,
        "sec_high_mult": 1.0,
        "sec_low_mult": 1.9,
        "sec_null_mult": 2.1,
    }
    fake_client = MagicMock()
    fake_client.__aenter__.return_value = fake_client
    fake_client.__aexit__.return_value = None

    with (
        patch.object(getrigdata, "DB_PATH", str(db_file)),
        patch.object(getrigdata, "get_rig_type_ids", return_value=[37178]),
        patch("services.esi.client.APIClient", return_value=fake_client),
        patch.object(getrigdata, "fetch_rig_bonuses", return_value=fake_bonus),
    ):
        asyncio.run(getrigdata.main())

    conn = sqlite3.connect(db_file)
    row = conn.execute(
        "SELECT mat_bonus, time_bonus, cost_bonus, sec_high_mult, sec_low_mult, sec_null_mult "
        "FROM structure_rigs WHERE type_id = 37178"
    ).fetchone()
    conn.close()
    assert row == (-2.0, -20.0, -10.0, 1.0, 1.9, 2.1)


def test_multibuy_lookup_volumes_handles_missing_item_table(tmp_path: Path) -> None:
    """reference.db 存在但缺少 item 表时，estimate_hauling 不抛 OperationalError。"""
    empty_db = tmp_path / "empty_ref.db"
    sqlite3.connect(empty_db).close()
    res = multibuy_helper.estimate_hauling(
        [{"type_id": 34, "name": "Tritanium", "quantity": 5, "unit_price": 10.0}],
        db=empty_db,
    )
    assert res["total_quantity"] == 5
    assert res["total_value"] == pytest.approx(50.0)
