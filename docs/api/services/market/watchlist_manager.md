# services.market.watchlist_manager

> 源文件 `services/market/watchlist_manager.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

关注列表数据层 — 价格监控 CRUD / 阈值设置 / 价格变化检测

## 函数

### `_message`

```python
def _message(zh: str, en: str) -> str
```

按界面语言选择告警文案：en-US 返回 en，其余返回 zh。

定义行：`15`

### `_db`

```python
def _db() -> DatabaseManager
```

惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。

定义行：`20`

### `_record_condition_cooldown`

```python
def _record_condition_cooldown(key: tuple[int, int, str], now_ts: float) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`63`

### `_in_condition_cooldown`

```python
def _in_condition_cooldown(key: tuple[int, int, str], now_ts: float, cooldown_minutes: float) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`73`

### `_db_file_key`

```python
def _db_file_key(conn) -> str
```

Resolve the underlying DB file path for once-only DDL guarding (empty for in-memory).

定义行：`87`

### `_ensure_extra_columns`

```python
def _ensure_extra_columns(conn, *, force: bool=False) -> None
```

惰性为既有 watchlist_items 表补齐可选阈值与告警冷却列，并确保 (type_id, region_id) 唯一索引。

定义行：`99`

### `init_db`

```python
def init_db()
```

初始化关注列表表

定义行：`143`

### `_added_sell_price`

```python
def _added_sell_price(conn, type_id: int, region_id: int | None=None) -> float | None
```

加入关注那一刻的卖价：优先取当前关注 region_id，缺失时回退 Jita；仍无 → None。

定义行：`156`

### `add_to_watchlist`

```python
def add_to_watchlist(type_id: int, region_id: int=10000002, note: str='', buy_threshold: float | None=None, sell_threshold: float | None=None, min_net_spread_pct: float | None=None) -> int
```

添加物品到关注列表，返回新记录 id。

定义行：`173`

### `remove_from_watchlist`

```python
def remove_from_watchlist(item_id: int) -> bool
```

删除关注列表中的物品

定义行：`207`

### `get_watchlist`

```python
def get_watchlist() -> list[dict]
```

获取所有关注物品，JOIN item 表获取名称和市场价格

定义行：`216`

### `update_watchlist_item`

```python
def update_watchlist_item(item_id: int, note: object=_UNSET, buy_threshold: float | None=None, sell_threshold: float | None=None, min_net_spread_pct: object=_UNSET, *, conn=None) -> bool
```

更新关注物品的备注或阈值（note / min_net_spread_pct 显式传 None 可清空，不传则保持不变）。

定义行：`270`

### `update_thresholds`

```python
def update_thresholds(item_id: int, buy_threshold: float | None, sell_threshold: float | None, volume_ratio_threshold: float | None=None, min_net_spread_pct: float | None=None, buy_trigger_mode: str | None=None, conn=None) -> bool
```

更新关注物品的买价/卖价/放量比/净价差阈值（允许传 None 清空阈值，支持外部事务 conn）。

定义行：`318`

### `_in_cooldown`

```python
def _in_cooldown(last_alert_at: str | None, now_dt, cooldown_hours: float) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`370`

### `_latest_volume_ratio`

```python
def _latest_volume_ratio(conn, type_id: int, region_id: int) -> float | None
```

计算最新一日成交量 / 近 30 日均量；无表或无历史返回 None。

定义行：`389`

### `_parse_alert_map`

```python
def _parse_alert_map(raw: object) -> dict[str, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`415`

### `check_price_changes`

```python
def check_price_changes(cooldown_hours: float | None=None, *, cooldown_minutes: float=60.0, sales_tax_rate: float | None=None, broker_fee_rate: float=0.03, sell_broker_fee_rate: float | None=None) -> list[dict]
```

遍历关注列表，检测价格变动、买/卖价阈值穿越、放量异动与净价差翻正（按条件独立冷却）。

定义行：`427`
