# services.esi.esi_skillqueue

> 源文件 `services/esi/esi_skillqueue.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 角色技能队列拉取与剩余时长格式化服务（自 esi_oauth_resources.py 拆分）。

## 函数

### `_format_remaining_zh`

```python
def _format_remaining_zh(seconds: int) -> str
```

将剩余秒数格式化为可读中文文案。

定义行：`19`

### `_fetch_character_skillqueue_async`

```python
async def _fetch_character_skillqueue_async(character_id: int | None=None, *, resolve_target_fn: Any=None) -> dict[str, Any]
```

异步拉取并解析角色当前技能训练队列。

定义行：`37`

### `fetch_character_skillqueue`

```python
def fetch_character_skillqueue(character_id: int | None=None, *, resolve_target_fn: Any=None) -> dict[str, Any]
```

同步包装：拉取并解析角色当前技能训练队列。

定义行：`181`
