# services.industry.plan_execution.research_output

> 源文件 `services/industry/plan_execution/research_output.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

科研产出处理：BPC 入库与期望成本、蓝图原本等级提升、单流程产出量。

## 函数

### `_expected_bpc_cost_per_run`

```python
def _expected_bpc_cost_per_run(product_type_id: int) -> float
```

T2 发明产出的**期望单流程成本**（ISK/流程）；算不出 → 0（不写库）。

定义行：`11`

### `_deposit_research_output`

```python
def _deposit_research_output(conn, *, plan_id: int, activity: str, product_type_id: int | None, deposit_hangar_id: int | None, runs: int, parallels: int, actual_output_runs: int | None, actual_bpc_count: int | None=None, decryptor_type_id: int | None, messages: list[str]) -> int
```

把科研作业的产出（BPC）写入 user_blueprints。返回 1=有入库，0=跳过。

定义行：`34`

### `_improve_bound_bpo_level`

```python
def _improve_bound_bpo_level(conn, *, plan_id: int, activity: str, target_level: int, messages: list[str]) -> int
```

ME/TE 研究完成：把绑定**蓝图原本**的等级提到目标等级（只升不降）。返回 1=改了。

定义行：`140`

### `_input_blueprint_me_te`

```python
def _input_blueprint_me_te(conn, plan_id: int) -> tuple[int, int]
```

取计划绑定输入蓝图的 ME/TE（拷贝产出的 BPC 继承原图等级）。缺失 → (0, 0)。

定义行：`232`

### `output_per_run`

```python
def output_per_run(product_type_id: int, activity: str='manufacturing') -> int
```

蓝图单流程产出量（按产物与活动取配方，缺省 1）。

定义行：`245`
