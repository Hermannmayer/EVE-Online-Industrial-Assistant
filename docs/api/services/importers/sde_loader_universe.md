# services.importers.sde_loader_universe

> 源文件 `services/importers/sde_loader_universe.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

SDE 空间站、星域、星系、科研代理人与 NPC 军团写入逻辑。

## 函数

### `_ref_db`

```python
async def _ref_db()
```

reference.db 写库上下文：per-DB 写锁 + 连接。

定义行：`38`

### `_ensure_dict`

```python
def _ensure_dict(data)
```

Normalize BSD YAML data (list or dict) to dict keyed by ID.

定义行：`45`

### `_station_rows`

```python
def _station_rows(sta_raw) -> list[tuple]
```

SDE station YAML → station 表行；兼容旧列表格式与新源字典格式。

定义行：`57`

### `write_stations`

```python
async def write_stations()
```

写入 station + station_operation + station_operation_service + station_service 表

定义行：`103`

### `_ensure_region_zh_column`

```python
async def _ensure_region_zh_column(db: aiosqlite.Connection) -> bool
```

reference.db（可重建缓存）一次性补 `region.zh_name` 列；补了 → True。

定义行：`203`

### `write_region_names`

```python
async def write_region_names(progress_cb: Callable[[int, str], None] | None=None) -> int
```

补齐 `region.zh_name`（CCP 官方中文星域名），返回写入条数。

定义行：`214`

### `_solar_system_columns`

```python
async def _solar_system_columns(db) -> set[str]
```

`solar_system` 表现有列（兼容极老/测试用的最小 schema）。

定义行：`253`

### `_region_backfill_rows`

```python
def _region_backfill_rows(existing: list[tuple[int, int | None, int | None]], geo: dict[int, tuple[int | None, int | None]]) -> list[tuple[int | None, int | None, int]]
```

只挑「库里 NULL 且 SDE 能给」的行 → `[(region_id, constellation_id, solar_system_id)]`。

定义行：`259`

### `_backfill_universe_region_ids`

```python
async def _backfill_universe_region_ids(progress_cb=None) -> int
```

历史库增量回填 `solar_system.region_id/constellation_id`（只补 NULL，不重导其它表）。

定义行：`274`

### `write_universe`

```python
async def write_universe(progress_cb=None)
```

写入 solar_system / region / stargate 表（星系名、安全等级、区域归属与星门图）。

定义行：`315`

### `write_research`

```python
async def write_research()
```

写入 research_agent + npc_corporation + agent 表

定义行：`425`
