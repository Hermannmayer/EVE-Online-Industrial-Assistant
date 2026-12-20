"""Market Monitor v10 — Section 6 supplementary & copilot capabilities regression tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock


def test_sync_event_bus_and_queued_bridge_signature() -> None:
    """Sync event bus broadcasts (domains, generation) and MarketPulseBridge._on_sync_event accepts 2 args."""
    from services import data_sync_service

    received: list[tuple[list[str], int]] = []

    def _cb(domains: list[str], gen: int) -> None:
        received.append((list(domains), int(gen)))

    data_sync_service.subscribe_sync_event(_cb)
    try:
        gen = data_sync_service.bump_cache_generation()
        assert len(received) >= 1
        assert received[-1][1] == gen
    finally:
        data_sync_service.unsubscribe_sync_event(_cb)

    import inspect

    from ui_qml.bridge.market_pulse_bridge import MarketPulseBridge

    sig = inspect.signature(MarketPulseBridge._on_sync_event)
    assert len(sig.parameters) >= 3  # self, domains, generation


def test_bom_cost_engine_me_formula() -> None:
    """Shared BOM cost engine applies EVE ceil ME formula accurately."""
    from services.bom_cost_engine import _calc_effective_qty

    assert _calc_effective_qty(100, me=10, runs=1) == 90
    assert _calc_effective_qty(1, me=10, runs=1) == 1
    assert _calc_effective_qty(15, me=10, runs=1) == 14  # ceil(13.5) = 14


def test_ai_bridge_card_proposals_and_cancel_slot_exist(qtbot) -> None:
    """AiBridge exposes proposeWatchlistFromCard, proposeBuildFromCard, and cancelInTabQa."""
    from ui_qml.bridge.ai_bridge import AiBridge

    bridge = AiBridge.__new__(AiBridge)
    # Initialize minimal attributes for slot verification
    from PySide6.QtCore import QObject

    QObject.__init__(bridge)
    bridge._last_proposal = {}
    bridge._applied_note = ""
    bridge._chat_opened = True
    bridge._hangar_id = 1
    bridge._in_tab_qa_cancelled = False
    bridge._in_tab_qa_worker = None
    bridge._in_tab_qa_busy = True
    bridge._in_tab_qa_question = "test?"
    bridge.openChat = MagicMock()

    bridge.proposeWatchlistFromCard(34, "Tritanium", 4.5, 5.5)
    assert bridge._last_proposal.get("kind") == "watchlist"
    items = bridge._last_proposal.get("items") or []
    assert len(items) == 1
    assert items[0]["type_id"] == 34
    assert items[0]["buy_threshold"] == 4.5
    assert items[0]["sell_threshold"] == 5.5

    bridge.proposeBuildFromCard(587, "Rifter", 3)
    assert bridge._last_proposal.get("kind") == "build"
    b_items = bridge._last_proposal.get("items") or []
    assert len(b_items) == 1
    assert b_items[0]["type_id"] == 587
    assert b_items[0]["runs"] == 3

    bridge.cancelInTabQa()
    assert bridge._in_tab_qa_cancelled is True
    assert bridge._in_tab_qa_busy is False


def test_lp_row_dual_profit_and_liquidity_score() -> None:
    """_format_lp_row computes instant/order ISK/LP and liquidityScore without AttributeError."""
    from ui_qml.bridge.market_pulse_bridge import MarketPulseBridge

    bridge = MarketPulseBridge.__new__(MarketPulseBridge)
    bridge._tax_sales = 5
    bridge._tax_broker = 5
    bridge._lp_price_mode = "sell"
    bridge._favorite_lp_corps = ["Caldari Navy"]

    row = bridge._format_lp_row(
        {
            "faction": "Caldari State",
            "corp_id": 1000035,
            "corp_name": "Caldari Navy",
            "type_id": 12345,
            "name": "Caldari Navy Ballistic Control System",
            "lp_cost": 40000,
            "isk_cost": 40_000_000,
            "qty": 1,
            "product_qty": 1,
            "sell_price": 120_000_000,
            "buy_price": 105_000_000,
            "daily_isk_30d": 5_000_000_000,
            "daily_vol_30d": 42,
            "reliable": True,
        },
        price_mode="sell",
        tax_rate=0.036,
    )
    assert row["orderIskPerLpText"] != "—"
    assert row["instantIskPerLpText"] != "—"
    assert row["liquidityScore"] > 0
    assert row["isFavoriteCorp"] is True


def test_v10_qml_structural_invariants() -> None:
    """All v10 QML files wire key features and follow hard repo rules."""
    root = Path(__file__).resolve().parents[1] / "ui_qml" / "qml" / "pages"
    mm = (root / "MarketMonitorPage.qml").read_text(encoding="utf-8")
    assert "aiAlertCount" in mm

    lp = (root / "market_pulse" / "LpStorePane.qml").read_text(encoding="utf-8")
    assert "setLpSortBy" in lp
    assert "getLpBpcBreakdown" in lp
    assert "toggleFavoriteLpCorp" in lp
    assert "isCompact" in lp

    ai = (root / "market_pulse" / "AiInvestmentPane.qml").read_text(encoding="utf-8")
    assert "proposeWatchlistFromCard" in ai
    assert "proposeBuildFromCard" in ai
    assert "cancelInTabQa" in ai
    assert "isFinite(" in ai

    chart = (root / "market_pulse" / "PulseChartPanel.qml").read_text(encoding="utf-8")
    assert "klineRefLines" in chart
    assert "copyMultibuyById" in chart

    # Hard repo rules: zero Canvas / Theme.fs / FSection / TapHandler in code
    for rel in [
        "MarketMonitorPage.qml",
        "market_pulse/PulseChartPanel.qml",
        "market_pulse/PulseDetailDrawer.qml",
        "market_pulse/LpStorePane.qml",
        "market_pulse/MacroMatrixPane.qml",
        "market_pulse/PulseMoverTables.qml",
        "market_pulse/AiInvestmentPane.qml",
    ]:
        import re

        text = (root / rel).read_text(encoding="utf-8")
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        code_lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("//")]
        code = "\n".join(code_lines)
        assert "Theme.fs(" not in code, f"Theme.fs found in {rel}"
        assert "Canvas {" not in code, f"Canvas found in {rel}"
        assert "FSection" not in code, f"FSection found in {rel}"
        assert "TapHandler" not in code, f"TapHandler found in {rel}"
