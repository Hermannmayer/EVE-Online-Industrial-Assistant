# services.esi.esi_oauth_browser

> 源文件 `services/esi/esi_oauth_browser.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI OAuth PKCE 辅助与本地回环回调 HTTP 服务（自 esi_oauth_tokens.py 拆分）。

## 函数

### `_pkce_pair`

```python
def _pkce_pair() -> tuple[str, str]
```

生成 PKCE verifier 与 SHA-256 S256 challenge。

定义行：`12`

## 类

### `class _CallbackServer`（继承 `HTTPServer`）

一次性接收 ESI OAuth 浏览器回调的本地 HTTP 服务。

定义行：`19`

### `class _CallbackHandler`（继承 `BaseHTTPRequestHandler`）

校验 state 参数并捕获授权码回调的请求处理器。

定义行：`27`

#### 方法

##### `do_GET`

```python
def do_GET(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`33`
##### `log_message`

```python
def log_message(self, *args: object) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`58`
