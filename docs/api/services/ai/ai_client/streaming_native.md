# services.ai.ai_client.streaming_native

> 源文件 `services/ai/ai_client/streaming_native.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

Anthropic Messages 与 Ollama Native 协议的流式传输。

## 函数

### `_stream_error`

```python
def _stream_error(prefix: str, detail: Any) -> AiClientError
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`20`

## 类

### `class _NativeStreamMixin`（继承 `_AiClientBase`）

解析 Anthropic Messages 与 Ollama Native 的流式响应。

定义行：`25`

#### 方法

##### `_post_stream_anthropic`

```python
def _post_stream_anthropic(self, url: str, body: bytes, headers: dict[str, str], timeout: float, *, on_delta: Callable[[str, str], Any] | None, cancel_event: threading.Event | None) -> AiResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`28`
##### `_post_stream_ollama`

```python
def _post_stream_ollama(self, url: str, body: bytes, headers: dict[str, str], timeout: float, *, on_delta: Callable[[str, str], Any] | None, cancel_event: threading.Event | None) -> AiResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`164`
