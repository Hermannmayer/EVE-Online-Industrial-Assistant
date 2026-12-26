# services.ai.ai_brief_service.fallback

> 源文件 `services/ai/ai_brief_service/fallback.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 未配置或调用失败时的确定性本地规则研判兜底。

## 函数

### `_build_fallback_market_brief`

```python
def _build_fallback_market_brief(snap: dict[str, Any], prev_cards: list[dict[str, Any]] | None=None) -> tuple[list[str], list[dict[str, Any]]]
```

未配置 AI 密钥或调用失败时的确定性本地研判（只使用快照里的真实数据）。

定义行：`10`
