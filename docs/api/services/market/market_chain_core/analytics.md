# services.market.market_chain_core.analytics

> 源文件 `services/market/market_chain_core/analytics.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

产业链指标与成分表格：K 线、权重、涨幅、制造毛利与成分行。

## 函数

### `_daily_chg_series`

```python
def _daily_chg_series(product_series: list[float | None]) -> list[float]
```

根据指数序列计算日涨跌幅（%），首日或缺失/零基值为 0.0。

定义行：`18`

### `_build_candles`

```python
def _build_candles(rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]
```

把 `(date, average, highest, lowest, volume, order_count)` 升序行转为股票级 K 线列表。

定义行：`32`

### `_cap_weights`

```python
def _cap_weights(raw_weights: dict[int, float], cap: float=_MEMBER_WEIGHT_CAP) -> dict[int, float]
```

将权重归一化并施加单成分上限（如 25%）。

定义行：`65`

### `_pct_change_from_series`

```python
def _pct_change_from_series(date_price: dict[str, float], anchor: date, window_days: int) -> float | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`93`

### `_batch_manufacturing_margins`

```python
def _batch_manufacturing_margins(conn, product_ids: list[int], region_id: int, sell_prices: dict[int, float | None], *, me_factor: float=0.9, tax_rate: float | None=None) -> dict[int, tuple[float | None, float | None]]
```

批量估算产品制造单件成本（ME 10 = 0.9）与销售毛利率（%）。

定义行：`113`

### `_build_components`

```python
def _build_components(conn, raw_members: list[tuple[int, str, float]], region_id: int, anchor_date: date, *, limit: int=20, conn_mgr=None) -> list[dict[str, Any]]
```

构造股票板块式成分股表格行：`&#123;type_id, name, role, price, chg_1d, chg_7d, chg_30d, daily_isk, vol_ratio, build_cost, margin_pct&#125;`。

定义行：`204`
