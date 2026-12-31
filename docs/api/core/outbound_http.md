# core.outbound_http

> 源文件 `core/outbound_http.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一出站 HTTP 网关与三级安全策略（官方资产 / 受信任 API / 用户自定义 URL）。

## 函数

### `_effective_ip`

```python
def _effective_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> ipaddress.IPv4Address | ipaddress.IPv6Address
```

将 IPv4-mapped IPv6 地址还原为 IPv4 以便统一网段判定。

定义行：`65`

### `is_fake_ip`

```python
def is_fake_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool
```

判断是否为 Clash/Mihomo/sing-box TUN 常用的 IPv4/IPv6 Fake-IP 网段。

定义行：`73`

### `is_blocked_ip`

```python
def is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_lan: bool=False, allow_loopback: bool=False, allow_fake_ip: bool=True) -> bool
```

按策略判断目标 IP 是否被禁止访问。

定义行：`81`

### `has_system_proxy`

```python
def has_system_proxy() -> bool
```

探测当前进程是否配置了 HTTP/HTTPS/ALL 系统代理。

定义行：`115`

### `is_github_asset_url`

```python
def is_github_asset_url(url: str) -> bool
```

判断 URL 是否为受信任的官方 GitHub 资产 HTTPS 地址。

定义行：`121`

### `validate_https_url_syntax`

```python
def validate_https_url_syntax(parsed: urllib.parse.SplitResult) -> tuple[bool, str]
```

校验 HTTPS URL 语法、禁用凭据、禁用 localhost 及字面量受限 IP。

定义行：`127`

### `_resolve_and_check_dns`

```python
def _resolve_and_check_dns(host: str, port: int, *, resolver: ResolverFn | None=None, allow_fake_ip: bool=True) -> tuple[bool, str]
```

解析域名并校验所有返回地址均未被污染为受限地址。

定义行：`151`

### `_matches_mirror_template`

```python
def _matches_mirror_template(raw_url: str, mirror_templates: Sequence[str]) -> bool
```

判断 URL 是否匹配任一合法镜像模板且内嵌目标为官方 GitHub 资产。

定义行：`177`

### `validate_official_asset_url`

```python
def validate_official_asset_url(url: str, *, mirror_templates: Sequence[str]=(), check_dns: bool=False, resolver: ResolverFn | None=None) -> tuple[bool, str]
```

校验官方签名资产或国内镜像候选 URL。

定义行：`193`

### `_check_user_ip_allowed`

```python
def _check_user_ip_allowed(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_lan: bool, allow_fake_ip: bool=False) -> None
```

按用户自定义 URL 策略校验 IP，拦截时抛出带明确中文原因的 ValueError。

定义行：`224`

### `validate_user_url`

```python
def validate_user_url(url: str, *, allow_lan: bool=False) -> str
```

校验用户提供的 AI/MCP/自定义 URL：放行 https 与本地回环 http，按需放行局域网。

定义行：`242`

### `verify_resolved_host`

```python
def verify_resolved_host(url: str, *, allow_lan: bool=False, resolver: ResolverFn | None=None) -> list[str]
```

为用户自定义 URL 执行 DNS 解析核验并返回已校验 IP 列表以防重绑定。

定义行：`272`

### `build_ssl_context`

```python
def build_ssl_context() -> ssl.SSLContext | None
```

优先使用系统信任库（truststore），缺失时回退标准库默认上下文。

定义行：`316`

### `open_url`

```python
def open_url(req: urllib.request.Request | str, *, policy: OutboundPolicy, timeout: float=15.0, max_retries: int=2, resolver: ResolverFn | None=None) -> Any
```

按三级出站策略打开请求；`TRUSTED_API` 的幂等 GET 支持轻量退避重试。

定义行：`364`

### `open_local_url`

```python
def open_local_url(req: urllib.request.Request | str, *, timeout: float=0.5) -> Any
```

仅允许访问本机回环地址（127.0.0.1/localhost/::1）的探活请求。

定义行：`410`

### `fetch_json`

```python
def fetch_json(url: str, *, policy: OutboundPolicy=OutboundPolicy.TRUSTED_API, timeout: float=15.0, headers: dict[str, str] | None=None, max_bytes: int=_DEFAULT_MAX_JSON_BYTES, resolver: ResolverFn | None=None) -> dict[str, Any]
```

发起受控 JSON GET 请求并解析返回对象。

定义行：`425`

## 类

### `class OutboundPolicy`（继承 `Enum`）

出站网络三级安全策略枚举。

定义行：`57`

### `class _OfficialRedirectHandler`（继承 `urllib.request.HTTPRedirectHandler`）

官方资产下载重定向每跳复验 HTTPS 语法；无系统代理时复验解析非污染地址。

定义行：`328`

#### 方法

##### `__init__`

```python
def __init__(self, *, resolver: ResolverFn | None=None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`331`
##### `redirect_request`

```python
def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`335`
