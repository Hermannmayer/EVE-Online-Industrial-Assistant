# services.market.market_pulse_service

> 源文件 `services/market/market_pulse_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场大盘聚合查询服务：负责从 market.db 读取各中心快照天数与日成交额序列。

## 函数

### `has_table`

```python
def has_table(conn: Any, name: str) -> bool
```

检查指定表是否存在于当前连接中（只读探表，不做 DDL）。

定义行：`17`

### `get_hub_snapshot_rows`

```python
def get_hub_snapshot_rows(hub_min_days: int=20) -> list[dict[str, Any]]
```

查询各贸易中心快照天数与最后日期，返回 `[&#123;hub, days, last, short&#125;]`。

定义行：`22`

### `get_turnover_series`

```python
def get_turnover_series(region_id: int, days: int=30) -> list[dict[str, Any]]
```

查询近 `days` 天的日成交额序列 `[&#123;date, isk&#125;]`（升序，过滤尾部残缺日）。

定义行：`47`
