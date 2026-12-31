# services.storage.blueprint_inventory_service

> 源文件 `services/storage/blueprint_inventory_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

蓝图库存数据层 — 用户蓝图 CRUD、批量移动/更新、产物/材料批量查询与状态标记。

## 函数

### `_default_db`

```python
def _default_db() -> DatabaseManager
```

惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。

定义行：`22`

### `add_blueprint`

```python
def add_blueprint(hangar_id: int, blueprint_type_id: int, is_bpo: bool=True, me_level: int=0, te_level: int=0, runs: int=1, quantity: int=1, notes: str='', cost_per_run: float=0.0, *, conn=None, _db: DatabaseManager | None=None) -> int
```

新增蓝图。conn 传入时在同一连接执行且不提交（由调用方统一事务）。

定义行：`27`

### `get_blueprints`

```python
def get_blueprints(hangar_id: int | None=None, *, _db: DatabaseManager | None=None) -> list[dict]
```

获取用户蓝图列表，可指定机库或全部。

定义行：`71`

### `update_blueprint`

```python
def update_blueprint(bp_id: int, *, conn=None, _db: DatabaseManager | None=None, **kwargs) -> bool
```

更新蓝图属性，kwargs 可含 is_bpo, me_level, te_level, runs, quantity, notes, hangar_id。

定义行：`112`

### `delete_blueprint`

```python
def delete_blueprint(bp_id: int, *, conn=None, _db: DatabaseManager | None=None) -> bool
```

删除蓝图。conn 传入时在同一连接执行且不提交（由调用方统一事务）。

定义行：`137`

### `delete_blueprints_batch`

```python
def delete_blueprints_batch(ids: list[int], *, _db: DatabaseManager | None=None) -> int
```

批量删除蓝图，返回删除行数。

定义行：`162`

### `move_blueprints_to_hangar`

```python
def move_blueprints_to_hangar(ids: list[int], hangar_id: int, *, _db: DatabaseManager | None=None) -> int
```

批量移动蓝图到目标机库。

定义行：`191`

### `update_blueprints_batch`

```python
def update_blueprints_batch(ids: list[int], *, _db: DatabaseManager | None=None, **kwargs) -> int
```

批量更新蓝图属性（me_level, te_level, runs, cost_per_run）。

定义行：`205`

### `get_blueprint_product_info`

```python
def get_blueprint_product_info(blueprint_type_id: int, *, _db: DatabaseManager | None=None) -> dict | None
```

获取蓝图的产物信息（名称、产量、制造时间）。

定义行：`225`

### `get_blueprint_product_info_batch`

```python
def get_blueprint_product_info_batch(bp_ids: list[int], *, _db: DatabaseManager | None=None) -> dict[int, dict]
```

批量获取蓝图产物信息，返回 &#123;blueprint_type_id: &#123;product_type_id, product_name, product_quantity, base_time&#125;&#125;。

定义行：`255`

### `get_blueprint_materials_batch`

```python
def get_blueprint_materials_batch(bp_ids: list[int], *, _db: DatabaseManager | None=None) -> dict[int, list[tuple[int, int]]]
```

批量获取蓝图材料，返回 &#123;blueprint_type_id: [(material_type_id, quantity), ...]&#125;。

定义行：`290`

### `check_blueprint_exists`

```python
def check_blueprint_exists(blueprint_type_id: int, *, _db: DatabaseManager | None=None) -> bool
```

检查用户蓝图库中是否已存在指定类型的蓝图。

定义行：`314`

### `get_blueprint_tech_levels`

```python
def get_blueprint_tech_levels(*, _db: DatabaseManager | None=None)
```

从 reference.db 获取各蓝图的科技等级。

定义行：`322`

### `get_blueprint_reaction_ids`

```python
def get_blueprint_reaction_ids(*, _db: DatabaseManager | None=None) -> set[int]
```

获取所有反应公式的 blueprint_type_id。

定义行：`361`

### `format_blueprint_status`

```python
def format_blueprint_status(statuses: Iterable[str]) -> str
```

状态集合 → 显示串：按 `BLUEPRINT_STATUSES` 顺序以 ` · ` 连接；全未命中 → `-`。

定义行：`400`

### `_in_batches`

```python
def _in_batches(type_ids: list[int]) -> Iterator[list[int]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`413`

### `_stocked_type_ids`

```python
def _stocked_type_ids(conn: sqlite3.Connection, type_ids: list[int]) -> set[int]
```

库中有成品：`inventory_items.quantity > 0`，**全部机库合计**（不限当前机库）。

定义行：`418`

### `_listed_type_ids`

```python
def _listed_type_ids(conn: sqlite3.Connection, type_ids: list[int]) -> set[int]
```

有挂单：`open_orders.volume_remain > 0`，**买单卖单都算**（没筛 `is_buy`）。

定义行：`433`

### `get_stock_and_order_flags`

```python
def get_stock_and_order_flags(type_ids: Iterable[int], db: DatabaseManager | None=None) -> dict[int, tuple[bool, bool]]
```

批量取 `&#123;type_id: (库中有, 有挂单)&#125;`，只含命中项（未命中视为 `(False, False)`）。

定义行：`448`

### `get_production_state_flags`

```python
def get_production_state_flags(type_ids: Iterable[int], db: DatabaseManager | None=None) -> dict[int, frozenset[str]]
```

批量取「这个产物现在处于什么状态」：`&#123;product_type_id: &#123;标记…&#125;&#125;`。

定义行：`473`

### `get_blueprint_status_map`

```python
def get_blueprint_status_map(rows: Iterable[dict[str, Any]], *, _db: DatabaseManager | None=None) -> dict[int, str]
```

批量取蓝图「状态」列显示串，返回 `&#123;user_blueprints.id: 显示串&#125;`。

定义行：`553`
