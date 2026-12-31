# services.ai.ai_client.streaming_openai

> 源文件 `services/ai/ai_client/streaming_openai.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

OpenAI Chat 与 Responses 协议的流式传输。

## 函数

### `_stream_error`

```python
def _stream_error(prefix: str, detail: Any) -> AiClientError
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`22`

## 类

### `class _OpenAIStreamMixin`（继承 `_AiClientBase`）

解析 OpenAI Chat 与 Responses 的流式响应。

定义行：`27`

#### 方法

##### `_post_stream`

```python
def _post_stream(self, url: str, body: bytes, headers: dict[str, str], timeout: float, *, on_delta: Callable[[str, str], Any] | None, cancel_event: threading.Event | None) -> AiResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`30`
##### `_post_stream_responses`

```python
def _post_stream_responses(self, url: str, body: bytes, headers: dict[str, str], timeout: float, *, on_delta: Callable[[str, str], Any] | None, cancel_event: threading.Event | None) -> AiResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`192`
