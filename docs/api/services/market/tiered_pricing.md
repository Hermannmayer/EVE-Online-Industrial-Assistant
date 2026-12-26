# services.market.tiered_pricing

> 源文件 `services/market/tiered_pricing.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

分级买/卖单采购定价、历史卖单主导校正与物品层级分类服务（零 Qt 依赖）。

## 函数

### `classify_default_order_type`

```python
def classify_default_order_type(category_id: int | None, group_id: int | None) -> tuple[str, str]
```

根据 EVE 物品分类判断默认采购方向。

定义行：`18`

### `evaluate_sell_dominant`

```python
def evaluate_sell_dominant(buy_price: float, sell_price: float, *, avg_price: float | None, sell_dominance: float | None) -> tuple[bool, str]
```

判断看似适合挂买单的大宗材料是否实际上由卖单主导成交。

定义行：`34`

### `_load_market_liquidity`

```python
def _load_market_liquidity(db: Any, type_ids: list[int], region_id: int) -> dict[int, dict[str, Any]]
```

批量读取当前盘口量与近 10 日成交均价/卖单主导度（兼容精简测试库）。

定义行：`66`

### `load_item_tiers`

```python
def load_item_tiers(db: Any, type_ids: Iterable[int]) -> dict[int, dict[str, Any]]
```

批量读取物品名称、分类、体积及默认分级采购方向。

定义行：`115`

### `resolve_order_type`

```python
def resolve_order_type(type_id: int, default_order_type: str, overrides: Mapping[int, str] | None, global_mode: str='tiered') -> tuple[str, bool]
```

按「单品覆写 > 全局强制方向 > 分级默认」解析实际采购方向。

定义行：`172`

### `get_tiered_prices`

```python
def get_tiered_prices(db: Any, pricing_svc: Any, type_ids: Iterable[int], *, hub: str='Jita', global_mode: str='tiered', overrides: Mapping[int, str] | None=None, mat_mult: float=1.0) -> dict[int, dict[str, Any]]
```

批量计算物品的分级买/卖单价格明细、历史卖单主导校正与盘口量元数据。

定义行：`195`
