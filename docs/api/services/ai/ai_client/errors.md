# services.ai.ai_client.errors

> 源文件 `services/ai/ai_client/errors.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 客户端错误文案构造与敏感信息脱敏。

## 函数

### `_cancelled_error`

```python
def _cancelled_error() -> AiClientError
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`10`

### `_sanitize_error_detail`

```python
def _sanitize_error_detail(detail: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`16`

### `_http_message`

```python
def _http_message(code: int, detail: str) -> str
```

把 HTTP 状态码翻成人话（用户看不懂 401）。

定义行：`28`
