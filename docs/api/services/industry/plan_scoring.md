# services.industry.plan_scoring

> 源文件 `services/industry/plan_scoring.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

生产计划级成本、材料汇总、逐线聚合与单件自制成本计算。

## 函数

### `_hub_to_system_id`

```python
def _hub_to_system_id(hub: str) -> int | None
```

将贸易中心名称映射为太阳系 ID。

定义行：`15`

### `_call_reaction_score`

```python
def _call_reaction_score(svc, *args, **kwargs) -> dict
```

调用评分服务的反应评分，只透传其签名接受的参数。

定义行：`20`

### `_sum_materials`

```python
def _sum_materials(per_line: list[dict], runs: int=1, structure_mat_saving: float=1.0) -> list[dict]
```

将各并行线的单轮材料明细按 type_id 合并并逐线计算整批 total_qty。

定义行：`35`

### `_batch_materials`

```python
def _batch_materials(materials: list[dict], total_runs: int, me_level: int, saving: float) -> list[dict]
```

为材料明细列表附加整批取整后的 total_qty，返回新列表避免污染缓存引用。

定义行：`59`

### `_unit_cost_with_overrides`

```python
def _unit_cost_with_overrides(result: dict, cost_overrides: dict[int, float], base: float) -> float
```

按材料自制单价覆盖重算单件自制成本；output_qty <= 0 时原样返回 base。

定义行：`67`

### `calculate_total_metrics`

```python
def calculate_total_metrics(per_run: dict, runs: int=1, parallels: int=1) -> dict
```

将 per-run 评分结果按 runs/parallels 缩放到计划总数值。

定义行：`84`

### `combine_per_line`

```python
def combine_per_line(per_line: list[dict], runs: int=1) -> tuple[dict, dict]
```

将各并行线单轮结果聚合为计划级 (per_run, total)。

定义行：`153`

### `bound_bpc_costs`

```python
def bound_bpc_costs(db, plan_id: int | None) -> list[float]
```

查询计划绑定蓝图的每流程成本列表（BPO 为 0，无绑定或查询失败返回 []）。

定义行：`207`

### `calculate_plan_metrics`

```python
def calculate_plan_metrics(plan_data: dict, char_config: dict, *, mat_hub: str | None=None, sell_hub: str | None=None, price_type_mat: str | None=None, price_type_prod: str | None=None, system_id: int | None=None, mat_mult: float=1.0, prod_mult: float=1.0) -> dict
```

从一条生产计划数据计算所有派生指标。

定义行：`226`

### `reaction_product_ids`

```python
def reaction_product_ids(db, type_ids: list[int]) -> set[int]
```

查询给定 type_ids 中属于反应产物的集合（分块防超 SQLite 参数上限）。

定义行：`498`

### `best_blueprint_levels`

```python
def best_blueprint_levels(db, type_ids: list[int]) -> dict[int, tuple[int, int]]
```

查询用户库存中各制造产物对应最佳蓝图的 (ME, TE) 等级（分块防超 SQLite 参数上限）。

定义行：`521`

### `manufacturing_unit_costs`

```python
def manufacturing_unit_costs(svc, type_ids: list[int] | set[int], *, mat_hub: str='Jita', price_type_mat: str='sell', mat_mult: float=1.0, char_config: dict | None=None, system_id: int | None=None, facility_tax_pct: float=0.0, hangar_id: int | None=None, cost_overrides: dict[int, float] | None=None) -> dict[int, float]
```

批量计算物品的单件自制成本（覆盖制造与反应），算不出或无配方者不进结果。

定义行：`557`
