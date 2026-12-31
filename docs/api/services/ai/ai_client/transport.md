# services.ai.ai_client.transport

> 源文件 `services/ai/ai_client/transport.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 客户端 HTTP 传输、重定向防护、IP 固定防重绑定与响应体读取。

## 函数

### `_origin`

```python
def _origin(url: str) -> tuple[str, str, int | None]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`23`

### `_connect_pinned_socket`

```python
def _connect_pinned_socket(ips: list[str], port: int, timeout: Any, source_address: tuple[str, int] | None) -> socket.socket
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`33`

### `_build_ssl_context`

```python
def _build_ssl_context() -> ssl.SSLContext | None
```

委托统一出站网关构建系统信任库 SSL 上下文。

定义行：`148`

### `_build_opener`

```python
def _build_opener(*, allow_lan: bool=False, pinned_ips: dict[tuple[str, int], list[str]] | None=None) -> urllib.request.OpenerDirector
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`153`

### `_parse_retry_after`

```python
def _parse_retry_after(headers: Any) -> float | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`166`

## 类

### `class _PinnedHTTPConnection`（继承 `http.client.HTTPConnection`）

连接已通过 SSRF 校验的固定 IP，同时保留原始 Host 头。

定义行：`45`

#### 方法

##### `__init__`

```python
def __init__(self, host: str, *args: Any, pinned_ips: dict[tuple[str, int], list[str]] | None=None, **kwargs: Any) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`48`
##### `connect`

```python
def connect(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`54`

### `class _PinnedHTTPSConnection`（继承 `http.client.HTTPSConnection`）

连接已通过 SSRF 校验的固定 IP，并保持原始主机名用于 TLS SNI 与证书校验。

定义行：`65`

#### 方法

##### `__init__`

```python
def __init__(self, host: str, *args: Any, pinned_ips: dict[tuple[str, int], list[str]] | None=None, **kwargs: Any) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`68`
##### `connect`

```python
def connect(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`74`

### `class _PinnedHTTPHandler`（继承 `urllib.request.HTTPHandler`）

::: warning ⚠️ 待补 docstring
此类暂无 docstring，欢迎补充。
:::

定义行：`91`

#### 方法

##### `__init__`

```python
def __init__(self, *, pinned_ips: dict[tuple[str, int], list[str]]) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`92`
##### `http_open`

```python
def http_open(self, req: urllib.request.Request) -> http.client.HTTPResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`96`

### `class _PinnedHTTPSHandler`（继承 `urllib.request.HTTPSHandler`）

::: warning ⚠️ 待补 docstring
此类暂无 docstring，欢迎补充。
:::

定义行：`105`

#### 方法

##### `__init__`

```python
def __init__(self, *, context: ssl.SSLContext | None=None, pinned_ips: dict[tuple[str, int], list[str]]) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`106`
##### `https_open`

```python
def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`111`

### `class _NoCrossOriginRedirectHandler`（继承 `urllib.request.HTTPRedirectHandler`）

禁止自动跟随跨域 HTTP 重定向，且重定向目标仍须通过 Base URL 与 DNS 解析安全校验。

定义行：`120`

#### 方法

##### `__init__`

```python
def __init__(self, *, allow_lan: bool=False, pinned_ips: dict[tuple[str, int], list[str]] | None=None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`123`
##### `redirect_request`

```python
def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`128`

### `class _TransportMixin`（继承 `_AiClientBase`）

提供 HTTP 请求、错误收敛与响应体上限保护。

定义行：`187`

#### 方法

##### `_post`

```python
def _post(self, url: str, body: bytes, headers: dict[str, str], timeout: float) -> bytes
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`190`
##### `_http_error`

```python
def _http_error(self, exc: urllib.error.HTTPError) -> AiClientError
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`193`
##### `_request`

```python
def _request(self, method: str, url: str, body: bytes | None, headers: dict[str, str], timeout: float) -> bytes
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`206`
