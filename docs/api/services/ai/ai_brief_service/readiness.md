# services.ai.ai_brief_service.readiness

> 源文件 `services/ai/ai_brief_service/readiness.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 研判配置就绪判断与模式标签检测。

## 函数

### `_is_ai_brief_ready`

```python
def _is_ai_brief_ready(config: Any) -> bool
```

判断 AI 研判配置是否就绪（本地免密服务有 base_url，或云端服务有 api_key）。

定义行：`11`

### `_detect_ai_brief_mode_label`

```python
def _detect_ai_brief_mode_label() -> str
```

实时检测当前 AI 研判模式标签。

定义行：`19`
