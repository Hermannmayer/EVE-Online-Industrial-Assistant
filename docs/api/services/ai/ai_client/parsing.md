# services.ai.ai_client.parsing

> 源文件 `services/ai/ai_client/parsing.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 客户端非流式响应解析与用量字段解析。

## 函数

### `_int_or_zero`

```python
def _int_or_zero(value: Any) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`12`

### `_parse_usage_openai`

```python
def _parse_usage_openai(u: Any) -> AiUsage
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`19`

## 类

### `class _ParsingMixin`（继承 `_AiClientBase`）

解析各协议的非流式响应。

定义行：`36`

#### 方法

##### `_parse`

```python
def _parse(self, raw: bytes) -> AiResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`39`
##### `_parse_responses`

```python
def _parse_responses(self, raw: bytes) -> AiResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`71`
##### `_parse_anthropic`

```python
def _parse_anthropic(self, raw: bytes) -> AiResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`127`
##### `_parse_ollama`

```python
def _parse_ollama(self, raw: bytes) -> AiResponse
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`176`
