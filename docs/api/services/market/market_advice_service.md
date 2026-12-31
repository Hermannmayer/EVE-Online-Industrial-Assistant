# services.market.market_advice_service

> 源文件 `services/market/market_advice_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

交易建议 —— 单个物品「挂单还是吃单」的只读判定（纯计算 + 只读查询）。

完整说明见 docs/dev/module-notes.md 的 services/market_advice_service.py 一节。

## 函数

### `_price`

```python
def _price(value: float | None) -> float | None
```

价格列取值：NULL 或 ≤ 0 都当「没有这个报价」→ `None`（0 不是可成交的价）。

定义行：`54`

### `_spread_pct`

```python
def _spread_pct(buy: float, sell: float) -> float | None
```

价差 % = (卖价 − 买价) ÷ 卖价 × 100；卖价 ≤ 0 算不出 → `None`（不除零）。

定义行：`62`

### `_round_trip_fee_pct`

```python
def _round_trip_fee_pct(broker_pct: float, sales_tax_pct: float) -> float
```

来回一次挂单的费用率 % = 买侧经纪人费 + 卖侧经纪人费 + 卖出的销售税。

定义行：`69`

### `_turn_days`

```python
def _turn_days(order_volume: float | None, day_volume: float | None) -> float | None
```

卖完当前卖单队列要几天 = 挂单量 ÷ 日均成交量。

定义行：`74`

### `_isk`

```python
def _isk(value: float | None) -> str
```

ISK 金额文案；`None` 如实写「无报价」。

定义行：`84`

### `_pct`

```python
def _pct(value: float | None) -> str
```

百分比文案；`None`（未知）如实写「未知」，不拿 0 冒充。

定义行：`97`

### `_table_exists`

```python
def _table_exists(conn: sqlite3.Connection, name: str) -> bool
```

`market.db` 里有没有这张表（从没「更新价格」过的库缺表，不是错误）。

定义行：`107`

### `_load_quotes`

```python
def _load_quotes(conn: sqlite3.Connection, type_id: int, region_id: int) -> tuple[float | None, float | None]
```

`(最高买价, 最低卖价)`；缺行 / 缺表 / 价格列为 0 → 对应侧给 `None`。

定义行：`117`

### `_latest_history_anchor`

```python
def _latest_history_anchor(conn: sqlite3.Connection, type_id: int, region_id: int) -> date
```

读取该物品（或该区域）最新历史成交日，避免行情滞后时误低估日均量。

定义行：`131`

### `_load_day_volume`

```python
def _load_day_volume(conn: sqlite3.Connection, type_id: int, region_id: int, days: int, anchor: date | None=None) -> float | None
```

近 `days` 个日历天的日均成交量（成交量之和 ÷ days）；窗口内一条记录都没有 → `None`。

定义行：`156`

### `_load_trading_days_30`

```python
def _load_trading_days_30(conn: sqlite3.Connection, type_id: int, region_id: int, anchor: date | None=None) -> int
```

近 30 个日历天有正成交量的天数。

定义行：`178`

### `_load_order_volume`

```python
def _load_order_volume(conn: sqlite3.Connection, type_id: int, region_id: int) -> float | None
```

最新一天的卖单挂单量；没有快照行（或列为 NULL）→ `None`。

定义行：`197`

### `_load_percentile_90d`

```python
def _load_percentile_90d(conn: sqlite3.Connection, type_id: int, region_id: int, reference_price: float | None, anchor: date | None=None) -> float | None
```

计算 `reference_price` 在近 90 天日成交均价里的分位（0~100）；无历史或无参考价 → `None`。

定义行：`211`

### `_resolve_name`

```python
def _resolve_name(conn: sqlite3.Connection, type_id: int) -> str
```

物品名：terminology 覆盖 → `ref.item.zh_name` / `en_name` → type_id 字符串。

定义行：`235`

### `get_trade_advice`

```python
def get_trade_advice(type_id: int, region_id: int=JITA_RID, *, trend_30d: float | None=None, broker_pct: float | None=None, sales_tax_pct: float | None=None, min_daily_volume: float=10.0, _db=None) -> dict
```

单个物品的「挂单还是吃单」建议（只读；字段与口径见模块 docstring）。

定义行：`252`
