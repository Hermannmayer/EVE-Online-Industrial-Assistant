# services.ai.ai_market

> 源文件 `services/ai/ai_market.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场分析：把逐日行情压成「趋势 / 波动 / 流动性 / 竞争度」四组结论（纯函数）。

数据只有 `market.db.price_history`（官方逐日 average/volume/order_count）与
`market_prices`（当前最优买卖价与挂单量）。这里**只做算术**，不查库、不碰 Qt，
便于单测；取值与分档都由调用方传进来。

为什么单独成模块：这些口径（斜率用最小二乘、波动率用日收益标准差、流动性分档）
后面会被对话、面板、异动榜多处复用，散在 SQL 里迟早分叉。

## 函数

### `trend_label`

```python
def trend_label(slope_pct_per_day: float) -> str
```

按每天涨跌幅给趋势定档（±0.3%/天 以内算横盘）。

定义行：`40`

### `liquidity_label`

```python
def liquidity_label(avg_volume: float, *, avg_daily_isk: float | None=None) -> str
```

按日均成交额（优先，传入时）或日均成交量给流动性定档。

定义行：`49`

### `_slope`

```python
def _slope(points: list[float]) -> float
```

最小二乘斜率（每日价格变化量）；点数不足 2 返回 0。

定义行：`64`

### `analyze`

```python
def analyze(rows: list[dict[str, Any]], *, order_volume: float | None=None, days: int=30) -> dict[str, Any]
```

`rows` 为按日期升序的历史行（`date/average/volume/order_count`）。

定义行：`78`

### `estimate_freight_cost`

```python
def estimate_freight_cost(volume: float, buy_price: float) -> float
```

估算跨星域物流运费：体积 × 1000 ISK/m³ + 货值 × 1% 押金/保险费。

定义行：`154`

### `_parse_iso_utc`

```python
def _parse_iso_utc(raw: str | None) -> datetime | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`161`

### `check_arbitrage_staleness`

```python
def check_arbitrage_staleness(timestamps: list[str | None], *, now: datetime | None=None, max_gap_hours: float=2.0, max_age_hours: float=24.0) -> dict[str, Any]
```

检查跨枢纽快照时间一致性与新鲜度。

定义行：`178`

### `evaluate_cross_hub_arbitrage`

```python
def evaluate_cross_hub_arbitrage(hubs: list[dict[str, Any]], *, volume: float=0.0, now: datetime | None=None) -> dict[str, Any]
```

评估跨商贸枢纽套利机会，含快照时效校验与估算运费。

定义行：`227`
