# services.infra.query_dashboard_service

> 源文件 `services/infra/query_dashboard_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

物品查询页空闲态仪表盘的数据库读写服务（挂单、快照指纹、名称与行情查询）。

## 函数

### `user_conn`

```python
def user_conn() -> Any
```

返回 ``user.db`` 连接上下文。

定义行：`34`

### `as_float`

```python
def as_float(value: Any) -> float
```

将输入尽力转换为 float，无法解析时返回 0.0。

定义行：`39`

### `_as_int`

```python
def _as_int(value: Any) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`56`

### `_as_buy`

```python
def _as_buy(value: Any) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`60`

### `normalize_order`

```python
def normalize_order(row: Mapping[str, Any]) -> dict[str, Any]
```

将任意来源的挂单记录归一化为包含全部 ``ORDER_DB_COLUMNS`` 字段的字典。

定义行：`69`

### `_row_to_dict`

```python
def _row_to_dict(row: Any) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`91`

### `_table_exists`

```python
def _table_exists(conn: Any, name: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`100`

### `_existing_order_columns`

```python
def _existing_order_columns(conn: Any) -> tuple[str, ...]
```

返回 ``open_orders`` 中实际存在的 ``ORDER_DB_COLUMNS`` 子集，兼容尚未迁移到 v29 的旧表。

定义行：`105`

### `snapshot_orders`

```python
def snapshot_orders(*, conn_factory: Callable[[], Any] | None=None) -> list[dict[str, Any]]
```

读取 ``open_orders`` 全量行并归一化；表缺失或读取失败返回空列表。

定义行：`112`

### `load_open_orders`

```python
def load_open_orders(*, conn_factory: Callable[[], Any] | None=None) -> list[dict[str, Any]] | None
```

按 ``order_id DESC`` 读取有效挂单；表缺失返回空列表，DB 异常返回 ``None``。

定义行：`127`

### `write_orders`

```python
def write_orders(records: Sequence[Mapping[str, Any]], imported_at: str, conn: Any=None, *, conn_factory: Callable[[], Any] | None=None) -> None
```

将挂单记录按 ``order_id`` 主键幂等写入 ``open_orders``（自动适配旧表列）。

定义行：`143`

### `replace_order_groups`

```python
def replace_order_groups(groups: set[tuple[int, int]], records: Sequence[Mapping[str, Any]], *, conn_factory: Callable[[], Any] | None=None) -> None
```

在单事务内按 ``(char_id, is_corp)`` 删除旧挂单并写入新挂单集合。

定义行：`170`

### `apply_order_outcomes_db`

```python
def apply_order_outcomes_db(outcomes: Sequence[Mapping[str, Any]], *, conn_factory: Callable[[], Any] | None=None) -> bool
```

按订单变动结果删除已结束挂单或回写剩余量；失败记日志并返回 ``False``。

定义行：`191`

### `write_order_events`

```python
def write_order_events(outcomes: Sequence[Mapping[str, Any]], *, conn_factory: Callable[[], Any] | None=None) -> None
```

将订单变动结果写入 ``order_events`` 台账（兼容 v28/v29 列）；表缺失或写入失败仅记日志。

定义行：`216`

### `snapshot_signature`

```python
def snapshot_signature(*, conn_factory: Callable[[], Any] | None=None) -> tuple[Any, ...]
```

返回 ``asset_snapshots`` 的 ``(行数, 最新日期)`` 指纹；异常或表缺失返回空元组。

定义行：`276`

### `orders_signature`

```python
def orders_signature(*, conn_factory: Callable[[], Any] | None=None) -> tuple[Any, ...]
```

返回 ``open_orders`` 的 ``(行数, 最近导入时间)`` 指纹；异常或表缺失返回空元组。

定义行：`290`

### `fill_type_names`

```python
def fill_type_names(records: list[dict[str, Any]]) -> None
```

用 ``reference.db`` 的 ``item.zh_name`` 原地补全缺失的 ``type_name``。

定义行：`304`

### `regions_by_location`

```python
def regions_by_location(location_ids: set[int]) -> dict[int, int]
```

将 NPC 空间站 ``location_id`` 映射为 ``region_id``（含五大贸易中心星系兜底）。

定义行：`328`

### `regions_by_order`

```python
def regions_by_order(records: Sequence[Mapping[str, Any]]) -> dict[int, int]
```

返回 ``&#123;order_id: region_id&#125;`` 映射；地点无法解析区域的挂单不包含在内。

定义行：`354`

### `load_market_quotes`

```python
def load_market_quotes(records: Sequence[Mapping[str, Any]]) -> dict[int, dict[str, Any]]
```

为挂单列表读取本地 ``market.db`` 行情，返回 ``&#123;order_id: &#123;"sell", "buy", "time"&#125;&#125;``。

定义行：`367`
