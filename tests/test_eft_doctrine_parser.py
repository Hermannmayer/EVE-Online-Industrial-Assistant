"""战备配船单 EFT 多段空行、/OFFLINE、空槽位与元数据提取回归测试。"""

from __future__ import annotations

from api.routes.estimate_parser import _parse_clipboard, extract_eft_metadata


def test_eft_multiline_blank_sections_offline_and_comma_ammo() -> None:
    fit_text = """[Sabre, Fleet Interdictor]

Nanofiber Internal Structure II
Damage Control II /OFFLINE

5MN Y-T8 Compact Microwarpdrive
Warp Scrambler II

125mm Gatling AutoCannon II, Republic Fleet Phased Plasma S
Interdiction Sphere Launcher I, Warp Disrupt Probe
[Empty High slot]

Small Hyperspatial Velocity Optimizer II

Hobgoblin II x5

Nanite Repair Paste x100
"""
    meta = extract_eft_metadata(fit_text)
    assert meta == {"ship_name": "Sabre", "fit_name": "Fleet Interdictor"}

    entries, fmt = _parse_clipboard(fit_text)
    assert fmt == "eft"
    names_qty = [(e["name"], e["qty"]) for e in entries]
    assert ("Sabre", 1) in names_qty
    assert ("Damage Control II", 1) in names_qty
    assert ("125mm Gatling AutoCannon II", 1) in names_qty
    assert ("Republic Fleet Phased Plasma S", 1) in names_qty
    assert ("Interdiction Sphere Launcher I", 1) in names_qty
    assert ("Warp Disrupt Probe", 1) in names_qty
    assert ("Hobgoblin II", 5) in names_qty
    assert ("Nanite Repair Paste", 100) in names_qty
    assert not any("Empty" in n for n, _ in names_qty)
    assert not any("OFFLINE" in n for n, _ in names_qty)


def test_extract_eft_metadata_returns_none_for_non_eft() -> None:
    assert extract_eft_metadata("Tritanium\t100\nPyerite\t50") is None
    assert extract_eft_metadata("") is None
