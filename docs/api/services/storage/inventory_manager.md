# services.storage.inventory_manager

> 源文件 `services/storage/inventory_manager.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

库存管理数据层 — 物品入库 / 加权平均成本 / 移动 / 估值 / 计划占用（机库与蓝图委托对应服务）

## 函数

### `_default_db`

```python
def _default_db() -> DatabaseManager
```

惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。

定义行：`45`

### `_db_file_key`

```python
def _db_file_key(conn) -> str
```

Resolve the underlying DB file path for once-only DDL guarding (empty for in-memory).

定义行：`92`

### `init_db`

```python
def init_db(*, force: bool=False)
```

初始化用户库库存相关表结构并填充默认机库（按 DB 路径幂等执行一次）。

定义行：`104`

### `get_hangars`

```python
def get_hangars() -> list[dict]
```

委托 hangar_service.get_hangars。

定义行：`123`

### `create_hangar`

```python
def create_hangar(name: str, solar_system_id: int | None=None) -> int
```

委托 hangar_service.create_hangar。

定义行：`128`

### `rename_hangar`

```python
def rename_hangar(hangar_id: int, name: str) -> bool
```

委托 hangar_service.rename_hangar。

定义行：`133`

### `update_hangar_system`

```python
def update_hangar_system(hangar_id: int, solar_system_id: int | None) -> bool
```

委托 hangar_service.update_hangar_system。

定义行：`138`

### `get_hangar_system_id`

```python
def get_hangar_system_id(hangar_id: int | None, *, _db: DatabaseManager | None=None) -> int | None
```

委托 hangar_service.get_hangar_system_id。

定义行：`143`

### `get_hangar_name`

```python
def get_hangar_name(hangar_id: int | None) -> str
```

委托 hangar_service.get_hangar_name。

定义行：`148`

### `get_default_mat_hangar_and_system`

```python
def get_default_mat_hangar_and_system() -> tuple[int | None, int | None]
```

委托 hangar_service.get_default_mat_hangar_and_system。

定义行：`153`

### `get_default_mat_hangar_system_id`

```python
def get_default_mat_hangar_system_id() -> int | None
```

委托 hangar_service.get_default_mat_hangar_system_id。

定义行：`158`

### `update_hangar_config`

```python
def update_hangar_config(hangar_id: int, facility_type: str | None, facility_tax: float | None, rigs: list[int] | None) -> bool
```

委托 hangar_service.update_hangar_config。

定义行：`163`

### `get_hangar_config`

```python
def get_hangar_config(hangar_id: int | None) -> dict
```

委托 hangar_service.get_hangar_config。

定义行：`173`

### `hangar_references`

```python
def hangar_references(hangar_id: int) -> list[str]
```

委托 hangar_service.hangar_references。

定义行：`178`

### `repoint_hangar_references`

```python
def repoint_hangar_references(old_id: int, new_id: int) -> int
```

委托 hangar_service.repoint_hangar_references。

定义行：`183`

### `delete_hangar`

```python
def delete_hangar(hangar_id: int, *, repoint_to: int | None=None) -> bool
```

委托 hangar_service.delete_hangar。

定义行：`188`

### `get_items`

```python
def get_items(hangar_id: int, *, include_derived: bool=True, need_ids: set[int] | None=None) -> list[dict]
```

机库物品列表。

定义行：`193`

### `get_item_price`

```python
def get_item_price(type_id: int) -> float | None
```

获取 Jita 星域物品最低卖单价，无数据时返回 None。

定义行：`293`

### `get_inventory_cost_map`

```python
def get_inventory_cost_map(_db: DatabaseManager | None=None) -> dict[int, tuple[int, float]]
```

跨机库汇总各物品库存数量与加权平均成本（成本按数量加权）。

定义行：`302`

### `add_item`

```python
def add_item(hangar_id: int, type_id: int, quantity: int, cost_price: float=0, *, conn=None) -> int
```

把 quantity 件物品加入机库，按加权平均成本合并。

定义行：`333`

### `set_item_quantity`

```python
def set_item_quantity(hangar_id: int, type_id: int, quantity: int, cost_price: float | None=None, *, conn=None) -> int
```

全量同步：把 (hangar_id, type_id) 的数量设为 quantity。

定义行：`371`

### `update_cost_price`

```python
def update_cost_price(item_id: int, cost_price: float) -> bool
```

直接覆盖该库存行的单位成本价（参数化 UPDATE，返回是否命中）。

定义行：`436`

### `get_hangar_stock`

```python
def get_hangar_stock(hangar_id: int) -> dict[int, int]
```

单机库库存快照 &#123;type_id: quantity&#125;（quantity > 0 才计入）。

定义行：`444`

### `get_hangar_cost_map`

```python
def get_hangar_cost_map(hangar_id: int) -> dict[int, float]
```

单机库物品成本快照 &#123;type_id: 加权平均成本&#125;。

定义行：`461`

### `deduct_item`

```python
def deduct_item(hangar_id: int, type_id: int, quantity: int, *, conn=None) -> int
```

从机库扣减 quantity，返回实际扣减量。

定义行：`477`

### `remove_item`

```python
def remove_item(item_id: int) -> bool
```

删除指定库存行，返回是否命中删除。

定义行：`513`

### `update_quantity`

```python
def update_quantity(item_id: int, quantity: int) -> bool
```

更新指定库存行数量；quantity == 0 时删除该行，负数返回 False。

定义行：`521`

### `move_items`

```python
def move_items(item_ids: list[int], to_hangar_id: int)
```

将指定库存行移动到目标机库，并按加权平均成本合并同物品（批量查询 + executemany）。

定义行：`534`

### `_move_item_between_hangars`

```python
def _move_item_between_hangars(src_hangar: int, type_id: int, target_hangar: int, *, conn: sqlite3.Connection | None=None) -> bool
```

把源机库中 type_id 的物品**按数量整体**移到目标机库，返回是否移动。

定义行：`606`

### `_move_item_row`

```python
def _move_item_row(conn: sqlite3.Connection, src_hangar: int, type_id: int, target_hangar: int) -> bool
```

`_move_item_between_hangars` 的实际搬运（在同一连接/事务内，由调用方提交）。

定义行：`625`

### `apply_inventory_import`

```python
def apply_inventory_import(hangar_id: int, data: list[tuple[int, int, float, int | None]], mode: str, targets: dict[int, int] | None=None, clear_missing: dict[int, int] | None=None) -> tuple[int, int]
```

按导入数据应用库存变更，返回 (added, moved)。

定义行：`668`

### `get_inventory_rows`

```python
def get_inventory_rows(hangar_id: int, *, region_id: int=10000002) -> list[dict]
```

机库物品明细行 —— 名称 / 分类 / 卖价 / 可信度 / 近 7 日均量 / 卖单量。

定义行：`723`

### `get_total_value`

```python
def get_total_value(hangar_id: int, price_type: str='sell', discount: float=0) -> dict
```

机库估值合计。

定义行：`808`

### `add_blueprint`

```python
def add_blueprint(hangar_id: int, blueprint_type_id: int, is_bpo: bool=True, me_level: int=0, te_level: int=0, runs: int=1, quantity: int=1, notes: str='', cost_per_run: float=0.0, *, conn=None) -> int
```

委托 blueprint_inventory_service.add_blueprint。

定义行：`874`

### `get_blueprints`

```python
def get_blueprints(hangar_id: int | None=None) -> list[dict]
```

委托 blueprint_inventory_service.get_blueprints。

定义行：`903`

### `update_blueprint`

```python
def update_blueprint(bp_id: int, *, conn=None, **kwargs) -> bool
```

委托 blueprint_inventory_service.update_blueprint。

定义行：`908`

### `delete_blueprint`

```python
def delete_blueprint(bp_id: int, *, conn=None) -> bool
```

委托 blueprint_inventory_service.delete_blueprint。

定义行：`913`

### `delete_blueprints_batch`

```python
def delete_blueprints_batch(ids: list[int]) -> int
```

委托 blueprint_inventory_service.delete_blueprints_batch。

定义行：`918`

### `move_blueprints_to_hangar`

```python
def move_blueprints_to_hangar(ids: list[int], hangar_id: int) -> int
```

委托 blueprint_inventory_service.move_blueprints_to_hangar。

定义行：`923`

### `update_blueprints_batch`

```python
def update_blueprints_batch(ids: list[int], **kwargs) -> int
```

委托 blueprint_inventory_service.update_blueprints_batch。

定义行：`928`

### `get_blueprint_product_info`

```python
def get_blueprint_product_info(blueprint_type_id: int) -> dict | None
```

委托 blueprint_inventory_service.get_blueprint_product_info。

定义行：`933`

### `get_blueprint_product_info_batch`

```python
def get_blueprint_product_info_batch(bp_ids: list[int]) -> dict[int, dict]
```

委托 blueprint_inventory_service.get_blueprint_product_info_batch。

定义行：`938`

### `get_blueprint_materials_batch`

```python
def get_blueprint_materials_batch(bp_ids: list[int]) -> dict[int, list[tuple[int, int]]]
```

委托 blueprint_inventory_service.get_blueprint_materials_batch。

定义行：`943`

### `check_blueprint_exists`

```python
def check_blueprint_exists(blueprint_type_id: int) -> bool
```

委托 blueprint_inventory_service.check_blueprint_exists。

定义行：`948`

### `get_blueprint_tech_levels`

```python
def get_blueprint_tech_levels()
```

委托 blueprint_inventory_service.get_blueprint_tech_levels。

定义行：`953`

### `get_blueprint_reaction_ids`

```python
def get_blueprint_reaction_ids() -> set[int]
```

委托 blueprint_inventory_service.get_blueprint_reaction_ids。

定义行：`958`

### `get_stock_and_order_flags`

```python
def get_stock_and_order_flags(type_ids: Iterable[int], db: DatabaseManager | None=None) -> dict[int, tuple[bool, bool]]
```

委托 blueprint_inventory_service.get_stock_and_order_flags。

定义行：`963`

### `get_production_state_flags`

```python
def get_production_state_flags(type_ids: Iterable[int], db: DatabaseManager | None=None) -> dict[int, frozenset[str]]
```

委托 blueprint_inventory_service.get_production_state_flags。

定义行：`970`

### `get_blueprint_status_map`

```python
def get_blueprint_status_map(rows: Iterable[dict[str, Any]]) -> dict[int, str]
```

委托 blueprint_inventory_service.get_blueprint_status_map。

定义行：`975`
