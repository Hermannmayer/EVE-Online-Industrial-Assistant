# services.ai.ai_client.base

> 源文件 `services/ai/ai_client/base.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AiClient 各能力 mixin 共享的配置与辅助接口声明。

## 类

### `class _AiClientBase`

声明各 mixin 共享的配置与辅助方法签名。

定义行：`12`

#### 方法

##### `protocol`

```python
def protocol(self) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`18`
##### `_require_configured`

```python
def _require_configured(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`21`
##### `_validate_urls`

```python
def _validate_urls(self, url: str) -> dict[tuple[str, int], list[str]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`24`
##### `_http_error`

```python
def _http_error(self, exc: Any) -> AiClientError
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`27`
