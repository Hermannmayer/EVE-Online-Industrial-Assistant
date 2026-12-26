# services.ai.ai_client.payloads

> 源文件 `services/ai/ai_client/payloads.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

各 AI 协议请求 payload 的构造。

## 函数

### `_data_uri_to_anthropic_image`

```python
def _data_uri_to_anthropic_image(url: str) -> dict[str, Any] | None
```

将 `data:image/png;base64,...` 转为 Anthropic image block。

定义行：`20`

## 类

### `class _PayloadMixin`（继承 `_AiClientBase`）

为各协议请求构造 JSON payload。

定义行：`36`

#### 方法

##### `_build_payload`

```python
def _build_payload(self, messages: list[dict[str, Any]], *, tools: list[dict[str, Any]] | None=None, tool_choice: str | None=None, response_format: dict[str, Any] | None=None, stream: bool=False, include_stream_usage: bool=True, max_tokens: int | None=None) -> bytes
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`39`
##### `_build_responses_payload`

```python
def _build_responses_payload(self, messages: list[dict[str, Any]], *, tools: list[dict[str, Any]] | None=None, tool_choice: str | None=None, stream: bool=False, max_tokens: int | None=None) -> bytes
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`76`
##### `_build_anthropic_payload`

```python
def _build_anthropic_payload(self, messages: list[dict[str, Any]], *, tools: list[dict[str, Any]] | None=None, stream: bool=False, max_tokens: int | None=None) -> bytes
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`165`
##### `_build_ollama_payload`

```python
def _build_ollama_payload(self, messages: list[dict[str, Any]], *, tools: list[dict[str, Any]] | None=None, stream: bool=False, max_tokens: int | None=None) -> bytes
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`261`
