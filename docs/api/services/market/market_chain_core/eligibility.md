# services.market.market_chain_core.eligibility

> 源文件 `services/market/market_chain_core/eligibility.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

产业链资格分类、缓存与成交额篮子选择。

## 函数

### `_eligible_cache_key`

```python
def _eligible_cache_key(conn) -> tuple[int, str] | None
```

生成 (cache_generation, ref_db_path) 缓存键；内存/临时库无法取路径时返回 None（不缓存）。

定义行：`29`

### `_classify_chain_eligible`

```python
def _classify_chain_eligible(conn) -> dict[str, set[int]] | None
```

按优先级（特殊 → 旗舰 → 势力 → T2 → T1 常规）互斥划分 5 条产业链候选物品集合（按 cache_generation 记忆化）。

定义行：`52`

### `_select_basket`

```python
def _select_basket(conn, chain_key: str, region_id: int, anchor_date: date, *, top_n: int=15, min_daily_isk: float | None=None, turnover_rows: list[tuple[int, float]] | None=None, eligible_ids: set[int] | None=None) -> list[tuple[int, float]]
```

从近 30 天 `price_history` 中按 ISK 成交额选出某条链的 Top N 产品。

定义行：`166`
