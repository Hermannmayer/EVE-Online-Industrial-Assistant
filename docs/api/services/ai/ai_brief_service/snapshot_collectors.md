# services.ai.ai_brief_service.snapshot_collectors

> 源文件 `services/ai/ai_brief_service/snapshot_collectors.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 简报市场快照各板块只读采集器（宏观产业链、晴雨表、LP、关注列表、机库与候选标的）。

## 函数

### `_collect_chains`

```python
def _collect_chains(region_id: int) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`13`

### `_collect_barometer`

```python
def _collect_barometer(region_id: int) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`47`

### `_lp_liq_score`

```python
def _lp_liq_score(row: dict[str, Any]) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`89`

### `collect_market_section`

```python
def collect_market_section(region_id: int) -> dict[str, Any]
```

收集宏观市场板块（产业链、晴雨表、LP 兑换榜）。

定义行：`105`

### `_calc_threshold_dist`

```python
def _calc_threshold_dist(price: Any, threshold: Any) -> float | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`142`

### `collect_watchlist_section`

```python
def collect_watchlist_section() -> list[dict[str, Any]]
```

收集用户关注列表与阈值距离快照（最多 20 条）。

定义行：`151`

### `collect_inventory_section`

```python
def collect_inventory_section(region_id: int) -> dict[str, Any]
```

收集机库持仓 Top15、蓝图摘要与活跃制造计划成本变动。

定义行：`187`

### `collect_alerts_section`

```python
def collect_alerts_section(region_id: int) -> list[dict[str, Any]]
```

收集受影响制造计划预警列表（最多 8 条）。

定义行：`268`

### `_register_candidate`

```python
def _register_candidate(candidates_map: dict[int, dict[str, Any]], tid: int, name: str, *, sell_price: float | None=None, buy_price: float | None=None, chg_7d: float | None=None, daily_isk_30d: float | None=None, margin_pct: float | None=None, buy_threshold: float | None=None, sell_threshold: float | None=None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`292`

### `build_candidates_pool`

```python
def build_candidates_pool(snap: dict[str, Any], region_id: int) -> list[dict[str, Any]]
```

从快照各板块构建确定性候选标的池（最多 18 个）并补齐报价与蓝图标志。

定义行：`340`
