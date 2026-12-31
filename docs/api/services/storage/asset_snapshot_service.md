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

定义行：`83`

### `_conn_cache_key`

```python
def _conn_cache_key(conn) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`93`

### `_ensure_missing_columns`

```python
def _ensure_missing_columns(conn, table: str, cols: list[tuple[str, str]]) -> None
```

幂等补齐表中缺失的列，兼容老库与单测直接建表的场景。

定义行：`104`

### `_ensure_schema`

```python
def _ensure_schema(conn, *, force: bool=False) -> None
```

在给定连接上创建基线表（按 DB 路径缓存，避免每次读写重复执行 DDL）。

定义行：`118`

### `ensure_schema`

```python
def ensure_schema() -> None
```

确保基线表存在（给外部调用方/新库兜底）。

定义行：`150`

### `_include_corp_assets`

```python
def _include_corp_assets() -> bool
```

统一读取 `include_corp_wallet` 设置作为个人/军团总资产开关（默认 True 兼容既有行为）。

定义行：`156`

### `_inventory_value`

```python
def _inventory_value(*, include_corp: bool | None=None) -> tuple[float, float]
```

inventory 线：遍历机库按卖单价估值求和（`include_corp=False` 时跳过军团绑定机库）。

定义行：`168`

### `_orders_value`

```python
def _orders_value(*, include_corp: bool | None=None) -> float
```

orders 线：买单优先取 escrow 冻结额，卖单取 price * volume_remain 求和（跟随 `include_corp` 开关）。

定义行：`196`

### `_sell_prices`

```python
def _sell_prices(type_ids: set[int]) -> dict[int, float]
```

market.db 里这批 type_id 的 Jita 可信卖单价（缺失/<=0/不可信不进结果）。

定义行：`213`

### `_load_esi_job_state`

```python
def _load_esi_job_state(include_corp: bool) -> tuple[dict[int, list[str]], list[dict]]
```

读取 `esi_industry_jobs` 与 `plan_esi_job_bindings` 用于归属过滤与精确去重防双计。

定义行：`236`

### `_line_value`

```python
def _line_value(*, include_corp: bool | None=None) -> float
```

line_value 线：防双计计算制造/反应在制产线占用价值（按在跑比例折算 + 未绑定同品不叠加）。

定义行：`291`

### `record_snapshot`

```python
def record_snapshot(wallet: float | None=None) -> dict
```

采集当日资产快照并 upsert（同日重复覆盖，不累积）。

定义行：`396`

### `load_series`

```python
def load_series(days: int=90) -> list[dict]
```

按日期升序返回最近 ``days`` 天内的快照序列。

定义行：`436`

### `adjust_wallet_balance`

```python
def adjust_wallet_balance(delta: float) -> float
```

按订单变动增减钱包余额（加锁防并发丢更新，返回调整后的值）。

定义行：`456`

### `get_wallet_balance`

```python
def get_wallet_balance() -> float
```

wallet 线：读 settings.json 里的钱包余额；缺失/非数值/非有限值一律 0.0。

定义行：`471`

### `set_wallet_balance`

```python
def set_wallet_balance(value: float) -> None
```

写回钱包余额（加锁 read-modify-write，保留 settings.json 其余键）。

定义行：`483`
