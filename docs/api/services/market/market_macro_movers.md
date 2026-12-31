# services.market.market_macro_movers

> 源文件 `services/market/market_macro_movers.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场异动筛选与计划成本影响分析模块（由 market_macro_alerts.py 拆分）。

## 函数

### `get_filtered_movers`

```python
def get_filtered_movers(region_id: int=JITA_RID, min_daily_isk: float=500000000.0, sales_tax_pct: float | None=None, broker_fee_pct: float | None=None, limit: int=20, _db=None) -> dict[str, Any]
```

交易机会信号 v2（兼容旧版 `gainers`/`losers`/`spread_expanders` 键并新增 3 类信号）。

定义行：`26`

### `get_plan_cost_impacts`

```python
def get_plan_cost_impacts(region_id: int=JITA_RID, limit: int=20, _db=None) -> list[dict[str, Any]]
```

我的生产计划成本冲击 v2：对比每个活跃计划近 7 日 BOM 成本变动与产物价格变动。

定义行：`255`
