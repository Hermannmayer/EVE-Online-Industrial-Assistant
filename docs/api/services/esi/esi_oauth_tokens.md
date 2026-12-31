# services.esi.esi_oauth_tokens

> 源文件 `services/esi/esi_oauth_tokens.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI OAuth PKCE 令牌加密存储、刷新锁、浏览器回调与授权管理服务。

## 函数

### `_get_refresh_lock`

```python
def _get_refresh_lock(character_id: int) -> threading.Lock
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`41`

### `_acquire_refresh_lock`

```python
async def _acquire_refresh_lock(lock: threading.Lock) -> None
```

异步获取某角色的线程刷新锁；返回时调用方持有锁，须在 finally 中释放。

定义行：`51`

### `_ensure_tokens_table`

```python
def _ensure_tokens_table() -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`90`

### `_decode_token_field`

```python
def _decode_token_field(value: str | None) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`108`

### `_decrypt_row`

```python
def _decrypt_row(row: Any) -> dict[str, Any] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`119`

### `load_token_row`

```python
def load_token_row(character_name: str) -> dict[str, Any] | None
```

按角色名读取 `esi_tokens` 绑定行。

定义行：`129`

### `load_token_row_by_id`

```python
def load_token_row_by_id(character_id: int) -> dict[str, Any] | None
```

按 character_id 读取 `esi_tokens` 绑定行。

定义行：`141`

### `list_token_rows`

```python
def list_token_rows() -> list[dict[str, Any]]
```

列出全部已绑定角色（按角色名排序）。

定义行：`153`

### `save_token_row`

```python
def save_token_row(character_id: int, character_name: str, refresh_token: str, access_token: str, access_expires_at: str) -> None
```

加密写入或更新 `esi_tokens` 绑定行。

定义行：`164`

### `delete_token_row`

```python
def delete_token_row(character_id: int) -> None
```

删除指定 character_id 的 ESI 令牌绑定。

定义行：`193`

### `_jwt_claims`

```python
def _jwt_claims(access_token: str) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`200`

### `_extract_granted_scopes`

```python
def _extract_granted_scopes(access_token: str) -> set[str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`207`

### `_character_from_claims`

```python
def _character_from_claims(claims: dict[str, Any], fallback_id: int | None, fallback_name: str | None) -> tuple[int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`222`

### `_post_token`

```python
async def _post_token(client: Any, data: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`235`

### `_persist_token_payload`

```python
def _persist_token_payload(payload: dict[str, Any], *, previous_refresh: str | None=None, fallback_id: int | None=None, fallback_name: str | None=None) -> tuple[str, int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`259`

### `_refresh_token`

```python
async def _refresh_token(client: Any, row: dict[str, Any]) -> tuple[str, int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`279`

### `_authorize_via_browser`

```python
async def _authorize_via_browser(client: Any, fallback_name: str | None=None, requested_scopes: Sequence[str] | None=None, cancel_event: threading.Event | None=None, on_stage: Callable[[str], None] | None=None) -> tuple[str, int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`297`

### `_obtain_token`

```python
async def _obtain_token(client: Any, character_name: str | None, *, force_browser: bool=False, allow_browser: bool=True, requested_scopes: Sequence[str] | None=None, cancel_event: threading.Event | None=None, on_stage: Callable[[str], None] | None=None) -> tuple[str, int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`361`

### `get_valid_access_token`

```python
async def get_valid_access_token(character_id: int) -> tuple[str, int, str]
```

按 character_id 静默获取有效 access_token（不弹浏览器）。

定义行：`423`

### `_detect_storage_encryption`

```python
def _detect_storage_encryption(raw_value: str | None) -> str
```

根据密文前缀识别本地令牌加密方式。

定义行：`439`

### `_build_auth_status_row`

```python
def _build_auth_status_row(raw_row: Any) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`451`

### `list_esi_auth_status`

```python
def list_esi_auth_status() -> list[dict[str, Any]]
```

查询全部已绑定 ESI 角色的授权状态、过期倒计时、已授权 scope 与加密方式。

定义行：`499`

### `_load_auth_status_by_id`

```python
def _load_auth_status_by_id(character_id: int) -> dict[str, Any] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`510`

### `_refresh_character_token_async`

```python
async def _refresh_character_token_async(character_id: int) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`521`

### `refresh_character_token`

```python
def refresh_character_token(character_id: int) -> dict[str, Any]
```

同步入口：使用 refresh_token 强制换新 access_token 并落库，返回最新授权状态。

定义行：`552`

### `_revoke_character_auth_async`

```python
async def _revoke_character_auth_async(character_id: int) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`566`

### `revoke_character_auth`

```python
def revoke_character_auth(character_id: int) -> dict[str, Any]
```

同步入口：向 CCP 撤销 refresh_token 并清除本地令牌记录。

定义行：`606`

### `_authorize_character_scopes_async`

```python
async def _authorize_character_scopes_async(*, character_name: str | None=None, scopes: Sequence[str] | None=None, force_browser: bool=True, cancel_event: threading.Event | None=None, on_stage: Callable[[str], None] | None=None) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`620`

### `authorize_character_scopes`

```python
def authorize_character_scopes(*, character_name: str | None=None, scopes: Sequence[str] | None=None, force_browser: bool=True, cancel_event: threading.Event | None=None, on_stage: Callable[[str], None] | None=None) -> dict[str, Any]
```

同步入口：按指定 scope 发起或重新进行浏览器 PKCE 授权，返回最新授权状态。

定义行：`646`
