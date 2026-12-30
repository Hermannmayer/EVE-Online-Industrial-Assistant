"""F14 回归：合同估值只算买方到手项，BPC 不按 BPO 市价，缺价利润不混入市值。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from domain import contract_analysis as ca

pytestmark = pytest.mark.fast

_NOW = datetime(2026, 9, 20, 12, 0, 0, tzinfo=UTC)
_BP = 1000
_PRODUCT = 2000
_MAT = 34
#: 1 份产物 1000，材料 100 × 1.0 → 单次作业制造利润 900
_RECIPE = {"product_type_id": _PRODUCT, "output_qty": 1, "materials": [(_MAT, 100)]}
_PRICES = {_BP: 20_000.0, _PRODUCT: 1_000.0, _MAT: 1.0}


def _item(type_id: int, qty: int = 1, **extra) -> dict:
    return {"type_id": type_id, "quantity": qty, **extra}


def _contract(**extra) -> dict:
    base = {"price": 0.0, "buyout": 0.0, "volume": 0.0, "date_expired": "2026-09-21T12:00:00Z"}
    base.update(extra)
    return base


class TestExcludedItems:
    def test_market_value_skips_buyer_delivery_items(self):
        items = [_item(_MAT, 2), _item(35, 5, is_included=0)]
        assert ca.market_value(items, {_MAT: 100.0, 35: 100.0}) == (200.0, 1, 0)

    def test_excluded_unpriced_item_not_counted_missing(self):
        items = [_item(_MAT, 2), _item(35, 5, is_included=0)]
        assert ca.market_value(items, {_MAT: 100.0}) == (200.0, 1, 0)

    def test_missing_or_none_is_included_defaults_to_included(self):
        assert ca.market_value([_item(_MAT, 2)], {_MAT: 100.0}) == (200.0, 1, 0)
        assert ca.market_value([_item(_MAT, 2, is_included=None)], {_MAT: 100.0}) == (200.0, 1, 0)

    def test_exchange_metrics_value_excludes_delivery_items(self):
        items = [_item(_MAT, 2), _item(35, 5, is_included=0)]
        out = ca.exchange_metrics(_contract(price=150.0), items, {_MAT: 100.0, 35: 100.0}, _NOW)
        assert out["market_value"] == 200.0
        assert out["status"] == ca.STATUS_OK
        assert out["price_diff"] == 50.0

    def test_blueprint_metrics_skip_excluded_items(self):
        items = [
            _item(_BP, 1, is_blueprint_copy=True, runs=2, material_efficiency=0),
            _item(35, 10, is_included=0),
        ]
        out = ca.blueprint_exchange_metrics(_contract(), items, _PRICES, {_BP: _RECIPE}, {_BP}, now=_NOW)
        assert out["other_value"] == 0.0
        assert out["market_value"] == 1_800.0


class TestBpcValuation:
    def test_bpc_is_not_valued_at_bpo_market_price(self):
        items = [_item(_BP, 1, is_blueprint_copy=True, runs=2, material_efficiency=0)]
        out = ca.blueprint_exchange_metrics(_contract(price=1_000.0), items, _PRICES, {_BP: _RECIPE}, {_BP}, now=_NOW)
        assert out["blueprint_value"] == 0.0
        assert out["manufacturing_profit"] == 1_800.0
        assert out["market_value"] == 1_800.0
        assert out["price_diff"] == 800.0

    def test_bpc_without_recipe_is_not_valued_at_bpo_price(self):
        items = [_item(_BP, 1, is_blueprint_copy=True, runs=5, material_efficiency=0)]
        out = ca.blueprint_exchange_metrics(_contract(price=1_000.0), items, {_BP: 20_000.0}, {}, {_BP}, now=_NOW)
        assert out["blueprint_value"] == 0.0
        assert out["market_value"] == 0.0
        assert out["status"] == ca.STATUS_NO_PRICE
        assert out["price_diff"] is None

    def test_bpo_still_valued_at_market_price(self):
        items = [_item(_BP, 1, is_blueprint_copy=False, runs=1, material_efficiency=0)]
        out = ca.blueprint_exchange_metrics(_contract(price=1_000.0), items, _PRICES, {_BP: _RECIPE}, {_BP}, now=_NOW)
        assert out["blueprint_value"] == 20_000.0
        assert out["manufacturing_profit"] == 900.0
        assert out["market_value"] == 20_900.0

    def test_market_value_does_not_price_bpc_at_bpo_price(self):
        items = [_item(_MAT, 1), _item(_BP, 1, is_blueprint_copy=True, runs=2)]
        assert ca.market_value(items, {_MAT: 5.0, _BP: 20_000.0}) == (5.0, 1, 1)
        out = ca.exchange_metrics(_contract(), items, {_MAT: 5.0, _BP: 20_000.0}, _NOW)
        assert out["status"] == ca.STATUS_PARTIAL_PRICE
        assert out["price_diff"] is None


class TestUnpricedBlueprintProfit:
    def test_bpc_without_own_price_is_valued_by_recipe(self):
        """BPC 有配方即按制造利润估值，不需要 price_map 里有该蓝图 type_id。"""
        prices = {_PRODUCT: 1_000.0, _MAT: 1.0}
        items = [_item(_BP, 1, is_blueprint_copy=True, runs=2, material_efficiency=0)]
        out = ca.blueprint_exchange_metrics(_contract(price=500.0), items, prices, {_BP: _RECIPE}, {_BP}, now=_NOW)
        assert out["blueprint_value"] == 0.0
        assert out["manufacturing_profit"] == 1_800.0
        assert out["market_value"] == 1_800.0
        assert out["unpriced_items"] == 0
        assert out["status"] == ca.STATUS_OK
        assert out["price_diff"] == 1_300.0

    def test_unpriced_bpo_profit_not_in_market_value(self):
        prices = {_PRODUCT: 1_000.0, _MAT: 1.0}
        items = [_item(_BP, 1, is_blueprint_copy=False, runs=1, material_efficiency=0)]
        out = ca.blueprint_exchange_metrics(_contract(price=500.0), items, prices, {_BP: _RECIPE}, {_BP}, now=_NOW)
        assert out["blueprint_value"] == 0.0
        assert out["market_value"] == 0.0
        assert out["manufacturing_profit"] == 900.0
        assert out["price_diff"] is None

    def test_unpriced_profit_does_not_leak_into_value_with_priced_items(self):
        """BPO 缺自身市价时，制造利润只单列，不混入 market_value。"""
        prices = {_PRODUCT: 1_000.0, _MAT: 1.0}
        items = [
            _item(_MAT, 10),
            _item(_BP, 1, is_blueprint_copy=False, runs=1, material_efficiency=0),
        ]
        out = ca.blueprint_exchange_metrics(_contract(price=500.0), items, prices, {_BP: _RECIPE}, {_BP}, now=_NOW)
        assert out["market_value"] == 10.0
        assert out["manufacturing_profit"] == 900.0
        assert out["status"] == ca.STATUS_PARTIAL_PRICE
        assert out["price_diff"] is None


class TestContractItemsRoute:
    def test_items_route_does_not_price_bpc_or_excluded_items(self, monkeypatch):
        from api.routes.contract_trade import contracts as route
        from services.market import contract_service

        contract_row = {
            "contract_id": 7,
            "type": "item_exchange",
            "price": 500.0,
            "volume": 1.0,
            "date_expired": "2099-01-01T00:00:00Z",
            "title": "t",
        }
        rows = [
            {
                "record_id": 1,
                "type_id": _BP,
                "quantity": 1,
                "is_blueprint_copy": 1,
                "is_included": 1,
                "runs": 2,
                "material_efficiency": 0,
                "zh_name": "蓝图",
                "en_name": "Blueprint",
            },
            {
                "record_id": 2,
                "type_id": _MAT,
                "quantity": 5,
                "is_blueprint_copy": 0,
                "is_included": 0,
                "runs": 1,
                "material_efficiency": 0,
                "zh_name": "三钛合金",
                "en_name": "Tritanium",
            },
        ]

        class _Db:
            def query_one(self, *_args):
                return contract_row

            def query_by_ids(self, *_args):
                return []

        import api.routes.contract_trade.contract_queries as cq
        import api.routes.contract_trade.schemas as schemas
        import services.infra.database_manager as db_mgr

        monkeypatch.setattr(schemas, "_table_exists", lambda *_a: True)
        monkeypatch.setattr(db_mgr, "get_db", lambda: _Db())
        monkeypatch.setattr(contract_service, "load_contract_items", lambda _cid: rows)
        monkeypatch.setattr(cq, "_blueprint_type_ids", lambda _ids: {_BP})
        monkeypatch.setattr(cq, "_recipes_for", lambda _ids: {_BP: _RECIPE})
        monkeypatch.setattr(contract_service, "price_map_for", lambda *_a, **_k: dict(_PRICES))
        monkeypatch.setattr(route.name_resolver, "current_item_language", lambda: "zh-CN")

        out = route.get_contract_items(7, region_id=10000002, price_type="sell")

        summary = out["contract"]
        assert summary["blueprint_value"] == 0.0
        assert summary["manufacturing_profit"] == pytest.approx(1_590.0)
        assert summary["market_value"] == pytest.approx(1_590.0)

        by_record = {r["record_id"]: r for r in out["items"]}
        bpc = by_record[1]
        assert (bpc["is_blueprint_copy"], bpc["is_included"], bpc["runs"]) == (1, 1, 2)
        assert bpc["unit_price"] is None
        assert bpc["subtotal"] is None and bpc["total_value"] is None

        excluded = by_record[2]
        assert excluded["is_included"] == 0
        assert excluded["unit_price"] == 1.0
        assert excluded["subtotal"] is None and excluded["total_value"] is None


class TestBpcWithoutOwnMarketPrice:
    """P1-2 回归：T2/势力 BPC 通常没有同 type_id 的 BPO 报价，仍必须按配方估值。"""

    def test_t2_bpc_with_recipe_is_valued_without_blueprint_market_price(self):
        t2_bp = 12_015
        recipe = {"product_type_id": _PRODUCT, "output_qty": 1, "materials": [(_MAT, 100)]}
        prices = {_PRODUCT: 1_000.0, _MAT: 1.0}
        assert t2_bp not in prices
        items = [_item(t2_bp, 1, is_blueprint_copy=1, runs=2, material_efficiency=0)]
        out = ca.blueprint_exchange_metrics(_contract(price=500.0), items, prices, {t2_bp: recipe}, {t2_bp}, now=_NOW)

        assert out["status"] == "ok"
        assert out["blueprint_value"] == 0.0
        assert out["manufacturing_profit"] == 1_800.0
        assert out["market_value"] == out["manufacturing_profit"] > 0
        assert out["unpriced_items"] == 0
