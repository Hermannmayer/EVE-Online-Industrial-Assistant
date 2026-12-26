# services.industry.plan_execution.subitems

> 源文件 `services/industry/plan_execution/subitems.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

生产计划子项成本快照固化与已完成子项的清理。

## 函数

### `_no_other_active_mother`

```python
def _no_other_active_mother(conn, plan_id: int, group_number: int) -> bool
```

同组是否已没有别的活跃 level-0 行（本行刚置为 completed，自然不计入）。

定义行：`11`

### `_load_plan_row`

```python
def _load_plan_row(plan_id: int) -> dict | None
```

按 id 读一行计划（dict；不存在 → None）。

定义行：`26`

### `_child_reference_mother_ids`

```python
def _child_reference_mother_ids(conn, child: dict) -> set[int]
```

引用该子项行的所有母项 id：`source_mother_ids` 优先，旧行按同组更低层级兜底。

定义行：`35`

### `_subitem_snapshot_entries`

```python
def _subitem_snapshot_entries(children: list[dict]) -> dict[int, dict]
```

子项行 → 母项 snapshot 条目 ``&#123;product_type_id: &#123;unit_cost, covered_qty&#125;&#125;``。

定义行：`51`

### `snapshot_subitem_costs`

```python
def snapshot_subitem_costs(child_plans: list[dict], *, conn=None) -> int
```

把子项的「单件自制成本 + 覆盖数量」固化到所有引用母项的 `subitem_cost_snapshot`。

定义行：`97`

### `remove_completed_children`

```python
def remove_completed_children(group_number: int, *, conn=None) -> int
```

清理「已无归属」的已完成子项行，返回删除数（母项结束时调用）。

定义行：`148`
