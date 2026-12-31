# services.storage.inventory_ops

> 源文件 `services/storage/inventory_ops.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

库存跨机库转移与批量导入事务操作。

## 函数

### `_record_ledger`

```python
def _record_ledger(conn: sqlite3.Connection, hangar_id: int, type_id: int, event_type: LedgerEventType, qty_delta: int, unit_cost: float=0.0, *, source: str='inventory_ops', note: str='') -> None
```

在同一事务内追加一条库存账本事件并失效持仓重放缓存。

定义行：`16`

### `_resolve_db`

```python
def _resolve_db(_db: DatabaseManager | None) -> DatabaseManager
```

优先使用注入的 _db，否则从容器获取默认 DatabaseManager。

定义行：`49`

### `add_item`

```python
def add_item(hangar_id: int, type_id: int, quantity: int, cost_price: float=0, *, conn=None, _db: DatabaseManager | None=None) -> int
```

把 quantity 件物品加入机库，按加权平均成本合并。

定义行：`54`

### `set_item_quantity`

```python
def set_item_quantity(hangar_id: int, type_id: int, quantity: int, cost_price: float | None=None, *, conn=None, _db: DatabaseManager | None=None) -> int
```

全量同步：把 (hangar_id, type_id) 的数量设为 quantity；quantity <= 0 时删除该行。

定义行：`98`

### `deduct_item`

```python
def deduct_item(hangar_id: int, type_id: int, quantity: int, *, conn=None, _db: DatabaseManager | None=None) -> int
```

从机库扣减 quantity，返回实际扣减量（不足则扣到 0 并删除该行）。

定义行：`162`

### `move_items`

```python
def move_items(item_ids: list[int], to_hangar_id: int, *, _db: DatabaseManager | None=None)
```

将指定库存行移动到目标机库，并按加权平均成本合并同物品（批量查询 + executemany）。

定义行：`200`

### `_move_item_between_hangars`

```python
def _move_item_between_hangars(src_hangar: int, type_id: int, target_hangar: int, *, conn: sqlite3.Connection | None=None, _db: DatabaseManager | None=None) -> bool
```

把源机库中 type_id 的物品**按数量整体**移到目标机库，返回是否移动。

定义行：`274`

### `_move_item_row`

```python
def _move_item_row(conn: sqlite3.Connection, src_hangar: int, type_id: int, target_hangar: int) -> bool
```

`_move_item_between_hangars` 的实际搬运（在同一连接/事务内，由调用方提交）。

定义行：`292`

### `apply_inventory_import`

```python
def apply_inventory_import(hangar_id: int, data: list[tuple[int, int, float, int | None]], mode: str, targets: dict[int, int] | None=None, clear_missing: dict[int, int] | None=None, *, _db: DatabaseManager | None=None) -> tuple[int, int]
```

按导入数据应用库存变更，返回 (added, moved)。

定义行：`337`
