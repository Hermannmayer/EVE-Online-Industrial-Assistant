# services.ai.ai_brief_service.json_parsing

> 源文件 `services/ai/ai_brief_service/json_parsing.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 研判回复的 JSON 提取、截断修复与结构化校验。

## 函数

### `_try_decode_json_dict`

```python
def _try_decode_json_dict(candidate: str) -> dict[str, Any] | None
```

尝试将候选文本解析为 JSON dict（兼容尾逗号等常见 LLM 轻微格式偏差）。

定义行：`14`

### `_extract_brief_dict`

```python
def _extract_brief_dict(text: str) -> dict[str, Any] | None
```

从可能包含思考标签、Markdown 代码块或前后说明的回复中提取目标 JSON 对象。

定义行：`30`

### `_repair_truncated_json`

```python
def _repair_truncated_json(raw: str) -> dict[str, Any] | None
```

尝试修复因 max_tokens 截断而未闭合的 JSON 对象，保留已完整生成的 summary / cards。

定义行：`114`

### `_parse_llm_brief_json`

```python
def _parse_llm_brief_json(raw_text: str, snapshot: dict[str, Any] | None=None, prev_cards: list[dict[str, Any]] | None=None) -> tuple[list[str], list[dict[str, Any]]] | None
```

从 LLM 回复中提取严格 JSON `&#123;summary: [...], cards: [...]&#125;` 并执行后置校验。

定义行：`167`
