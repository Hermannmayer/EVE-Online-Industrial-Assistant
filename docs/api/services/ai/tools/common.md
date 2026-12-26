# services.ai.tools.common

> 源文件 `services/ai/tools/common.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 只读工具公共常量、类型与数据结构。

## 函数

### `param_spec`

```python
def param_spec(kind: str, *, description: str='', **constraints: Any) -> dict[str, Any]
```

构建单个参数的 JSON Schema 描述。

定义行：`56`

### `object_schema`

```python
def object_schema(properties: dict[str, Any], required: Sequence[str]=()) -> dict[str, Any]
```

构建禁额外字段的 JSON Schema object 定义。

定义行：`65`

### `_derive_schema_from_fn`

```python
def _derive_schema_from_fn(fn: Callable[..., Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`75`

### `ai_tool`

```python
def ai_tool(name: str, description: str, *, params: dict[str, Any] | None=None, required: Sequence[str]=(), max_rows: int=80, sources: tuple[str, ...]=()) -> Callable[[Callable[[dict[str, Any]], Any]], Callable[[dict[str, Any]], Any]]
```

装饰器：将函数注册为 AI 只读工具并自动生成或规范化 JSON Schema。

定义行：`93`

### `_as_of`

```python
def _as_of(type_id: int | None=None, region_id: int | None=None) -> str | None
```

价格快照时间 —— 优先按本次查询的 type_id/region_id 精确取，缺省时回退全局最新时间。

定义行：`124`

### `_names`

```python
def _names(type_ids: list[int]) -> dict[int, str]
```

批量取中文名（`ref.item`，空名回落到英文名），按 500 分块避免超出 SQLite 变量上限。

定义行：`149`

## 类

### `class ToolArgumentError`（继承 `ValueError`）

参数不合法（类型错 / 越界 / 枚举外 / 缺必填）。

定义行：`28`

### `class ToolSpec`

一个只读工具的描述。

定义行：`33`
