# core.time_utils

> 源文件 `core/time_utils.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

通用 UTC 时间解析纯函数（零 IO / 零服务层依赖）。

## 函数

### `parse_iso_utc`

```python
def parse_iso_utc(raw: str | None) -> datetime | None
```

将 ISO-8601 时间串解析为带 UTC 时区的 datetime；无法解析返回 None。

定义行：`8`
