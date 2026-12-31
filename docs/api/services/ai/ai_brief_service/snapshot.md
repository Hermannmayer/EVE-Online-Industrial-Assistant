# services.ai.ai_brief_service.snapshot

> 源文件 `services/ai/ai_brief_service/snapshot.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 简报本地市场快照采集与 60 秒 TTL 缓存。

## 函数

### `_collect_market_brief_snapshot`

```python
def _collect_market_brief_snapshot(scope: str='all') -> dict[str, Any]
```

收集用于 AI 投资研判的有界只读本地快照（按 scope 差异化注入，绝不联网，60s TTL 缓存）。

定义行：`24`
