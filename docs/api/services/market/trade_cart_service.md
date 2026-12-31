# services.market.trade_cart_service

> 源文件 `services/market/trade_cart_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

贸易购物车纯 Python 业务服务（零 Qt 依赖）。

## 函数

### `_read_list_type`

```python
def _read_list_type(value: Any) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`44`

### `_normalize_cart_item`

```python
def _normalize_cart_item(item: dict[str, Any]) -> dict[str, Any]
```

补齐 v2 执行单字段并兼容 v1 老条目。

定义行：`51`

### `_read_text`

```python
def _read_text(value: Any) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`69`

### `_read_float`

```python
def _read_float(value: Any) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`73`

### `group_key_of`

```python
def group_key_of(item: dict) -> str
```

生成贸易方向分组键（按业务分区 `list_type` + 起终点 + 挂单模式彻底隔离）。

定义行：`77`

### `group_label_of`

```python
def group_label_of(item: dict) -> str
```

生成贸易方向分组标题，如 `Jita(卖单) → Amarr(买单)` 或 `Jita 蹲站`。

定义行：`87`

### `summarize_items`

```python
def summarize_items(items: list[dict]) -> dict[str, int | float]
```

汇总条目数、金额、体积、预计利润、总跳数、ISK/跳与抵押货值。

定义行：`99`

## 类

### `class TradeCartService`

维护贸易购物车条目、分组视图与 JSON 持久化。

定义行：`127`

#### 方法

##### `__init__`

```python
def __init__(self, path: str | None=None, *, icon_resolver: Callable[[Any], str] | None=None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`130`
##### `_file_path`

```python
def _file_path(self) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`137`
##### `load`

```python
def load(self) -> None
```

从磁盘加载购物车条目；自动无缝迁移 v1 旧文件到 v2，不丢数据。

定义行：`140`
##### `save`

```python
def save(self) -> None
```

将当前购物车原子写回磁盘。

定义行：`161`
##### `rebuild`

```python
def rebuild(self, *, icon_resolver: Callable[[Any], str] | None=None) -> list[dict]
```

按方向分组重建视图列表并缓存。

定义行：`171`
##### `groups`

```python
def groups(self, *, icon_resolver: Callable[[Any], str] | None=None) -> list[dict]
```

返回分组视图的浅拷贝列表；传入 icon_resolver 时会按其重新生成。

定义行：`218`
##### `totals`

```python
def totals(self) -> dict[str, int | float]
```

返回整车汇总统计。

定义行：`225`
##### `count`

```python
def count(self) -> int
```

返回购物车条目总数。

定义行：`230`
##### `locate`

```python
def locate(self, group_index: int, row_index: int) -> dict | None
```

按分组下标与组内行下标定位原始条目；越界返回 None。

定义行：`235`
##### `set_qty_for_row`

```python
def set_qty_for_row(self, row: dict, qty: int) -> bool
```

按 6 元组定位条目并设置数量（避免原地累加时误改末尾无关商品）。

定义行：`246`
##### `add`

```python
def add(self, row: dict) -> tuple[bool, str]
```

从贸易排行行加入条目；同方向同物品累加数量。返回 `(是否变更, 提示文案)`。

定义行：`273`
##### `set_qty`

```python
def set_qty(self, group_index: int, row_index: int, qty: int) -> bool
```

修改指定条目数量（最小为 1），返回是否变更。

定义行：`347`
##### `toggle_purchased`

```python
def toggle_purchased(self, group_index: int, row_index: int) -> bool
```

切换指定条目已购买/已勾选标记（checked 与 purchased 同步），返回是否变更。

定义行：`358`
##### `update_fields`

```python
def update_fields(self, group_index: int, row_index: int, **fields: Any) -> bool
```

更新指定条目的 v2 执行单字段（target_price/cost_basis/breakeven_price/jumps/net_profit/list_type）。

定义行：`371`
##### `remove`

```python
def remove(self, group_index: int, row_index: int) -> str | None
```

移除指定条目并返回显示名；未命中返回 None。

定义行：`399`
##### `clear_purchased`

```python
def clear_purchased(self) -> int
```

清理全部已购买条目，返回清理数量。

定义行：`411`
##### `clear_scope`

```python
def clear_scope(self, list_type: str, *, from_hub: str | None=None, to_hub: str | None=None) -> int
```

按业务分区（及可选起终点航线/空间站）清空购物车条目，返回删除数量。

定义行：`422`
##### `replace_scope_items`

```python
def replace_scope_items(self, list_type: str, from_hub: str, to_hub: str, rows: list[dict[str, Any]]) -> int
```

原子替换指定分区与航线下的购物车条目（用于一键自动拼满一船）。

定义行：`450`
