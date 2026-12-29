"""估价剪贴板解析器单元测试 — 覆盖 D-Scan、Killmail、小数数量与状态后缀剥离。"""

from __future__ import annotations

from api.routes.estimate_parser import _parse_clipboard


def test_parse_dscan_four_columns() -> None:
    text = "587\tRifter\tFrigate\t1.5 AU\n24698\tDrake\tBattlecruiser\t45 km\n19720\tRevelation\tDreadnought\t-\n"
    entries, fmt = _parse_clipboard(text)
    assert fmt == "dscan"
    assert [(e["name"], e["qty"]) for e in entries] == [
        ("Rifter", 1),
        ("Drake", 1),
        ("Revelation", 1),
    ]


def test_parse_killmail_skips_headers_and_strips_location_suffixes() -> None:
    text = (
        "2026.12.29 12:34\n"
        "Victim: Test Pilot\n"
        "Corp: Example Corp\n"
        "Alliance: Example Alliance\n"
        "Destroyed: Rifter\n"
        "System: Jita\n"
        "Security: 0.9\n"
        "Damage Taken: 1234\n"
        "Involved parties:\n"
        "Destroyed items:\n"
        "Tritanium (Cargo)\t1,000.0\t10.0 m3\n"
        "Hammerhead II (Drone Bay)\t5\n"
        "Warp Scrambler II (damaged)\n"
        "Pyerite（包装）\t2.0\n"
    )
    entries, _ = _parse_clipboard(text)
    assert [(e["name"], e["qty"]) for e in entries] == [
        ("Tritanium", 1000),
        ("Hammerhead II", 5),
        ("Warp Scrambler II", 1),
        ("Pyerite", 2),
    ]
    assert entries[0]["clip_vol"] == 10.0


def test_parse_decimal_quantity_without_corrupting_volume() -> None:
    text = "Tritanium\t2,500.0\t25.0 m3\n"
    entries, fmt = _parse_clipboard(text)
    assert fmt == "hangar"
    assert len(entries) == 1
    assert entries[0]["name"] == "Tritanium"
    assert entries[0]["qty"] == 2500
    assert entries[0]["clip_vol"] == 25.0
