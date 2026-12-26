# services.storage.asset_snapshot_service

> 源文件 `services/storage/asset_snapshot_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

物品查询页空闲态仪表盘 —— 资产快照采集/查询与钱包余额读写。

完整说明见 docs/dev/module-notes.md 的 services/asset_snapshot_service.py 一节。

## 函数

### `_default_db`

```python
def _default_db() -> DatabaseManager
```

惰性获取 DatabaseManager（经容器）。

定义行：`81`

### `_ensure_schema`

```python
def _ensure_schema(conn) -> None
```

在给定连接上创建基线表（IF NOT EXISTS，幂等）。

定义行：`86`

### `ensure_schema`

```python
def ensure_schema() -> None
```

确保基线表存在（给外部调用方/新库兜底）。

定义行：`94`

### `_inventory_value`

```python
def _inventory_value() -> tuple[float, float]
```

inventory 线：遍历全部机库按卖单价估值求和。

定义行：`100`

### `_orders_value`

```python
def _orders_value() -> float
```

orders 线：逐行 ``price * volume_remain`` 求和（卖单用 sell 语义价、买单同理，直接取自身 price）。

定义行：`117`

### `_sell_prices`

```python
def _sell_prices(type_ids: set[int]) -> dict[int, float]
```

market.db 里这批 type_id 的 Jita 可信卖单价（缺失/<=0/不可信不进结果）。

定义行：`125`

### `_line_value`

```python
def _line_value() -> float
```

line_value 线：**制造中**产线的材料占用 × 卖单价。

定义行：`148`

### `record_snapshot`

```python
def record_snapshot(wallet: float | None=None) -> dict
```

采集当日资产快照并 upsert（同日重复覆盖，不累积）。

定义行：`208`

### `load_series`

```python
def load_series(days: int=90) -> list[dict]
```

按日期升序返回最近 ``days`` 天内的快照序列。

定义行：`248`

### `adjust_wallet_balance`

```python
def adjust_wallet_balance(delta: float) -> float
```

按订单变动增减钱包余额（返回调整后的值）。

定义行：`268`

### `get_wallet_balance`

```python
def get_wallet_balance() -> float
```

wallet 线：读 settings.json 里的钱包余额；缺失/非数值一律 0.0。

定义行：`279`

### `set_wallet_balance`

```python
def set_wallet_balance(value: float) -> None
```

写回钱包余额（read-modify-write，保留 settings.json 其余键）。

定义行：`288`
