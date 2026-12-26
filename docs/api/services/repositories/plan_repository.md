# services.repositories.plan_repository

> 源文件 `services/repositories/plan_repository.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

生产计划 CRUD 仓库

## 类

### `class PlanRepository`

生产计划表的增删改查

定义行：`11`

#### 方法

##### `__init__`

```python
def __init__(self, db)
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`14`
##### `ensure_table`

```python
def ensure_table(self)
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`126`
##### `get_by_id`

```python
def get_by_id(self, plan_id: int) -> dict | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`133`
##### `get_bp_attempt_short`

```python
def get_bp_attempt_short(self, plan_id: int) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`138`
##### `get_all_sub_plans`

```python
def get_all_sub_plans(self) -> list[dict]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`150`
##### `get_statuses_by_ids`

```python
def get_statuses_by_ids(self, plan_ids: list[int]) -> dict[int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`158`
##### `get_all`

```python
def get_all(self, status: str | None=None) -> list[dict]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`174`
##### `find_by_group_product`

```python
def find_by_group_product(self, group_number: int, product_type_id: int) -> int | None
```

按分组号+产品查找已存在的子计划 id。

定义行：`184`
##### `save`

```python
def save(self, plan: dict) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`193`
##### `_allowed_fields`

```python
def _allowed_fields(fields: dict) -> dict
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`226`
##### `update`

```python
def update(self, plan_id: int, **fields) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`229`
##### `update_many`

```python
def update_many(self, plan_ids: list[int], **fields) -> int
```

批量更新多条计划的同一组字段（列名来自内部，参数化值）。返回受影响行数。

定义行：`239`
##### `update_batch`

```python
def update_batch(self, rows: list[tuple[int, dict]]) -> int
```

批量异构更新：rows = [(plan_id, &#123;field: value&#125;), ...]，单连接单事务。返回更新行数。

定义行：`254`
##### `insert_child_plan`

```python
def insert_child_plan(self, *, product_type_id: int, product_name: str, blueprint_type_id: int, runs: int, parallels: int, me_level: int, te_level: int, group_number: int, sub_level: int, mat_hangar_id: int | None, solar_system_id: int | None, deposit_hangar_id: int | None=None, source_mother_ids: str='', component_parent_type_id: int | None=None, demand: int=0, facility: str='', char_name: str='') -> int
```

插入一条拆解子计划（含分组/层级/机库/引用式需求字段与继承的设施/角色）。

定义行：`270`
##### `insert_split_remainder`

```python
def insert_split_remainder(self, plan_id: int, *, parallels: int, assigned_blueprint_id: int | None=None, conn=None) -> int
```

复制 plan_id 的结构列，生成「部分启动」的未启动余量行（pending），返回新行 id。

定义行：`383`
##### `_snapshot_child_costs_before_delete`

```python
def _snapshot_child_costs_before_delete(self, plan_ids: list[int]) -> None
```

删除前把「子项自制成本」固化到引用它的母项（审计 03-11）。

定义行：`414`
##### `delete_many`

```python
def delete_many(self, plan_ids: list[int]) -> int
```

批量删除计划并同步清理蓝图绑定关联表。返回删除行数。

定义行：`441`
##### `delete`

```python
def delete(self, plan_id: int) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`460`
