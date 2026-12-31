# services.industry.esi_job_sync_service

> 源文件 `services/industry/esi_job_sync_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 工业产线落库同步、1:N 计划绑定、对账与同类折叠聚合服务。

## 函数

### `_format_remaining`

```python
def _format_remaining(seconds: int) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`53`

### `_resolve_type_names`

```python
def _resolve_type_names(type_ids: set[int]) -> dict[int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`70`

### `bind_job_to_plan`

```python
def bind_job_to_plan(plan_id: int, job_id: int, *, bind_mode: str='manual') -> dict[str, Any]
```

将指定 ESI job 绑定到本地计划（1:N，同一 job 仅归属一个计划）。

定义行：`85`

### `unbind_job`

```python
def unbind_job(job_id: int) -> dict[str, Any]
```

解除指定 ESI job 与本地计划的绑定。

定义行：`100`

### `upsert_jobs_and_mark_delivered`

```python
def upsert_jobs_and_mark_delivered(jobs: list[dict[str, Any]], *, scope: str) -> None
```

持久化本次抓取到的活跃产线，并将此前 active/ready 但未再出现的同范围记录标为 `delivered`。

定义行：`109`

### `auto_bind_matching_jobs`

```python
def auto_bind_matching_jobs(jobs: list[dict[str, Any]], local_plans: list[dict[str, Any]]) -> dict[int, dict[str, Any]]
```

按「角色优先 + `parallels` 配额」自动将属于本人的未绑定 ESI job 关联到运行中/待交付本地计划。

定义行：`138`

### `reconcile_with_local`

```python
def reconcile_with_local(jobs: list[dict[str, Any]], local_plans: list[dict[str, Any]], bindings: dict[int, dict[str, Any]]) -> list[dict[str, Any]]
```

按绑定关系与 `(product_type_id, activity)` 精确对账，包含 `in_progress`/`running`/`ready`。

定义行：`203`

### `build_unified_groups`

```python
def build_unified_groups(jobs: list[dict[str, Any]], local_plans: list[dict[str, Any]], bindings: dict[int, dict[str, Any]]) -> list[dict[str, Any]]
```

按 `(product_type_id || blueprint_type_id, activity_bucket)` 聚合本地规划与 ESI 实盘。

定义行：`273`

### `fetch_sync_and_reconcile`

```python
def fetch_sync_and_reconcile(*, scope: str='all') -> dict[str, Any]
```

拉取个人/军团 ESI 工业产线（军团优先防误吞）、落库、自动关联并输出统一融合视图。

定义行：`446`
