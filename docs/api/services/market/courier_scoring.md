# services.market.courier_scoring

> 源文件 `services/market/courier_scoring.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

快递合同扫描的玩家建筑访问权限缓存、建表与空间站元数据辅助模块。

## 函数

### `_ensure_tables`

```python
def _ensure_tables() -> None
```

确保 market.db 中存在公开合同表与玩家建筑访问缓存表。

定义行：`37`

### `_is_player_structure`

```python
def _is_player_structure(location_id: int) -> bool
```

判断给定位置 ID 是否为玩家自建建筑（>= 1e12）。

定义行：`68`

### `_get_public_structure_ids`

```python
async def _get_public_structure_ids(client: APIClient) -> set[int]
```

拉取并缓存公开玩家建筑 ID 集合（24h TTL）。

定义行：`73`

### `_load_structure_cache`

```python
def _load_structure_cache() -> dict[int, dict[str, Any]]
```

读取本地玩家建筑访问权限缓存。

定义行：`92`

### `_save_structure_cache_row`

```python
def _save_structure_cache_row(structure_id: int, name: str, solar_system_id: int, access_status: str) -> None
```

持久化单条玩家建筑访问状态记录。

定义行：`110`

### `_cache_fresh`

```python
def _cache_fresh(checked_at: str, ttl_s: float) -> bool
```

判断 ISO 时间戳是否在 TTL 有效期内。

定义行：`127`

### `resolve_structure_access`

```python
async def resolve_structure_access(structure_id: int, character_id: int | None=None) -> dict[str, Any]
```

解析单个玩家建筑访问状态，含 6h `403` 负缓存。

定义行：`140`

### `_load_station_meta`

```python
def _load_station_meta(station_ids: set[int]) -> dict[int, tuple[str, int, str, float]]
```

批量加载 NPC 空间站的名称、星系 ID、星系名与安等。

定义行：`191`
