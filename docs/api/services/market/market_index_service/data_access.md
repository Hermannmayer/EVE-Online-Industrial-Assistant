# services.market.market_index_service.data_access

> 源文件 `services/market/market_index_service/data_access.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

大盘指数的数据读取、锚定日判定与官方成员集合。

## 函数

### `_table_has_column`

```python
def _table_has_column(conn, table: str, column: str) -> bool
```

`table` 是否存在且含 `column`（表不存在 → False）。

定义行：`25`

### `_table_exists`

```python
def _table_exists(conn, name: str) -> bool
```

表是否存在。`name` 可以带库前缀（如 `ref.item`）—— 带前缀时查那张库的 `sqlite_master`。

定义行：`36`

### `_last_history_day`

```python
def _last_history_day(conn_mgr, region_id: int) -> date | None
```

最新**已补齐**的**成交**数据日（只看 `price_history`，覆盖数达标的那天）。

定义行：`51`

### `latest_price_day`

```python
def latest_price_day(region_id: int=JITA_RID, _db=None) -> str | None
```

`price_history` / 全服价的最新日期（**不做覆盖度校验**，~ms）。

定义行：`105`

### `_last_plex_day`

```python
def _last_plex_day(conn_mgr) -> date | None
```

PLEX 指数的最新数据日：全域 PLEX 成交已补齐日与 `global_price_daily` 最新日取较晚者。

定义行：`129`

### `_split_anchors`

```python
def _split_anchors(conn_mgr, region_id: int) -> tuple[date | None, date | None]
```

返回 `(区域成交锚定日, PLEX 锚定日)`。

定义行：`142`

### `_last_day`

```python
def _last_day(conn_mgr, region_id: int) -> date | None
```

指数计算用的最新数据日：**区域成交**已补齐日与 **PLEX** 最新日取较晚者。

定义行：`147`

### `_active_history_ids`

```python
def _active_history_ids(conn, region_id: int) -> set[int]
```

该区域 `price_history` 里**有任意历史行**的 type_id 集合（覆盖索引扫描，不读表）。

定义行：`157`

### `_global_price_type_ids`

```python
def _global_price_type_ids(conn) -> set[int]
```

`global_price_daily` 里有行的 type_id（只有 PLEX 这类全服统一价品种，表很小）。

定义行：`168`

### `_read_region_history`

```python
def _read_region_history(conn, out: dict[int, list[tuple[str, float, int]]], region_id: int, ids: Sequence[int], start: date, end: date) -> None
```

把 `price_history` 里 `region_id` 的 `ids` 行追加进 `out`（按 `_SQL_CHUNK` 分批）。

定义行：`175`

### `_load_observations`

```python
def _load_observations(conn_mgr, region_id: int, type_ids: Iterable[int], start: date, end: date, *, region_end: Any=_UNSET_ANCHOR) -> dict[int, list[tuple[str, float, int]]]
```

读 `price_history` → `&#123;type_id: [(date, average, volume), ...]&#125;`（按日期升序）。

定义行：`198`

### `_load_global_observations`

```python
def _load_global_observations(conn, type_ids: Iterable[int], start: date, end: date) -> dict[int, list[tuple[str, float, int]]]
```

读 `global_price_daily`（全服统一价）→ 与 `price_history` 同形的序列。

定义行：`236`

### `_load_names`

```python
def _load_names(conn_mgr, type_ids: Iterable[int]) -> dict[int, str]
```

`&#123;type_id: 中文名（退回英文名，再退回 #id）&#125;`；reference.db 没表 → `&#123;&#125;`。

定义行：`265`

### `official_index_members`

```python
def official_index_members(conn_mgr=None) -> dict[str, set[int]]
```

官方 MER 四指数篮子（`&#123;mpi, pppi, sppi, cpi&#125;` → type_id 集合）—— 指数与异动榜的唯一口径。

定义行：`285`

### `_official_classes`

```python
def _official_classes(conn_mgr) -> tuple[set[int], set[int]]
```

官方 MER 篮子的 PPPI / SPPI 成员集合（= :func:`official_index_members` 的对应两项）。

定义行：`311`

### `production_input_classes`

```python
def production_input_classes(db=None) -> tuple[set[int], set[int]]
```

**生产投入品**的 PPPI / SPPI 划分 —— 指数篮子与异动榜共用的唯一口径。

定义行：`317`

### `production_inputs`

```python
def production_inputs(db=None) -> set[int]
```

生产投入品 = PPPI ∪ SPPI（见 :func:`production_input_classes`）。

定义行：`330`

### `_member_sets`

```python
def _member_sets(conn_mgr, keys: Sequence[str]) -> dict[str, set[int]]
```

`&#123;key: 候选成分&#125;`：**官方 MER 篮子**的成员集合（指数与异动榜同一口径）。

定义行：`336`
