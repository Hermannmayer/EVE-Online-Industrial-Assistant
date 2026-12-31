# services.market.market_index_service.materialization

> 源文件 `services/market/market_index_service/materialization.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

大盘指数的物化表读写、增量续算与进程内缓存。

## 函数

### `_resolve_split_anchors`

```python
def _resolve_split_anchors(conn_mgr, region_id: int, anchor: date | None, region_anchor: Any, plex_anchor: Any) -> tuple[date | None, date | None]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`36`

### `_build_for`

```python
def _build_for(conn_mgr, region_id: int, keys: Sequence[str], anchor: date | None=None, sets: Mapping[str, set[int]] | None=None, obs: Mapping[int, Sequence[tuple[str, float, int]]] | None=None, *, region_anchor: Any=_UNSET_ANCHOR, plex_anchor: Any=_UNSET_ANCHOR) -> dict[str, _IndexPoints]
```

实时计算若干指数的点位（不写库）。

定义行：`52`

### `_read_materialized`

```python
def _read_materialized(conn_mgr, region_id: int, key: str) -> list[dict]
```

读物化表里某指数的点位；没有表/没有行 → `[]`。

定义行：`103`

### `_persist_points`

```python
def _persist_points(conn_mgr, region_id: int, key: str, points: Sequence[dict], *, replace: bool=False) -> None
```

把点位写回 `market_index_daily` —— 读路径算出的增量结果也必须落库，否则下次打开又重算。

定义行：`118`

### `read_materialized_index_daily`

```python
def read_materialized_index_daily(region_id: int, key: str, *, _db=None) -> list[dict]
```

公开 API：读取 `market_index_daily` 物化表里某星域某指数的逐日点位。

定义行：`147`

### `upsert_materialized_index_daily`

```python
def upsert_materialized_index_daily(region_id: int, key: str, points: Sequence[dict], *, replace: bool=False, _db=None) -> int
```

公开 API：幂等写入/更新 `market_index_daily` 物化表点位，返回写入行数。

定义行：`152`

### `_resolve_points`

```python
def _resolve_points(conn_mgr, region_id: int, keys: Sequence[str], anchor: date | None=None, sets: Mapping[str, set[int]] | None=None, obs: Mapping[int, Sequence[tuple[str, float, int]]] | None=None, *, region_anchor: Any=_UNSET_ANCHOR, plex_anchor: Any=_UNSET_ANCHOR) -> dict[str, list[dict]]
```

点位：**历史一律读已物化缓存、不重算**；只对「最后点位日 → 锚定日」的缺口做增量续算。

定义行：`167`

### `_anchor_key`

```python
def _anchor_key(anchor: date | None) -> str | None
```

锚定日 → 缓存 key 片段（`None` 表无数据）。

定义行：`247`

### `_cached_anchors`

```python
def _cached_anchors(conn_mgr, region_id: int) -> tuple[date | None, date | None]
```

分别缓存区域成交锚定日与 PLEX 锚定日，TTL 内复用。

定义行：`252`

### `_cached_anchor`

```python
def _cached_anchor(conn_mgr, region_id: int) -> date | None
```

锚定日（`_last_day`）随指数结果一起缓存：TTL 内复用即可。

定义行：`263`

### `_memo_lookup`

```python
def _memo_lookup(key: tuple[Any, ...]) -> Any
```

命中且未过期 → 返回深拷贝；未命中/已过期 → `_MEMO_MISS`。

定义行：`273`

### `_memo_store`

```python
def _memo_store(key: tuple[Any, ...], value: Any) -> None
```

写入缓存（值应视为不可变规范副本）；顺带清掉过期项，键数量有界。

定义行：`289`

### `clear_index_memory_cache`

```python
def clear_index_memory_cache() -> None
```

清空进程内指数缓存（`refresh_index_daily` 成功后自动调用；测试/价格刷新可显式调）。

定义行：`299`

### `refresh_index_daily`

```python
def refresh_index_daily(region_id: int=JITA_RID) -> int
```

重建 `market.db.market_index_daily`（五个指数逐日点位），返回写入行数。

定义行：`305`

### `rebuild_market_index_daily`

```python
def rebuild_market_index_daily(region_id: int=JITA_RID) -> int
```

公开 API：完整重建指定星域的 `market_index_daily` 物化表（委托 `refresh_index_daily`）。

定义行：`333`
