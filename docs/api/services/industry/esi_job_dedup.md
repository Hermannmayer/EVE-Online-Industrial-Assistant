# services.industry.esi_job_dedup

> 源文件 `services/industry/esi_job_dedup.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 军团/个人产线归属判定、角色绑定配置与本地计划精确去重统计。

## 函数

### `invalidate_installer_name_cache`

```python
def invalidate_installer_name_cache() -> None
```

清空 ESI installer_id 角色名缓存。

定义行：`23`

### `resolve_installer_names`

```python
def resolve_installer_names(installer_ids: set[int], known_map: dict[int, str] | None=None) -> dict[int, str]
```

解析 `installer_id` 为角色名（优先本地授权表与 1h 缓存，再批量调 ESI `/universe/names/`）。

定义行：`29`

### `_default_config`

```python
def _default_config() -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`77`

### `get_ownership_config`

```python
def get_ownership_config() -> dict[str, Any]
```

从 `kv_settings` 读取军团产线归属配置 `&#123;mode, installer_bindings&#125;`。

定义行：`81`

### `save_ownership_config`

```python
def save_ownership_config(*, mode: str | None=None, installer_bindings: Mapping[str, str] | None=None) -> dict[str, Any]
```

更新并持久化军团产线归属配置到 `kv_settings`。

定义行：`114`

### `load_local_char_names_and_ids`

```python
def load_local_char_names_and_ids() -> tuple[set[str], set[int]]
```

读取已授权 ESI 角色与本地配置角色名称/ID 集合（用于归属判定）。

定义行：`158`

### `resolve_job_ownership`

```python
def resolve_job_ownership(job: Mapping[str, Any], local_char_names: set[str], local_char_ids: set[int], config: Mapping[str, Any] | None=None) -> tuple[bool, str]
```

判定一条 ESI 作业是否归属本人/计入本人总量，返回 ``(is_mine, matched_local_char)``。

定义行：`186`

### `compute_deduped_line_counts`

```python
def compute_deduped_line_counts(local_plans: Sequence[Mapping[str, Any]], esi_jobs: Sequence[Mapping[str, Any]], bindings: Mapping[int, Mapping[str, Any]], ownership_config: Mapping[str, Any] | None=None) -> dict[str, int]
```

计算去重后的在线产线数，返回 ``&#123;local_active, bound_active, unbound_esi_mine, other_corp, merged_active&#125;``。

定义行：`220`

### `esi_activity_to_capacity_line`

```python
def esi_activity_to_capacity_line(activity_id: int) -> str
```

将 ESI 作业 `activity_id` 映射到容量线型（manufacturing / research / reaction）。

定义行：`263`

### `resolve_local_char_for_job`

```python
def resolve_local_char_for_job(job: Mapping[str, Any], ownership_config: Mapping[str, Any] | None=None, chars_data: Mapping[str, Any] | None=None) -> str
```

将 ESI job 按优先级映射到 `char_config.json` 中的本地角色名，未命中返回空串。

定义行：`282`

### `compute_esi_corrected_char_line_usage`

```python
def compute_esi_corrected_char_line_usage(plans: Sequence[Mapping[str, Any]], *, include_pending: bool=False, cached_jobs: Sequence[Mapping[str, Any]] | None=None, bindings: Mapping[int, Mapping[str, Any]] | None=None, ownership_config: Mapping[str, Any] | None=None) -> dict[str, Any]
```

计算按 ESI 实盘角色修正后的三类产线占用与分拆汇总。

定义行：`332`

### `pick_least_loaded_character`

```python
def pick_least_loaded_character(plans: Sequence[Mapping[str, Any]], line_type: str) -> str
```

在已配置角色中选择指定线型空闲槽位最多的角色（无配置角色时返回空串）。

定义行：`444`

### `sync_bound_plan_chars`

```python
def sync_bound_plan_chars(jobs: Sequence[Mapping[str, Any]], local_plans: Sequence[Mapping[str, Any]], bindings: Mapping[int, Mapping[str, Any]], ownership_config: Mapping[str, Any] | None=None) -> int
```

将已绑定本地计划的 `char_name` 修正为对应 ESI 作业映射的真实本地角色，返回更新条数。

定义行：`468`

### `reconcile_dedup_plans`

```python
def reconcile_dedup_plans() -> dict[str, Any]
```

一键去重对齐：绑定待开工/匹配计划、清理被 ESI 覆盖的多余重复本地占位计划并修正角色。

定义行：`509`

### `sync_char_assignments_from_esi`

```python
def sync_char_assignments_from_esi() -> dict[str, Any]
```

一键按 ESI 修正角色分配：先修正已绑定运行中计划，再将超员 pending 均衡分配到空闲角色。

定义行：`614`

### `apply_group_dedup`

```python
def apply_group_dedup(g: dict[str, Any], esi_mine: list[dict[str, Any]]) -> None
```

对同产品组内本人 ESI 实盘与未绑定本地运行/就绪行执行去重防翻倍，并标注 `duplicate_local_count`。

定义行：`671`
