# services.ai.tools.registry

> 源文件 `services/ai/tools/registry.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 只读工具注册表、Schema 校验、统一调用信封、截断器与系统提示词。

## 函数

### `_obj`

```python
def _obj(properties: dict[str, Any], required: list[str] | None=None) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`78`

### `_coerce`

```python
def _coerce(name: str, raw: Any, schema: dict[str, Any]) -> Any
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`715`

### `_validate`

```python
def _validate(spec: ToolSpec, args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`774`

### `_as_of`

```python
def _as_of(type_id: int | None=None, region_id: int | None=None) -> str | None
```

价格快照时间 —— 优先按本次查询的 type_id/region_id 精确取，缺省时回退全局最新时间。

定义行：`792`

### `_names`

```python
def _names(type_ids: list[int]) -> dict[int, str]
```

批量取中文名（`ref.item`，空名回落到英文名），按 500 分块避免超出 SQLite 变量上限。

定义行：`818`

### `call`

```python
def call(name: str, args: dict[str, Any] | None=None) -> dict[str, Any]
```

按名调用工具，返回统一信封。

定义行：`842`

### `tool_schemas`

```python
def tool_schemas(*, include_mcp: bool=False) -> list[dict[str, Any]]
```

OpenAI `tools` 数组（function calling 用）。

定义行：`887`

### `tool_names`

```python
def tool_names() -> list[str]
```

白名单（闸门 1：只认注册表里的名字）。

定义行：`917`

### `_truncate_list`

```python
def _truncate_list(envelope: dict[str, Any], items: list[Any], max_chars: int) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`922`

### `truncate_tool_result`

```python
def truncate_tool_result(envelope: dict[str, Any], max_chars: int=8000) -> str
```

将工具信封序列化为不超过 `max_chars` 的合法 JSON；超限时按条目裁剪并标明 `omitted_rows`。

定义行：`951`

### `build_system_prompt`

```python
def build_system_prompt(mode: str='chat', extra: str='') -> str
```

构建共享系统提示词（chat / brief / qa 统一复用核心安全边界与口径）。

定义行：`1075`
