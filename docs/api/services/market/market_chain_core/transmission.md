# services.market.market_chain_core.transmission

> 源文件 `services/market/market_chain_core/transmission.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

BOM 传导链计算：展开、取价、窗口涨幅与成本占比。

## 函数

### `_fetch_series`

```python
def _fetch_series(conn, ids: list[int], region_id: int, lookback_start: str, schema: str='main') -> dict[int, tuple[str, list[_Point]]]
```

`&#123;type_id: (source, [(date, price, weight)])&#125;` —— 成交均价优先，挂单价兜底。

定义行：`14`

### `_window_price`

```python
def _window_price(points: list[_Point], start: str, end: str) -> float | None
```

窗口均价：有权重就加权，权重全 0（挂单价）就算术平均，窗口内无记录给 None。

定义行：`55`

### `_change_pct`

```python
def _change_pct(points: list[_Point], window: int, today: date) -> float | None
```

近 `window` 天均价 vs 前一个等长窗口均价的涨幅（%）；缺任一窗口给 None。

定义行：`66`

### `get_transmission_chain`

```python
def get_transmission_chain(type_id: int, depth: int=2, region_id: int=JITA_RID, _db=None) -> list[dict]
```

把 `type_id` 的 BOM 逐级展开成传导链。

定义行：`79`
