# services.industry.esi_job_queries

> 源文件 `services/industry/esi_job_queries.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 工业产线与本地计划绑定只读查询及表保障叶模块（零循环依赖）。

## 函数

### `ensure_tables`

```python
def ensure_tables(conn: Any=None) -> None
```

幂等确保 `esi_industry_jobs` 与 `plan_esi_job_bindings` 表存在。

定义行：`24`

### `_plan_activity_id`

```python
def _plan_activity_id(plan: dict[str, Any]) -> int
```

将本地计划 activity/category 映射为 ESI activity_id。

定义行：`36`

### `_norm_activity_bucket`

```python
def _norm_activity_bucket(activity_id: int) -> int
```

将反应类 activity_id (9/11) 统一归并到 9。

定义行：`47`

### `load_local_plans_for_reconcile`

```python
def load_local_plans_for_reconcile(*, include_pending: bool=True) -> list[dict[str, Any]]
```

读取本地 `production_plans`（含 `in_progress`/`running`/`ready` 及可选 `pending`）。

定义行：`52`

### `load_bindings_map`

```python
def load_bindings_map(*, active_only: bool=True) -> dict[int, dict[str, Any]]
```

返回 `&#123;job_id: &#123;plan_id, bind_mode&#125;&#125;`；`active_only=True` 时过滤已 `delivered` 的历史绑定。

定义行：`69`

### `load_cached_esi_jobs_for_occupancy`

```python
def load_cached_esi_jobs_for_occupancy(*, include_corp: bool=True) -> list[dict[str, Any]]
```

只读读取本地 `esi_industry_jobs` 快照中的 active/ready 记录。

定义行：`91`
