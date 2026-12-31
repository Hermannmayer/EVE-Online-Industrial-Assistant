# services.market.market_macro_sql

> 源文件 `services/market/market_macro_sql.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

宏观板块矩阵历史行情 SQL 聚合辅助模块（无窗口函数纯 GROUP BY + 精确主键点查）。

## 函数

### `_window_pct_sql`

```python
def _window_pct_sql(r_sum: float | None, r_cnt: int, b_sum: float | None, b_cnt: int, first_p: float | None, last_p: float | None) -> float | None
```

根据 SQL 窗口聚合结果计算涨跌幅，与 `_pct_change_from_series` 口径完全一致。

定义行：`11`

### `_fallback_python_stats`

```python
def _fallback_python_stats(conn, region_id: int, tids: list[int], anchor: date, start_180: str, start_30: str, end_s: str) -> dict[int, tuple[float, float, float | None, float | None, float | None, float | None]]
```

仅对含时间后缀或停盘缺前一日等极少数物品回退纯 Python 计算，保证与原字典口径分毫不差。

定义行：`29`

### `query_sector_history_stats`

```python
def query_sector_history_stats(conn, region_id: int, type_ids: list[int], anchor: date) -> dict[int, tuple[float, float, float | None, float | None, float | None, float | None]]
```

无窗口函数纯 GROUP BY 单趟聚合计算最新价、30d 成交额与 1d/7d/30d/90d 涨跌幅。

定义行：`71`
