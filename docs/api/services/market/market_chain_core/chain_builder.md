# services.market.market_chain_core.chain_builder

> 源文件 `services/market/market_chain_core/chain_builder.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

单条动态产业链的指数与成分贡献计算。

## 函数

### `_compute_chain_data`

```python
def _compute_chain_data(conn, chain_def: dict[str, str], region_id: int, days: int, anchor_date: date, conn_mgr=None, turnover_rows: list[tuple[int, float]] | None=None, eligible_ids: set[int] | None=None) -> tuple[dict[str, Any], list[tuple[Any, ...]]]
```

计算单条动态产业链的时间序列与成分贡献。

定义行：`23`
