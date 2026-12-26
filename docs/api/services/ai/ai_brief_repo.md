# services.ai.ai_brief_repo

> 源文件 `services/ai/ai_brief_repo.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 研判缓存、历史与交易画像的数据访问层（零运行时 DDL，表结构由 schema_migrations v25/v6 管理）。

## 函数

### `_get_db`

```python
def _get_db() -> Any
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`23`

### `load_trading_profile_row`

```python
def load_trading_profile_row() -> tuple[Any, Any, Any] | None
```

从 user.db 读取单行交易画像 (capital, focus, risk)。

定义行：`29`

### `save_trading_profile_row`

```python
def save_trading_profile_row(capital: str, focus: str, risk: str) -> None
```

持久化用户交易画像到 user.db（best-effort）。

定义行：`41`

### `fetch_latest_market_prices`

```python
def fetch_latest_market_prices(region_id: int, type_ids: list[int]) -> dict[int, tuple[float | None, float | None]]
```

批量查询指定星域最新 (sell_price, buy_price)。

定义行：`58`

### `fetch_latest_sell_prices`

```python
def fetch_latest_sell_prices(type_ids: list[int]) -> dict[int, float]
```

从 mkt.market_prices 查询最新 Jita 卖价（用于历史研判回测，0 LLM token）。

定义行：`85`

### `insert_brief_history_rows`

```python
def insert_brief_history_rows(rows: list[tuple[Any, ...]]) -> None
```

批量写入 ai_brief_history 归档记录（best-effort）。

定义行：`114`

### `fetch_brief_history_rows`

```python
def fetch_brief_history_rows(limit: int=30) -> list[Any]
```

读取最近研判卡片原始行。

定义行：`131`

### `load_persisted_ai_briefs`

```python
def load_persisted_ai_briefs() -> dict[str, dict[str, Any]]
```

从 market.db 的 ai_brief_cache 读取各范围最近一次 AI 投资研判。

定义行：`147`

### `save_persisted_ai_brief`

```python
def save_persisted_ai_brief(scope: str, entry: dict[str, Any]) -> None
```

将最新一次 AI 投资研判按 scope 持久化到 market.db。

定义行：`175`
