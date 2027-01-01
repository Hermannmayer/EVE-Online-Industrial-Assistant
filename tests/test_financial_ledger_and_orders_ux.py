"""回归测试：盈亏榜原料过滤、离线手动记账、ESI 连接状态与订单簿 region_id 支持。"""

from __future__ import annotations

from services.market import financial_ledger_service as fl_svc


def test_financial_items_only_sold_and_hide_materials(monkeypatch) -> None:
    fake_data = {
        "ok": True,
        "owner": "all",
        "range_key": "30d",
        "exclude_internal": True,
        "owners": [],
        "settings": {"fuel_blocks_as_expense": False, "last_synced_at": "2027-01-01"},
        "kpi": {},
        "expense_breakdown": {},
        "daily_series": [],
        "top_profit": [],
        "top_loss": [],
        "items": [
            {"type_id": 34, "name": "Tritanium", "sold_qty": 0, "bought_qty": 1000, "is_industrial": False},
            {"type_id": 35, "name": "Pyerite", "sold_qty": 100, "bought_qty": 200, "is_industrial": False},
            {"type_id": 587, "name": "Rifter", "sold_qty": 2, "bought_qty": 0, "is_industrial": True},
        ],
    }
    monkeypatch.setattr(fl_svc, "_compute_cached", lambda **_kw: fake_data)
    monkeypatch.setattr(fl_svc, "_load_base_material_ids", lambda tids: {t for t in tids if t in (34, 35)})

    res_default = fl_svc.get_financial_items()
    assert [x["type_id"] for x in res_default["items"]] == [35, 587]

    res_hide_mat = fl_svc.get_financial_items(only_sold=True, hide_materials=True)
    assert [x["type_id"] for x in res_hide_mat["items"]] == [587]

    res_all = fl_svc.get_financial_items(only_sold=False, hide_materials=False)
    assert [x["type_id"] for x in res_all["items"]] == [34, 35, 587]


def test_manual_ledger_entry_and_validation() -> None:
    bad = fl_svc.add_manual_ledger_entry(type_id=0, side="sell", quantity=1, unit_price=10.0)
    assert bad["ok"] is False

    bad_side = fl_svc.add_manual_ledger_entry(type_id=34, side="invalid", quantity=1, unit_price=10.0)
    assert bad_side["ok"] is False
