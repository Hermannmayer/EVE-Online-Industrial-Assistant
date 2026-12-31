# services.esi.esi_oauth_resources

> 源文件 `services/esi/esi_oauth_resources.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 资产、蓝图、工业产线、个人合同、技能队列与军团信息拉取服务。

## 函数

### `_get_json`

```python
async def _get_json(client: Any, url: str, token: str, *, scope_hint: str='技能/增效体') -> Any
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`19`

### `_resolve_target_token_row`

```python
def _resolve_target_token_row(character_id: int | None=None) -> dict[str, Any] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`51`

### `_get_paged_json_async`

```python
async def _get_paged_json_async(session: aiohttp.ClientSession, url: str, access_token: str, *, required_scope: str, required_role: str='', label: str, granted_scopes: set[str], max_concurrency: int=8) -> tuple[list[dict[str, Any]], dict[str, Any] | None]
```

并发分页拉取 ESI 列表接口（依据 `X-Pages` 头，并发上限 8），403 时返回结构化错误。

定义行：`59`

### `_fetch_character_corp_id_async`

```python
async def _fetch_character_corp_id_async(session: aiohttp.ClientSession, char_id: int) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`174`

### `get_character_corporation_id`

```python
def get_character_corporation_id(character_id: int) -> int
```

同步查询角色所属军团 ID；失败返回 0。

定义行：`188`

### `_fetch_corp_divisions_map_async`

```python
async def _fetch_corp_divisions_map_async(session: aiohttp.ClientSession, corp_id: int, access_token: str, *, granted_scopes: set[str] | None=None, warnings_out: list[str] | None=None) -> dict[str, str]
```

解析军团 `CorpSAG1`~`CorpSAG7` 自定义分部名称；缺权限或失败时记录告警并返回默认中文名。

定义行：`208`

### `_fetch_esi_resource_async`

```python
async def _fetch_esi_resource_async(*, kind: str, is_corp: bool, character_id: int | None=None) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`251`

### `_run_esi_fetch_sync`

```python
def _run_esi_fetch_sync(*, kind: str, is_corp: bool, character_id: int | None=None) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`356`

### `fetch_personal_assets`

```python
def fetch_personal_assets(character_id: int | None=None) -> dict[str, Any]
```

拉取个人仓库资产（并发分页），403 时返回结构化中文错误。

定义行：`369`

### `fetch_corp_assets`

```python
def fetch_corp_assets(character_id: int | None=None) -> dict[str, Any]
```

拉取军团仓库资产并解析 `CorpSAG1`~`CorpSAG7` 自定义分部名称。

定义行：`374`

### `fetch_personal_blueprints`

```python
def fetch_personal_blueprints(character_id: int | None=None) -> dict[str, Any]
```

拉取个人蓝图库（并发分页），403 时返回结构化中文错误。

定义行：`379`

### `fetch_corp_blueprints`

```python
def fetch_corp_blueprints(character_id: int | None=None) -> dict[str, Any]
```

拉取军团蓝图库并解析分部名称，403 时区分缺少 Scope 与缺少 Director 权限。

定义行：`384`

### `fetch_corp_industry_jobs`

```python
def fetch_corp_industry_jobs(character_id: int | None=None) -> dict[str, Any]
```

拉取军团工业产线作业，403 时区分缺少 Scope 与缺少 Factory Manager / Director 权限。

定义行：`389`

### `fetch_personal_industry_jobs`

```python
def fetch_personal_industry_jobs(character_id: int | None=None) -> dict[str, Any]
```

拉取个人工业产线作业（`include_completed=false`），403 时返回结构化中文错误。

定义行：`394`

### `fetch_character_contracts`

```python
def fetch_character_contracts(character_id: int | None=None) -> dict[str, Any]
```

拉取角色个人合同列表（并发分页），403 时返回结构化中文错误。

定义行：`399`

### `invalidate_esi_meta_caches`

```python
def invalidate_esi_meta_caches() -> None
```

清理玩家建筑名缓存与角色军团职务缓存。

定义行：`411`

### `fetch_character_corp_roles`

```python
def fetch_character_corp_roles(character_id: int | None=None) -> dict[str, Any]
```

读取角色军团职务列表（带 10 分钟缓存），缺 Scope 或失败时返回 `roles=[]` 不阻断主流程。

定义行：`417`

### `resolve_structure_names`

```python
def resolve_structure_names(character_id: int | None, structure_ids: set[int]) -> dict[int, str]
```

批量解析玩家建筑名称（带正缓存 1h / 负缓存 10m），无权限时静默跳过。

定义行：`460`
