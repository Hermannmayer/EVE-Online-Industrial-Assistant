# services.esi.character_trade_profile

> 源文件 `services/esi/character_trade_profile.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

角色分站贸易税率解析服务 — 读取真实贸易技能与未修饰声望，403/未登录优雅降级。

## 函数

### `invalidate_standings_cache`

```python
def invalidate_standings_cache(character_id: int | None=None) -> None
```

清理角色声望内存缓存；传入 `character_id` 时仅清理该角色，否则清空全部。

定义行：`73`

### `_resolve_char_config_entry`

```python
def _resolve_char_config_entry(*, char_name: str | None=None, character_id: int | None=None, token_name: str='') -> tuple[str, dict[str, Any] | None]
```

从 `char_config.json` 中按显示名、esi_character_id 或 esi_name 匹配角色配置条目。

定义行：`82`

### `_skills_from_char_config`

```python
def _skills_from_char_config(entry: dict[str, Any] | None) -> tuple[int, int, int]
```

从 `char_config.json` 角色条目的 `skills` 读取贸易三技能等级（兼容中英文键）。

定义行：`124`

### `_standings_from_char_config`

```python
def _standings_from_char_config(entry: dict[str, Any] | None, region_id: int) -> tuple[float, float, bool]
```

从 `char_config.json` 角色条目的 `market[hub]` 读取势力/军团声望。

定义行：`147`

### `_load_trade_skills`

```python
def _load_trade_skills(character_id: int | None) -> tuple[int, int, int, str]
```

从 `user.db` 读取角色贸易技能与名称；缺失时回退 0 级。

定义行：`165`

### `_station_corp_and_region`

```python
def _station_corp_and_region(station_id: int) -> tuple[int, int]
```

查询 NPC 空间站的 `corporation_id` 与所属 `region_id`。

定义行：`207`

### `_fetch_character_standings`

```python
async def _fetch_character_standings(character_id: int) -> tuple[list[dict[str, Any]], bool, bool]
```

拉取角色原始声望（带 15 分钟内存缓存；403/未授权同样负缓存，避免扫描阻塞）。

定义行：`223`

### `resolve_character_trade_profile`

```python
async def resolve_character_trade_profile(character_id: int | None=None, station_id: int | None=None, region_id: int | None=None, char_name: str | None=None) -> dict[str, Any]
```

解析角色在指定空间站/星域的真实贸易税费配置。

定义行：`269`
