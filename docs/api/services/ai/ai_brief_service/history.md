# services.ai.ai_brief_service.history

> 源文件 `services/ai/ai_brief_service/history.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 研判历史归档、价格回测、胜率统计与持久化存取。

## 函数

### `_lookup_current_sell_prices`

```python
def _lookup_current_sell_prices(type_ids: list[int]) -> dict[int, float]
```

从 mkt.market_prices 查询最新 Jita 卖价（用于历史研判回测，0 LLM token）。

定义行：`18`

### `_record_ai_brief_history`

```python
def _record_ai_brief_history(scope: str, cards: list[dict[str, Any]]) -> None
```

把本次研判卡片归档到 user.db ai_brief_history（best-effort）。

定义行：`23`

### `_parse_created_at_epoch`

```python
def _parse_created_at_epoch(raw: str) -> float | None
```

解析研判历史时间戳（支持 YYYY-MM-DD HH:MM / HH:MM:SS / ISO）。

定义行：`53`

### `_compute_ai_brief_history_stats`

```python
def _compute_ai_brief_history_stats(history: list[dict[str, Any]]) -> dict[str, Any]
```

统计历史研判回测胜率与平均涨跌幅。

定义行：`66`

### `_load_ai_brief_history`

```python
def _load_ai_brief_history(limit: int=30) -> list[dict[str, Any]]
```

读取最近研判卡片并与当前 market_prices.sell_price 对比回测（0 LLM token）。

定义行：`100`

### `_load_persisted_ai_briefs`

```python
def _load_persisted_ai_briefs() -> dict[str, dict[str, Any]]
```

从 market.db 的 ai_brief_cache 读取各范围最近一次 AI 投资研判。

定义行：`190`

### `_save_persisted_ai_brief`

```python
def _save_persisted_ai_brief(scope: str, entry: dict[str, Any]) -> None
```

将最新一次 AI 投资研判按 scope 持久化到 market.db。

定义行：`195`
