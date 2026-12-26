# services.market.trade_cart_service

> 源文件 `services/market/trade_cart_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

贸易购物车纯 Python 业务服务（零 Qt 依赖）。

## 函数

### `_read_text`

```python
def _read_text(value: Any) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`28`

### `_read_float`

```python
def _read_float(value: Any) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`32`

### `group_key_of`

```python
def group_key_of(item: dict) -> str
```

生成贸易方向分组键。

定义行：`36`

### `group_label_of`

```python
def group_label_of(item: dict) -> str
```

生成贸易方向分组标题，如 `Jita(卖单) → Amarr(买单)`。

定义行：`41`

### `summarize_items`

```python
def summarize_items(items: list[dict]) -> dict[str, int | float]
```

汇总条目数、金额、体积与预计利润。

定义行：`50`

## 类

### `class TradeCartService`

维护贸易购物车条目、分组视图与 JSON 持久化。

定义行：`63`

#### 方法

##### `__init__`

```python
def __init__(self, path: str | None=None, *, icon_resolver: Callable[[Any], str] | None=None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`66`
##### `_file_path`

```python
def _file_path(self) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`72`
##### `load`

```python
def load(self) -> None
```

从磁盘加载购物车条目；版本不符或损坏时保留空列表。

定义行：`75`
##### `save`

```python
def save(self) -> None
```

将当前购物车原子写回磁盘。

定义行：`91`
##### `rebuild`

```python
def rebuild(self, *, icon_resolver: Callable[[Any], str] | None=None) -> list[dict]
```

按方向分组重建视图列表并缓存。

定义行：`99`
##### `groups`

```python
def groups(self, *, icon_resolver: Callable[[Any], str] | None=None) -> list[dict]
```

返回分组视图的浅拷贝列表；传入 icon_resolver 时会按其重新生成。

定义行：`143`
##### `totals`

```python
def totals(self) -> dict[str, int | float]
```

返回整车汇总统计。

定义行：`149`
##### `count`

```python
def count(self) -> int
```

返回购物车条目总数。

定义行：`153`
##### `locate`

```python
def locate(self, group_index: int, row_index: int) -> dict | None
```

按分组下标与组内行下标定位原始条目；越界返回 None。

定义行：`157`
##### `add`

```python
def add(self, row: dict) -> tuple[bool, str]
```

从贸易排行行加入条目；同方向同物品累加数量。返回 `(是否变更, 提示文案)`。

定义行：`167`
##### `set_qty`

```python
def set_qty(self, group_index: int, row_index: int, qty: int) -> bool
```

修改指定条目数量（最小为 1），返回是否变更。

定义行：`219`
##### `toggle_purchased`

```python
def toggle_purchased(self, group_index: int, row_index: int) -> bool
```

切换指定条目已购买标记，返回是否变更。

定义行：`229`
##### `remove`

```python
def remove(self, group_index: int, row_index: int) -> str | None
```

移除指定条目并返回显示名；未命中返回 None。

定义行：`239`
##### `clear_purchased`

```python
def clear_purchased(self) -> int
```

清理全部已购买条目，返回清理数量。

定义行：`250`
