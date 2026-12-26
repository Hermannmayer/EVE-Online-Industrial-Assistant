# services.ai.ai_client.transport

> 源文件 `services/ai/ai_client/transport.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 客户端 HTTP 传输、重定向防护与响应体读取。

## 函数

### `_origin`

```python
def _origin(url: str) -> tuple[str, str, int | None]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`21`

### `_build_ssl_context`

```python
def _build_ssl_context() -> ssl.SSLContext | None
```

优先使用系统信任库（truststore，解决 Windows 代理/企业根证书问题），缺失时回落默认。

定义行：`50`

### `_build_opener`

```python
def _build_opener(*, allow_lan: bool=False) -> urllib.request.OpenerDirector
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`62`

### `_parse_retry_after`

```python
def _parse_retry_after(headers: Any) -> float | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`70`

## 类

### `class _NoCrossOriginRedirectHandler`（继承 `urllib.request.HTTPRedirectHandler`）

禁止自动跟随跨域 HTTP 重定向，且重定向目标仍须通过 Base URL 安全校验。

定义行：`31`

#### 方法

##### `__init__`

```python
def __init__(self, *, allow_lan: bool=False) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`34`
##### `redirect_request`

```python
def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`38`

### `class _TransportMixin`（继承 `_AiClientBase`）

提供 HTTP 请求、错误收敛与响应体上限保护。

定义行：`91`

#### 方法

##### `_post`

```python
def _post(self, url: str, body: bytes, headers: dict[str, str], timeout: float) -> bytes
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`94`
##### `_http_error`

```python
def _http_error(self, exc: urllib.error.HTTPError) -> AiClientError
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`97`
##### `_request`

```python
def _request(self, method: str, url: str, body: bytes | None, headers: dict[str, str], timeout: float) -> bytes
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`110`
