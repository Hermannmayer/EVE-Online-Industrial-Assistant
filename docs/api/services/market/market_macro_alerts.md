# services.market.market_macro_alerts

> 源文件 `services/market/market_macro_alerts.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场宏观板块与计划预警模块：板块矩阵、异动筛选、计划影响与 AI 触发器。

由 `services/market_chain_service.py` 拆分而来，依赖 `services.market.market_chain_core` 与 `services.market.market_barometer_service`。

## 函数

### `get_affected_plan_alerts`

```python
def get_affected_plan_alerts(region_id: int=JITA_RID, days: int=7, limit: int=20, _db=None) -> list[dict[str, Any]]
```

交叉检查活跃生产计划材料与机库库存，返回近 `days` 天涨跌 |chg| >= 3% 的影响告警。

定义行：`40`

### `clear_market_chain_caches`

```python
def clear_market_chain_caches() -> None
```

清空市场产业链服务的进程级只读缓存（同步新行情后调用）。

定义行：`254`

### `get_macro_sector_matrix`

```python
def get_macro_sector_matrix(region_id: int=JITA_RID, _db=None) -> dict[str, Any]
```

计算 6 大宏观板块的成交额加权 1d / 7d / 30d / 90d 涨跌矩阵与基准标的（带锚点日期缓存）。

定义行：`260`

### `get_filtered_movers`

```python
def get_filtered_movers(region_id: int=JITA_RID, min_daily_isk: float=500000000.0, sales_tax_pct: float | None=None, broker_fee_pct: float | None=None, limit: int=20, _db=None) -> dict[str, Any]
```

交易机会信号 v2（兼容旧版 `gainers`/`losers`/`spread_expanders` 键并新增 3 类信号）。

定义行：`451`

### `get_plan_cost_impacts`

```python
def get_plan_cost_impacts(region_id: int=JITA_RID, limit: int=20, _db=None) -> list[dict[str, Any]]
```

我的生产计划成本冲击 v2：对比每个活跃计划近 7 日 BOM 成本变动与产物价格变动。

定义行：`680`

### `_should_fire_persistent_trigger`

```python
def _should_fire_persistent_trigger(key: tuple[int, str, int, str], value: float, now_ts: float, *, min_delta: float, cooldown: float=_TRIGGER_COOLDOWN_SECONDS) -> bool
```

持久化告警去抖：30 分钟冷却期内若数值变化未达阈值则抑制重复触发。

定义行：`908`

### `compute_ai_alert_triggers`

```python
def compute_ai_alert_triggers(region_id: int=JITA_RID, hangar_id: int | None=None, *, _db=None) -> dict[str, Any]
```

0-Token 纯本地规则引擎：检测 4 类高价值工业/市场异动触发器。

定义行：`929`
