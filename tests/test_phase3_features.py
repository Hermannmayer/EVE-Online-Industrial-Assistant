"""Phase 3 三项高 ROI 业务能力（Multibuy+运费 / EVE 压价 / 脱敏诊断包）单元测试。"""

from __future__ import annotations

import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from domain.eve_tick import next_undercut_price, round_eve_price, undercut_net_margin
from services.diagnostic_bundle import export_diagnostic_bundle
from services.multibuy_helper import estimate_hauling, format_multibuy


def test_format_multibuy_basic_and_filtering() -> None:
    text = format_multibuy(
        [
            {"name": "Tritanium", "quantity": 1000},
            {"name": " 三钛合金 ", "quantity": 250},
            {"name": "", "quantity": 10},
            {"name": "Pyerite", "quantity": 0},
            {"name": "Mexallon", "quantity": -5},
        ]
    )
    assert text == "Tritanium 1000\n三钛合金 250"
    assert format_multibuy([]) == ""


def test_estimate_hauling_with_real_sqlite(tmp_path: Path) -> None:
    ref_db = tmp_path / "reference.db"
    conn = sqlite3.connect(ref_db)
    conn.execute(
        """
        CREATE TABLE item (
            type_id INTEGER PRIMARY KEY,
            en_name TEXT,
            zh_name TEXT,
            volume REAL
        )
        """
    )
    conn.executemany(
        "INSERT INTO item (type_id, en_name, zh_name, volume) VALUES (?, ?, ?, ?)",
        [
            (34, "Tritanium", "三钛合金", 0.01),
            (587, "Rifter", "裂谷级", 27500.0),
        ],
    )
    conn.commit()
    conn.close()

    result = estimate_hauling(
        [
            {"type_id": 34, "name": "Tritanium", "quantity": 1000, "unit_price": 5.0},
            {"name": "裂谷级", "quantity": 2, "unit_price": 500000.0},
        ],
        db=ref_db,
        isk_per_m3=800.0,
        collateral_rate=0.01,
    )

    assert result["volume_m3"] == pytest.approx(55010.0)
    assert result["total_value"] == pytest.approx(1005000.0)
    expected_cost = 55010.0 * 800.0 + 1005000.0 * 0.01
    assert result["hauling_cost"] == pytest.approx(expected_cost)
    assert result["total_quantity"] == 1002
    assert result["unit_hauling_cost"] == pytest.approx(expected_cost / 1002)
    assert len(result["items"]) == 2
    assert result["items"][0]["unit_hauling_cost"] == pytest.approx(0.01 * 800.0 + 5.0 * 0.01)


def test_round_eve_price() -> None:
    assert round_eve_price(0.0) == 0.0
    assert round_eve_price(-12.3) == 0.0
    assert round_eve_price(float("nan")) == 0.0
    assert round_eve_price(123456.0) == 123500.0
    assert round_eve_price(999.94) == 999.9
    assert round_eve_price(999.96) == 1000.0
    assert round_eve_price(100.04) == 100.0


def test_next_undercut_price_sell_and_buy_boundaries() -> None:
    assert next_undercut_price(1000.0, side="sell") == 999.9
    assert next_undercut_price(999.9, side="sell") == 999.8
    assert next_undercut_price(100.0, side="sell") == 99.99
    assert next_undercut_price(1001.0, side="sell") == 1000.0

    assert next_undercut_price(999.9, side="buy") == 1000.0
    assert next_undercut_price(99.99, side="buy") == 100.0
    assert next_undercut_price(1000.0, side="buy") == 1001.0
    assert next_undercut_price(0.0, side="sell") == 0.0

    with pytest.raises(ValueError):
        next_undercut_price(100.0, side="invalid")


def test_undercut_net_margin() -> None:
    margin = undercut_net_margin(
        1000.0,
        800.0,
        broker_rate=0.03,
        sales_tax_rate=0.02,
    )
    assert margin == pytest.approx((1000.0 * 0.95 - 800.0) / 1000.0)
    assert undercut_net_margin(0.0, 100.0) == 0.0


def test_export_diagnostic_bundle_sanitizes_secrets_and_excludes_sensitive_files(
    tmp_path: Path,
) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "app.log").write_text(
        "INFO key=sk-abc123XYZ_999\n"
        "DEBUG Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig\n",
        encoding="utf-8",
    )
    (log_dir / "user.db").write_bytes(b"SQLite format 3\x00secret")
    (log_dir / "esi_tokens").write_text("refresh_token=super_secret", encoding="utf-8")

    settings_path = tmp_path / "settings.json"
    settings_path.write_text(
        json.dumps(
            {
                "theme": "dark",
                "ai": {
                    "provider": "openai",
                    "api_key_enc": "DPAPI_ENCRYPTED_BLOB",
                    "note": "Bearer temp_token_123",
                },
                "esi_tokens": {"char1": "secret_refresh"},
            }
        ),
        encoding="utf-8",
    )

    dest_zip = tmp_path / "out" / "diag.zip"
    out_path = export_diagnostic_bundle(
        dest_zip,
        log_dir=log_dir,
        settings_path=settings_path,
    )

    assert out_path == dest_zip
    assert dest_zip.is_file()

    with zipfile.ZipFile(dest_zip, "r") as zf:
        names = set(zf.namelist())
        assert "env.json" in names
        assert "settings.json" in names
        assert "logs/app.log" in names
        assert all("user.db" not in name for name in names)
        assert all("esi_tokens" not in name for name in names)

        env_data = json.loads(zf.read("env.json").decode("utf-8"))
        assert "app_version" in env_data
        assert "python" in env_data

        log_text = zf.read("logs/app.log").decode("utf-8")
        assert "sk-abc123XYZ_999" not in log_text
        assert "eyJhbGciOiJIUzI1NiJ9" not in log_text
        assert "[REDACTED_API_KEY]" in log_text
        assert "Bearer [REDACTED]" in log_text

        exported_settings = json.loads(zf.read("settings.json").decode("utf-8"))
        assert exported_settings["theme"] == "dark"
        assert "api_key_enc" not in exported_settings["ai"]
        assert "esi_tokens" not in exported_settings
        assert "temp_token_123" not in exported_settings["ai"]["note"]
