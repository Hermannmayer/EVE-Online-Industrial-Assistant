# services.esi.esi_oauth_service

> 源文件 `services/esi/esi_oauth_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

纯 Python ESI OAuth PKCE 与角色技能/增效体导入服务。

协议参数、scope 与 `esi_tokens` 加密存储供 FastAPI 路由直接调用，与桌面端调用方保持 1:1 一致。

## 函数

### `_utc_now`

```python
def _utc_now() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`74`

### `_utc_after`

```python
def _utc_after(seconds: int) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`78`

### `_still_valid`

```python
def _still_valid(expires_at: str | None) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`82`

### `_get_refresh_lock`

```python
def _get_refresh_lock(character_id: int) -> threading.Lock
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`89`

### `_ensure_tokens_table`

```python
def _ensure_tokens_table() -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`98`

### `_decode_token_field`

```python
def _decode_token_field(value: str | None) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`116`

### `_decrypt_row`

```python
def _decrypt_row(row: Any) -> dict[str, Any] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`127`

### `load_token_row`

```python
def load_token_row(character_name: str) -> dict[str, Any] | None
```

按角色名读取 `esi_tokens` 绑定行。

定义行：`136`

### `load_token_row_by_id`

```python
def load_token_row_by_id(character_id: int) -> dict[str, Any] | None
```

按 character_id 读取 `esi_tokens` 绑定行。

定义行：`147`

### `list_token_rows`

```python
def list_token_rows() -> list[dict[str, Any]]
```

列出全部已绑定角色（按角色名排序）。

定义行：`158`

### `save_token_row`

```python
def save_token_row(character_id: int, character_name: str, refresh_token: str, access_token: str, access_expires_at: str) -> None
```

加密写入或更新 `esi_tokens` 绑定行。

定义行：`168`

### `delete_token_row`

```python
def delete_token_row(character_id: int) -> None
```

删除指定 character_id 的 ESI 令牌绑定。

定义行：`196`

### `_pkce_pair`

```python
def _pkce_pair() -> tuple[str, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`202`

### `_jwt_claims`

```python
def _jwt_claims(access_token: str) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`208`

### `_character_from_claims`

```python
def _character_from_claims(claims: dict[str, Any], fallback_id: int | None, fallback_name: str | None) -> tuple[int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`215`

### `_extra_scopes`

```python
def _extra_scopes() -> tuple[str, ...]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`258`

### `_authorize_url`

```python
def _authorize_url(code_challenge: str, state: str, extra_scopes: tuple[str, ...]=()) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`264`

### `_post_token`

```python
async def _post_token(client: Any, data: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`277`

### `_get_json`

```python
async def _get_json(client: Any, url: str, token: str, *, scope_hint: str='技能/增效体') -> Any
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`300`

### `_persist_token_payload`

```python
def _persist_token_payload(payload: dict[str, Any], *, previous_refresh: str | None=None, fallback_id: int | None=None, fallback_name: str | None=None) -> tuple[str, int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`332`

### `_refresh_token`

```python
async def _refresh_token(client: Any, row: dict[str, Any]) -> tuple[str, int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`351`

### `_browser_authorize`

```python
async def _browser_authorize(client: Any) -> tuple[str, int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`368`

### `_obtain_token`

```python
async def _obtain_token(client: Any, character_name: str | None, *, force_browser: bool, allow_browser: bool=True) -> tuple[str, int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`408`

### `_resolve_skill_names`

```python
def _resolve_skill_names(skill_ids: list[int]) -> dict[int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`460`

### `_import_async`

```python
async def _import_async(character_name: str | None, *, force_browser: bool) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`472`

### `import_character_esi_payload`

```python
def import_character_esi_payload(character_name: str | None=None, *, force_browser: bool=False) -> dict[str, Any]
```

同步入口：从 ESI 获取单个角色的技能与增效体（有绑定且非强制浏览器则静默刷新）。

定义行：`502`

### `_map_order`

```python
def _map_order(raw: dict[str, Any], char_id: int) -> dict[str, Any]
```

ESI 订单对象映射为 `open_orders` 记录；`is_buy_order` 缺失代表卖单（0）。

定义行：`522`

### `_fill_order_names`

```python
def _fill_order_names(records: list[dict[str, Any]]) -> None
```

用本地 reference.db 批量补齐挂单的 `type_name` 与 NPC 空间站 `location_name`。

定义行：`541`

### `_sync_wallets_and_orders_async`

```python
async def _sync_wallets_and_orders_async(include_corp: bool, progress_cb: Any=None, should_stop: Any=None) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`577`

### `sync_all_characters_wallet_and_orders`

```python
def sync_all_characters_wallet_and_orders(include_corp: bool=True, progress_cb: Any=None, should_stop: Any=None) -> dict[str, Any]
```

同步全部已绑定 ESI 角色的钱包余额（可选含军团钱包）与未结挂单并覆盖落库。

定义行：`691`

## 类

### `class _TokenError`（继承 `RuntimeError`）

token 端点返回非 200 时抛出，区分 4xx invalid_grant 与 5xx 瞬时故障。

定义行：`57`

#### 方法

##### `__init__`

```python
def __init__(self, code: str, desc: str, status: int) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`60`

### `class EsiAuthRevoked`（继承 `RuntimeError`）

401：令牌失效或授权已被撤销，需要重新授权。

定义行：`66`

### `class EsiScopeMissing`（继承 `RuntimeError`）

403：令牌有效但缺少所需 scope。

定义行：`70`

### `class _CallbackServer`（继承 `HTTPServer`）

::: warning ⚠️ 待补 docstring
此类暂无 docstring，欢迎补充。
:::

定义行：`228`

### `class _CallbackHandler`（继承 `BaseHTTPRequestHandler`）

::: warning ⚠️ 待补 docstring
此类暂无 docstring，欢迎补充。
:::

定义行：`234`

#### 方法

##### `do_GET`

```python
def do_GET(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`237`
##### `log_message`

```python
def log_message(self, *args: object) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`254`
