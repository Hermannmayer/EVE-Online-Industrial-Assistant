# services.market.market_chain_core.dynamic_chains

> 源文件 `services/market/market_chain_core/dynamic_chains.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

动态产业链物化刷新与读取。

## 函数

### `refresh_chain_daily`

```python
def refresh_chain_daily(region_id: int=JITA_RID, days: int=180, _db=None) -> dict[str, Any]
```

计算并物化 3 条动态产业链的日度指数与成员贡献到 `market.db`。

定义行：`26`

### `get_dynamic_chains`

```python
def get_dynamic_chains(region_id: int=JITA_RID, days: int=90, _db=None) -> list[dict[str, Any]]
```

优先从 `market_chain_daily` 物化表快读；表不存在/空时内存实时计算（不写库）。

定义行：`110`
