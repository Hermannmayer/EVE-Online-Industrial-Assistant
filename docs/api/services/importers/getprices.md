# services.importers.getprices

> 源文件 `services/importers/getprices.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

市场价格拉取 — 4 大贸易中心订单簿 + 成交量历史

两阶段：
  1. 先拉 /markets/prices/（1次请求，极快）做兜底
  2. 并发拉取 4 区域订单，用真实买卖价覆盖

## 函数

### `_db_path`

```python
def _db_path() -> str
```

动态解析市场库路径，同时兼容测试对 DATABASE_PATH 的 monkeypatch。

定义行：`36`

### `write_progress`

```python
def write_progress(cur: int, total: int, phase: str='')
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`107`

### `init_db`

```python
async def init_db()
```

确保 market_prices 和 market_volume_snapshots 表存在（幂等）

定义行：`147`

### `save_global_price_snapshot`

```python
async def save_global_price_snapshot(baseline: dict[int, dict], day: str | None=None) -> int
```

把 `/markets/prices/` 的**全服统一价**按天存一条（只存锚定集合）。

定义行：`182`

### `main`

```python
async def main(regions: list[tuple[str, int]] | None=None, progress_cb: Callable[[int, str], None] | None=None, should_stop: Callable[[], bool] | None=None) -> dict
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`221`

### `fetch_baseline_only`

```python
async def fetch_baseline_only(progress_cb: Callable[[int, str], None] | None=None)
```

快速基础价格兜底 — 仅拉 /markets/prices/（1 次请求）。

定义行：`352`

### `run_price_update`

```python
def run_price_update(regions: list[str] | None=None, progress_cb: Callable[[int, str], None] | None=None, should_stop: Callable[[], bool] | None=None)
```

运行价格更新。

定义行：`374`

### `fetch_and_save_histories`

```python
async def fetch_and_save_histories(regions: list[tuple[str, int]], progress_cb: Callable[[int, str], None] | None=None, *, use_everef: bool=True, full_scan: bool=False) -> int
```

按 TTL 增量拉取「产物 ∪ 材料」+「PLEX 全域」的市场历史，写入 market.db.price_history。

定义行：`408`
