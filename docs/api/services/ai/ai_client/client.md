# services.ai.ai_client.client

> 源文件 `services/ai/ai_client/client.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AiClient 主类：协议分派、公开接口与重试编排。

## 函数

### `_sleep_backoff`

```python
def _sleep_backoff(attempt: int, retry_after: float | None, cancel_event: threading.Event | None) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`23`

## 类

### `class AiClient`（继承 `_PayloadMixin, _TransportMixin, _OpenAIStreamMixin, _NativeStreamMixin, _ParsingMixin`）

多协议 AI 客户端（OpenAI Chat / Responses / Anthropic Messages / Ollama Native）。

定义行：`34`

#### 方法

##### `__init__`

```python
def __init__(self, config: AiConfig) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`37`
##### `protocol`

```python
def protocol(self) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`41`
##### `_require_configured`

```python
def _require_configured(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`44`
##### `_validate_urls`

```python
def _validate_urls(self, url: str) -> dict[tuple[str, int], list[str]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`50`
##### `_auth_headers`

```python
def _auth_headers(self) -> dict[str, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`69`
##### `_endpoint_url`

```python
def _endpoint_url(self) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`83`
##### `chat`

```python
def chat(self, messages: list[dict[str, Any]], *, tools: list[dict[str, Any]] | None=None, tool_choice: str | None=None, response_format: dict[str, Any] | None=None, timeout: float | None=None, max_tokens: int | None=None) -> AiResponse
```

发一次非流式对话。失败抛 `AiClientError`（消息已是中文）。

定义行：`96`
##### `chat_stream`

```python
def chat_stream(self, messages: list[dict[str, Any]], *, tools: list[dict[str, Any]] | None=None, tool_choice: str | None=None, response_format: dict[str, Any] | None=None, timeout: float | None=None, max_tokens: int | None=None, on_delta: Callable[[str, str], Any] | None=None, cancel_event: threading.Event | None=None) -> AiResponse
```

流式对话（SSE / NDJSON）。`on_delta(kind, text)` 实时回调 `reasoning` / `content` 增量。

定义行：`170`
##### `test_connection`

```python
def test_connection(self) -> tuple[bool, str]
```

配置页的「测试连接」。**不抛异常**，返回 (是否成功, 文案)。

定义行：`264`
##### `_extract_model_context_length`

```python
def _extract_model_context_length(row: dict[str, Any]) -> int
```

从 `/models` 单条元数据中探测上下文窗口（兼容 OpenRouter / vLLM / LM Studio / Gemini / 通用网关）。

定义行：`278`
##### `list_models_with_meta`

```python
def list_models_with_meta(self, timeout: float=20.0) -> tuple[list[str], dict[str, int]]
```

拉服务商支持的模型 id 及其元数据上报的上下文窗口映射 `&#123;model_id: context_window&#125;`。

定义行：`298`
##### `list_models`

```python
def list_models(self, timeout: float=20.0) -> list[str]
```

拉服务商支持的模型 id。支持 OpenAI `/models`、Anthropic `/models` 与 Ollama `/api/tags`。

定义行：`340`
