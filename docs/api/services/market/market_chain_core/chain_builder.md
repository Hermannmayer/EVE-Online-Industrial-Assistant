# services.market.market_chain_core.chain_builder

> 源文件 `services/market/market_chain_core/chain_builder.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

单条动态产业链的指数与成分贡献计算。

## 函数

### `_default_chain_me`

```python
def _default_chain_me(chain_key: str, activity: str) -> int
```

按 EVE 行业基准返回各产业链材料效率 ME（T1 制造=10，T2 制造=2，其余与反应=0）。

定义行：`24`

### `_chain_caliber_text`

```python
def _chain_caliber_text(region_id: int, chain_key: str) -> str
```

按区域与产业链生成准确的动态口径说明（不硬编码 Jita）。

定义行：`35`

### `_compute_chain_data`

```python
def _compute_chain_data(conn, chain_def: dict[str, str], region_id: int, days: int, anchor_date: date, conn_mgr=None, turnover_rows: list[tuple[int, float]] | None=None, eligible_ids: set[int] | None=None) -> tuple[dict[str, Any], list[tuple[Any, ...]]]
```

计算单条动态产业链的时间序列与成分贡献。

定义行：`54`
