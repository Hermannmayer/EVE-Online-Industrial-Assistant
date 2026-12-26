# services.ai.ai_brief_service.grounding

> 源文件 `services/ai/ai_brief_service/grounding.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 研判卡片的标的校验、预警线填充与方向/风险兜底规则。

## 函数

### `_safe_pos_float`

```python
def _safe_pos_float(val: Any) -> float
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`16`

### `_build_cand_lookup`

```python
def _build_cand_lookup(snapshot: dict[str, Any] | None) -> dict[int, dict[str, Any]]
```

从快照构建 typeId -> 元数据字典（候选池 + 关注 + 持仓 + 产业链 + LP）。

定义行：`26`

### `_normalize_brief_direction`

```python
def _normalize_brief_direction(raw_dir: Any, category: str='') -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`92`

### `_ground_brief_cards`

```python
def _ground_brief_cards(cards: list[dict[str, Any]], snapshot: dict[str, Any] | None=None, prev_cards: list[dict[str, Any]] | None=None) -> list[dict[str, Any]]
```

对研判卡片执行严格后置校验、默认预警线填充与 diffBadge 计算。

定义行：`105`

### `_fmt_brief_price`

```python
def _fmt_brief_price(val: float | None) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`243`

### `_is_bearish_brief_category`

```python
def _is_bearish_brief_category(category: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`256`
