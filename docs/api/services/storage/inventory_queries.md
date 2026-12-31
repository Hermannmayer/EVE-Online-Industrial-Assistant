# services.storage.inventory_queries

> 源文件 `services/storage/inventory_queries.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

库存只读查询、成本快照汇总与机库估值计算。

## 函数

### `_sell_price_reliable`

```python
def _sell_price_reliable(row: dict) -> bool | None
```

直接调用 domain.market_depth.sell_price_reliable。

定义行：`16`

### `_resolve_db`

```python
def _resolve_db(_db: DatabaseManager | None) -> DatabaseManager
```

优先使用注入的 _db，否则从容器获取默认 DatabaseManager。

定义行：`21`

### `get_items`

```python
def get_items(hangar_id: int, *, include_derived: bool=True, need_ids: set[int] | None=None, _db: DatabaseManager | None=None) -> list[dict]
```

机库物品列表。

定义行：`26`

### `get_item_price`

```python
def get_item_price(type_id: int, *, _db: DatabaseManager | None=None) -> float | None
```

获取 Jita 星域物品最低卖单价，无数据时返回 None。

定义行：`158`

### `_ledger_positions_if_populated`

```python
def _ledger_positions_if_populated(conn, hangar_id: int | None=None)
```

若 ``inventory_ledger`` 表存在且包含记录，则重放账本作为单一真相源；否则返回 None 以兼容裸插夹具。

定义行：`167`

### `get_inventory_cost_map`

```python
def get_inventory_cost_map(_db: DatabaseManager | None=None) -> dict[int, tuple[int, float]]
```

跨机库汇总各物品库存数量与加权平均成本（优先重放 inventory_ledger 单一真相源）。

定义行：`190`

### `get_hangar_stock`

```python
def get_hangar_stock(hangar_id: int, *, _db: DatabaseManager | None=None) -> dict[int, int]
```

单机库库存快照 &#123;type_id: quantity&#125;（优先重放 inventory_ledger；quantity > 0 才计入）。

定义行：`229`

### `get_hangar_cost_map`

```python
def get_hangar_cost_map(hangar_id: int, *, _db: DatabaseManager | None=None) -> dict[int, float]
```

单机库物品成本快照 &#123;type_id: 加权平均成本&#125;（优先重放 inventory_ledger）。

定义行：`249`

### `get_inventory_rows`

```python
def get_inventory_rows(hangar_id: int, *, region_id: int=10000002, _db: DatabaseManager | None=None) -> list[dict]
```

机库物品明细行 —— 名称 / 分类 / 卖价 / 可信度 / 近 7 日均量 / 卖单量。

定义行：`268`

### `get_total_value`

```python
def get_total_value(hangar_id: int, price_type: str='sell', discount: float=0, *, _db: DatabaseManager | None=None) -> dict
```

机库估值合计。

定义行：`353`
