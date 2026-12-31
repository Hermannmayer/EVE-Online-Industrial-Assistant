# services.market.scoring_service

> 源文件 `services/market/scoring_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

评分服务 — 门面与向后兼容层：缓存、定价查询、ScoringService 委托。

## 函数

### `_default_db`

```python
def _default_db() -> DatabaseManager
```

惰性获取 DatabaseManager。

定义行：`40`

### `cache_key`

```python
def cache_key(type_id: int, mode: str, hub: str, char_name: str) -> str
```

生成评分缓存键。

定义行：`45`

### `invalidate_cache`

```python
def invalidate_cache()
```

清空模块级研究成本缓存（价格刷新后调用）。

定义行：`50`

### `get_price`

```python
def get_price(type_id: int, price_type: str, hub: str | None=None, _db: DatabaseManager | None=None) -> float | None
```

从 market_prices 获取指定区域的价格。price_type: 'buy' / 'sell'。

定义行：`55`

### `get_volume`

```python
def get_volume(type_id: int, vol_type: str='total', hub: str | None=None, _db: DatabaseManager | None=None) -> int
```

获取指定区域的成交量。vol_type: 'buy' / 'sell' / 'total'。

定义行：`65`

### `get_system_cost_index`

```python
def get_system_cost_index(system_id: int | None, activity: str='manufacturing', _db: DatabaseManager | None=None, hub: str='Jita') -> float
```

星系的制造成本指数。system_id=None 时从 hub 推断。

定义行：`75`

### `get_adjusted_price`

```python
def get_adjusted_price(type_id: int, _db: DatabaseManager | None=None) -> float | None
```

获取 ESI adjusted price（EIV 计算用）。兜底 None。

定义行：`85`

### `_research_cost_cached`

```python
def _research_cost_cached(_db: DatabaseManager, type_id: int, *, solar_system_id: int | None=None) -> float
```

按 type_id + 设施星系计算研究成本（拷贝/发明），带进程内缓存；失败返回 0。

定义行：`97`

### `_clear_research_cost_cache`

```python
def _clear_research_cost_cache() -> None
```

清空研究成本缓存（价格刷新时调用）。

定义行：`121`

## 类

### `class ScoringService`

可注入的评分服务门面。

定义行：`126`

#### 方法

##### `__init__`

```python
def __init__(self, db: DatabaseManager, cache: TtlLRUCache, char_config: dict | None=None)
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`129`
##### `invalidate_cache`

```python
def invalidate_cache(self) -> None
```

清空评分缓存（价格刷新后调用）。

定义行：`134`
##### `_calc_broker_rate`

```python
def _calc_broker_rate(self, skills: dict, market_data: dict) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`140`
##### `_calc_relist_discount`

```python
def _calc_relist_discount(self, skills: dict) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`143`
##### `_calc_sales_tax_rate`

```python
def _calc_sales_tax_rate(self, skills: dict) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`146`
##### `calculate_total_metrics`

```python
def calculate_total_metrics(per_run: dict, runs: int=1, parallels: int=1) -> dict
```

将 per-run 评分结果按 runs/parallels 缩放到计划总数值。

定义行：`150`
##### `combine_per_line`

```python
def combine_per_line(per_line: list[dict], runs: int=1) -> tuple[dict, dict]
```

逐线结果汇总为计划级 (per_run, total)。

定义行：`161`
##### `_bound_bpc_costs`

```python
def _bound_bpc_costs(db, plan_id: int | None) -> list[float]
```

查询计划绑定 BPC 的每流程成本列表。

定义行：`168`
##### `calculate_plan_metrics`

```python
def calculate_plan_metrics(plan_data: dict, char_config: dict, *, mat_hub: str | None=None, sell_hub: str | None=None, price_type_mat: str | None=None, price_type_prod: str | None=None, system_id: int | None=None, mat_mult: float=1.0, prod_mult: float=1.0) -> dict
```

从一条生产计划数据计算所有派生指标。

定义行：`175`
##### `_research_skill_levels`

```python
def _research_skill_levels(conn, blueprint_type_id: int, activity: str, skills: dict) -> tuple[int, int, int, str]
```

从 blueprint_skills 解析活动技能要求并读取角色等级。

定义行：`203`
##### `_calculate_research_metrics`

```python
def _calculate_research_metrics(plan_data: dict, char_config: dict, *, activity: str, mat_hub: str, sell_hub: str, price_type_mat: str, price_type_prod: str, system_id: int | None, effective_system_id: int | None, structure_cost_mult: float, structure_time_mod: float, fac_tax: float, runs: int, parallels: int) -> dict
```

拷贝/发明/研究作业的指标编排。

定义行：`210`
##### `calculate_personal_margin`

```python
def calculate_personal_margin(result: dict, inv_map: dict[int, tuple[int, float]], runs: int=1, parallels: int=1, cost_overrides: dict[int, SubitemCost] | None=None) -> float
```

计算考虑库存成本的个人利润率（%）。实现见 services.industry.plan_metrics。

定义行：`248`
##### `child_manufacturing_cost`

```python
def child_manufacturing_cost(plan: dict, metrics: dict) -> float
```

一条子项产线的总制造价 = 材料成本 + 制造作业费。实现见 services.industry.plan_metrics。

定义行：`261`
##### `adjust_mother_metrics`

```python
def adjust_mother_metrics(metrics: dict, sub_cost_map: dict[int, SubitemCost], total_mult: int) -> tuple[float, float, float, dict[int, SubitemCost]]
```

把拆解母项的自制子项按其制造价计入成本。实现见 services.industry.plan_metrics。

定义行：`268`
##### `calc_manufacturing_score`

```python
def calc_manufacturing_score(self, type_id: int, char_config: dict, mat_source_hub: str='Jita', sell_hub: str='Jita', facility_tax_pct: float=0.0, price_type_mat: str='sell', price_type_prod: str='sell', bp_me: int=0, bp_te: int=0, system_id: int | None=None, structure_bonus: float=0.0, structure_time_mod: float=1.0, structure_mat_saving: float=1.0, is_alpha: bool=False, mat_price_mult: float=1.0, prod_price_mult: float=1.0, research_costs: dict[int, float | None] | None=None) -> dict
```

计算制造评分（委托至 services.market.scoring_calc）。

定义行：`278`
##### `manufacturing_unit_costs`

```python
def manufacturing_unit_costs(self, type_ids: list[int] | set[int], *, mat_hub: str='Jita', price_type_mat: str='sell', mat_mult: float=1.0, char_config: dict | None=None, system_id: int | None=None, facility_tax_pct: float=0.0, hangar_id: int | None=None, cost_overrides: dict[int, float] | None=None) -> dict[int, float]
```

批量计算物品的单件自制成本（覆盖制造与反应）。

定义行：`323`
##### `_reaction_product_ids`

```python
def _reaction_product_ids(self, type_ids: list[int]) -> set[int]
```

查询给定 type_ids 中属于反应产物的集合。

定义行：`352`
##### `_best_blueprint_levels`

```python
def _best_blueprint_levels(self, type_ids: list[int]) -> dict[int, tuple[int, int]]
```

查询用户库存中各制造产物对应最佳蓝图的 (ME, TE) 等级。

定义行：`358`
##### `calc_trade_score`

```python
def calc_trade_score(self, type_id: int, buy_hub: str='Jita', sell_hub: str='Jita', buy_price_type: str='buy', sell_price_type: str='sell', char_config: dict | None=None, quantity: int=1) -> dict
```

计算贸易评分（委托至 services.market.scoring_calc）。

定义行：`364`
##### `calc_reaction_score`

```python
def calc_reaction_score(self, type_id: int, char_config: dict, mat_source_hub: str='Jita', sell_hub: str='Jita', facility_tax_pct: float=0.0, price_type_mat: str='sell', price_type_prod: str='sell', system_id: int | None=None, structure_bonus: float=0.0, structure_cost_mult: float | None=None, structure_mat_saving: float=1.0, structure_time_mod: float=1.0, mat_price_mult: float=1.0) -> dict
```

计算反应利润评分（委托至 services.market.scoring_calc）。

定义行：`389`
