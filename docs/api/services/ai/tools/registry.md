# services.ai.tools.registry

> 源文件 `services/ai/tools/registry.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 只读工具注册表、Schema 校验、统一调用信封、截断器与系统提示词。

## 函数

### `_coerce`

```python
def _coerce(name: str, raw: Any, schema: dict[str, Any]) -> Any
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`96`

### `_validate`

```python
def _validate(spec: ToolSpec, args: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`155`

### `_as_of`

```python
def _as_of(type_id: int | None=None, region_id: int | None=None) -> str | None
```

价格快照时间 —— 优先按本次查询的 type_id/region_id 精确取，缺省时回退全局最新时间。

定义行：`173`

### `_names`

```python
def _names(type_ids: list[int]) -> dict[int, str]
```

批量取中文名（`ref.item`，空名回落到英文名），按 500 分块避免超出 SQLite 变量上限。

定义行：`199`

### `_is_missing_name`

```python
def _is_missing_name(val: Any) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`223`

### `_enrich_item_names`

```python
def _enrich_item_names(data: Any) -> Any
```

递归为工具返回的 type_id / product_type_id / blueprint_type_id 批量补齐当前语言物品名。

定义行：`230`

### `call`

```python
def call(name: str, args: dict[str, Any] | None=None) -> dict[str, Any]
```

按名调用工具，返回统一信封。

定义行：`322`

### `tool_schemas`

```python
def tool_schemas(*, include_mcp: bool=False, include_actions: bool=False) -> list[dict[str, Any]]
```

OpenAI `tools` 数组（function calling 用）。

定义行：`368`

### `tool_names`

```python
def tool_names() -> list[str]
```

白名单（闸门 1：只认注册表里的名字）。

定义行：`401`

### `_truncate_list`

```python
def _truncate_list(envelope: dict[str, Any], items: list[Any], max_chars: int) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`406`

### `truncate_tool_result`

```python
def truncate_tool_result(envelope: dict[str, Any], max_chars: int=8000) -> str
```

将工具信封序列化为不超过 `max_chars` 的合法 JSON；超限时按条目裁剪并标明 `omitted_rows`。

定义行：`435`

### `build_system_prompt`

```python
def build_system_prompt(mode: str='chat', extra: str='') -> str
```

构建共享系统提示词（chat / brief / qa 统一复用核心安全边界与口径）。

定义行：`560`
