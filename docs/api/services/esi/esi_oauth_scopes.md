# services.esi.esi_oauth_scopes

> 源文件 `services/esi/esi_oauth_scopes.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI OAuth PKCE 协议常量、Scope 目录、异常类型与时间/权限辅助函数。

## 函数

### `get_active_client_id`

```python
def get_active_client_id() -> str
```

读取当前生效的 CCP OAuth Client ID：优先使用 settings.json 的 esi_client_id，空则回退内置值。

定义行：`292`

### `_utc_now`

```python
def _utc_now() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`306`

### `_utc_after`

```python
def _utc_after(seconds: int) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`310`

### `_still_valid`

```python
def _still_valid(expires_at: str | None) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`314`

### `_extra_scopes`

```python
def _extra_scopes() -> tuple[str, ...]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`321`

### `_resolve_requested_scopes`

```python
def _resolve_requested_scopes(requested_scopes: Sequence[str] | None=None, extra_scopes: tuple[str, ...]=()) -> tuple[str, ...]
```

规范化并去重 OAuth scope；为 None 时默认使用核心只读 scope 加可选扩展。

定义行：`327`

### `_authorize_url`

```python
def _authorize_url(code_challenge: str, state: str, extra_scopes: tuple[str, ...]=(), requested_scopes: Sequence[str] | None=None) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`346`

### `_format_403_error`

```python
def _format_403_error(*, required_scope: str, required_role: str, granted_scopes: set[str], label: str) -> tuple[str, str]
```

区分缺少 OAuth Scope 与缺少游戏内军团角色（Director / Factory Manager）。

定义行：`366`

## 类

### `class _TokenError`（继承 `RuntimeError`）

token 端点返回非 200 时抛出，区分 4xx invalid_grant 与 5xx 瞬时故障。

定义行：`275`

#### 方法

##### `__init__`

```python
def __init__(self, code: str, desc: str, status: int) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`278`

### `class EsiAuthRevoked`（继承 `RuntimeError`）

401：令牌失效或授权已被撤销，需要重新授权。

定义行：`284`

### `class EsiScopeMissing`（继承 `RuntimeError`）

403：令牌有效但缺少所需 scope。

定义行：`288`
