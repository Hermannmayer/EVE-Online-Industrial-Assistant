# services.industry.bom_cost_engine

> 源文件 `services/industry/bom_cost_engine.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

共享批量 BOM 预计算引擎（制造 / 反应 / BPC 缺料清单）。

供 `services/market_chain_service.py` 与 `services/importers/getlpstore.py` 复用：
- 批量预加载 `blueprint_products`、`blueprint_materials`、`market_prices` 及可选 `industry_system_indices`
  （表缺失时安全回退 `0.0`）。
- 使用精确 EVE 单轮 ME 公式：`max(1, math.ceil(base_qty * (1.0 - me / 100.0)))`，
  支持多轮次 `runs`、安装费按 `domain.formulas.calc_job_cost_fees` 的加法结构计算，
  EIV 优先取 ESI `adjusted_price`，缺失或非正时回退材料市价 `unit_p`。

## 函数

### `_chunks`

```python
def _chunks(ids: list[int]) -> Iterator[list[int]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`27`

### `_table_exists`

```python
def _table_exists(conn: sqlite3.Connection, table_name: str, schema: str='main') -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`32`

### `_calc_effective_qty`

```python
def _calc_effective_qty(base_qty: float, runs: int=1, me: float=10.0) -> int
```

精确 EVE ME 公式：单轮 `max(1, ceil(base_qty * (1 - me/100)))`，多轮 `max(runs, ceil(base_qty * runs * (1 - me/100)))`.

定义行：`46`

### `_resolve_system_cost_index`

```python
def _resolve_system_cost_index(conn: sqlite3.Connection, solar_system_id: int | None, activity: str='manufacturing', *, schema: str='ref') -> float
```

读取 `industry_system_costs`（兼容旧名 `industry_system_indices`）；缺失时安全返回 0.0。

定义行：`55`

### `batch_load_blueprint_products`

```python
def batch_load_blueprint_products(conn: sqlite3.Connection, product_ids: Iterable[int], activity: str='manufacturing', *, bp_schema: str='bp', ref_schema: str='ref') -> dict[int, tuple[int, int]]
```

批量加载 `product_type_id -> (blueprint_type_id, output_qty)`（优先非测试蓝图、确定性排序）。

定义行：`85`

### `batch_load_blueprint_materials`

```python
def batch_load_blueprint_materials(conn: sqlite3.Connection, blueprint_ids: Iterable[int], activity: str='manufacturing', *, bp_schema: str='bp') -> dict[int, list[tuple[int, float]]]
```

批量加载 `blueprint_type_id -> [(material_type_id, base_qty), ...]`。

定义行：`132`

### `batch_load_product_materials`

```python
def batch_load_product_materials(conn: sqlite3.Connection, product_ids: Iterable[int], *, activities: tuple[str, ...]=('manufacturing', 'reaction'), bp_schema: str='bp', ref_schema: str='ref') -> dict[int, tuple[int, int, str, list[tuple[int, float]]]]
```

按活动优先级批量加载 `product_type_id -> (blueprint_type_id, output_qty, activity, [(mat_id, qty)])`。

定义行：`166`

### `_batch_load_prices`

```python
def _batch_load_prices(conn: sqlite3.Connection, type_ids: Iterable[int], region_id: int, *, mkt_schema: str='mkt') -> dict[int, tuple[float, float]]
```

批量加载 `&#123;type_id: (buy_price, sell_price)&#125;`。

定义行：`201`

### `_batch_load_adjusted_prices`

```python
def _batch_load_adjusted_prices(conn: sqlite3.Connection, type_ids: Iterable[int], *, mkt_schema: str='mkt') -> dict[int, float]
```

批量加载 `&#123;type_id: adjusted_price&#125;`（仅正值）。

定义行：`230`

### `_batch_load_names`

```python
def _batch_load_names(conn: sqlite3.Connection, type_ids: Iterable[int], *, ref_schema: str='ref') -> dict[int, str]
```

批量加载物品名称（中文优先，回退英文，最终回退 str(type_id)）。

定义行：`266`

### `batch_compute_bom_costs`

```python
def batch_compute_bom_costs(type_ids: Iterable[int], region_id: int=JITA_RID, me: float=10, system_cost_index: float=0.0, facility_tax: float=0.01, use_buy_for_materials: bool=False, *, runs: int=1, activity: str='manufacturing', solar_system_id: int | None=None, structure_cost_mult: float=1.0, _db=None) -> dict[int, dict[str, Any]]
```

批量预计算一批产物 `type_ids` 的单件 BOM 成本与安装费。

定义行：`302`

### `get_item_bom_cost`

```python
def get_item_bom_cost(type_id: int, region_id: int=JITA_RID, me: float=10, system_cost_index: float=0.0, *, facility_tax: float=0.01, use_buy_for_materials: bool=False, structure_cost_mult: float=1.0, _db=None) -> dict[str, Any] | None
```

获取单个产物的 BOM 成本明细；不可制造或无配方时返回 `None`。

定义行：`418`

### `get_bpc_material_gaps`

```python
def get_bpc_material_gaps(bpc_type_id: int, hangar_id: int | None=None, region_id: int=JITA_RID, runs: int=1, me: float=0, *, _db=None) -> dict[str, Any]
```

计算指定 BPC（蓝图 `type_id`）的缺料清单与 EVE Multibuy 文本。

定义行：`443`
