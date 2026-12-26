# services.ai.ai_client.models

> 源文件 `services/ai/ai_client/models.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

多协议 AI 客户端的数据模型、协议常量、工具名编解码与推理模型判定。

## 函数

### `_encode_tool_name`

```python
def _encode_tool_name(name: str) -> str
```

将工具名中的 `.` 转义为 `__`（兼容 OpenAI/Anthropic 仅允许 `[a-zA-Z0-9_-]` 的限制）。

定义行：`12`

### `_decode_tool_name`

```python
def _decode_tool_name(name: str) -> str
```

将模型返回的工具名中的 `__` 还原为 `.`。

定义行：`17`

### `_encode_tool_schemas`

```python
def _encode_tool_schemas(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`22`

### `_encode_messages_tool_names`

```python
def _encode_messages_tool_names(messages: list[dict[str, Any]]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`41`

### `_decode_tool_calls`

```python
def _decode_tool_calls(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`64`

### `is_reasoning_model`

```python
def is_reasoning_model(model: str) -> bool
```

判断模型是否为推理模型（DeepSeek-R1 / OpenAI o1/o3/o4 / QwQ / Thinking 等）。

定义行：`106`

### `_uses_max_completion_tokens`

```python
def _uses_max_completion_tokens(model: str, provider: str) -> bool
```

OpenAI 官方/兼容推理模型（o1/o3/o4/gpt-5）使用 max_completion_tokens。

定义行：`114`

### `_split_inline_think`

```python
def _split_inline_think(text: str) -> tuple[str, str]
```

非流式文本拆分 `<think>...</think>`，返回 `(reasoning, content)`。

定义行：`212`

## 类

### `class AiClientError`（继承 `RuntimeError`）

AI 调用失败。`message` 是给用户看的中文文案。

定义行：`124`

### `class AiUsage`

一次调用的 token 用量。

定义行：`129`

#### 方法

##### `total`

```python
def total(self) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`138`
##### `cost_cny`

```python
def cost_cny(self, price_in: float, price_out: float) -> float
```

按「元 / 百万 token」折算人民币。

定义行：`141`

### `class AiResponse`

一次对话的返回。

定义行：`149`

### `class _ThinkStreamSplitter`

将正文中的 `<think>...</think>` 实时拆分为 reasoning 与 content 双通道。

支持标签跨任意 SSE chunk 边界（如 `<thi` + `nk>`）切分，不丢字不乱序。

定义行：`161`

#### 方法

##### `__init__`

```python
def __init__(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`170`
##### `feed`

```python
def feed(self, chunk: str) -> list[tuple[str, str]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`174`
##### `flush`

```python
def flush(self) -> list[tuple[str, str]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`203`
