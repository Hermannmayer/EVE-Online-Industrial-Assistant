# services.ai.ai_chat_store

> 源文件 `services/ai/ai_chat_store.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

多会话对话历史、按日用量归档与提案幂等记录（存 `data/ai_chat_history.json`）。

线程安全：全部读写经模块级可重入锁序列化；原子写盘 + 带时间戳损坏备份。
向后兼容：顶层 `messages` 与 `usage` 始终与当前活跃会话/当日用量保持同步。

## 函数

### `history_path`

```python
def history_path() -> str
```

历史文件绝对路径（测试用 `EVE_ASSISTANT_APP_ROOT` 隔离）。

定义行：`53`

### `_now_iso`

```python
def _now_iso() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`58`

### `_new_session`

```python
def _new_session(title: str='新对话', messages: list[dict[str, Any]] | None=None) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`62`

### `_empty_usage`

```python
def _empty_usage(day: str='') -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`73`

### `_empty`

```python
def _empty() -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`85`

### `_backup_corrupt`

```python
def _backup_corrupt(path: str) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`97`

### `_normalize_data`

```python
def _normalize_data(data: Any) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`105`

### `_read`

```python
def _read() -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`150`

### `_write`

```python
def _write(data: dict[str, Any]) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`162`

### `_active_session`

```python
def _active_session(data: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`170`

### `_sanitize_for_disk`

```python
def _sanitize_for_disk(message: dict[str, Any]) -> dict[str, Any]
```

落盘前剔除 base64 图片字段，避免历史文件膨胀。

定义行：`179`

### `_auto_title_from_text`

```python
def _auto_title_from_text(text: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`188`

### `active_session_id`

```python
def active_session_id() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`198`

### `list_sessions`

```python
def list_sessions() -> list[dict[str, Any]]
```

返回全部会话摘要（按最近更新时间降序）。

定义行：`203`

### `create_session`

```python
def create_session(title: str='新对话') -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`225`

### `switch_session`

```python
def switch_session(session_id: str) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`237`

### `rename_session`

```python
def rename_session(session_id: str, title: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`249`

### `delete_session`

```python
def delete_session(session_id: str) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`264`

### `search_sessions`

```python
def search_sessions(query: str) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`279`

### `export_session_markdown`

```python
def export_session_markdown(session_id: str='') -> str
```

将指定（或当前活跃）会话导出为可分享的 Markdown 文本。

定义行：`303`

### `load_messages`

```python
def load_messages() -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`330`

### `append_message`

```python
def append_message(message: dict[str, Any]) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`336`

### `truncate_from`

```python
def truncate_from(index: int) -> list[dict[str, Any]]
```

截断当前会话从 `index`（含）往后的消息，用于重新生成或编辑分叉。

定义行：`351`

### `clear`

```python
def clear() -> None
```

清空当前活跃会话的历史（保留用量统计与其它会话）。

定义行：`364`

### `is_proposal_applied`

```python
def is_proposal_applied(proposal_id: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`378`

### `mark_proposal_applied`

```python
def mark_proposal_applied(proposal_id: str) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`386`

### `unmark_proposal_applied`

```python
def unmark_proposal_applied(proposal_id: str) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`398`

### `_rollover`

```python
def _rollover(usage: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`412`

### `record_usage`

```python
def record_usage(*, prompt_tokens: int, completion_tokens: int, cost_cny: float, cached_tokens: int=0, reasoning_tokens: int=0) -> None
```

记一次调用的用量并按自然日归档到 `usage_history`。

定义行：`421`

### `usage_today`

```python
def usage_today() -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`450`

### `usage_recent_days`

```python
def usage_recent_days(days: int=7) -> list[dict[str, Any]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`455`

### `_format_usage_text`

```python
def _format_usage_text(usage: dict[str, Any]) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`469`

### `usage_text`

```python
def usage_text() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`477`

### `usage_text_fast`

```python
def usage_text_fast() -> str
```

带 (path, mtime_ns, size, date) 缓存的今日用量文本，避免打开设置时重复反序列化全部会话。

定义行：`482`
