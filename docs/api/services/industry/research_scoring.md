# services.industry.research_scoring

> 源文件 `services/industry/research_scoring.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

科研作业（拷贝、发明、ME/TE 研究）评分指标编排与辅助查询。

## 函数

### `_empty_plan_metrics`

```python
def _empty_plan_metrics() -> dict
```

计划指标的零值骨架（键与制造路径一致，供失败分支直接返回）。

定义行：`38`

### `_resolve_blueprint_for_product`

```python
def _resolve_blueprint_for_product(db, product_type_id) -> int
```

按产物 type_id 反查制造蓝图；缺失或异常时返回 0。

定义行：`56`

### `materials_with_names`

```python
def materials_with_names(db, mats: list[tuple[int, int]], prices: dict[int, float]) -> list[dict]
```

将 [(type_id, qty)] 与单价映射组装为含名称的材料明细列表。

定义行：`69`

### `research_skill_levels`

```python
def research_skill_levels(conn, blueprint_type_id: int, activity: str, skills: dict) -> tuple[int, int, int, str]
```

从 blueprint_skills 解析活动技能要求并读取角色等级。

定义行：`91`

### `_estimate_downstream_t2_metrics`

```python
def _estimate_downstream_t2_metrics(db, t2_blueprint_type_id: int, *, output_me: int, output_te: int, mat_hub: str, sell_hub: str, price_type_mat: str, price_type_prod: str, system_id: int | None, char_config: dict, bpc_unit_cost: float, expected_runs: float, fac_tax: float, mfg_calc_fn: Any=None) -> dict
```

估算发明产出 T2 蓝图对应的下游单流程制造收益（已扣减本次发明分摊费）。

定义行：`129`

### `calculate_research_metrics`

```python
def calculate_research_metrics(plan_data: dict, char_config: dict, *, activity: str, mat_hub: str, sell_hub: str, price_type_mat: str, price_type_prod: str, system_id: int | None, effective_system_id: int | None, structure_cost_mult: float, structure_time_mod: float, fac_tax: float, runs: int, parallels: int, mfg_calc_fn: Any=None) -> dict
```

计算拷贝/发明/研究作业的计划指标（查蓝图/SDE 后调用 services.industry.plan_metrics 纯函数）。

定义行：`236`
