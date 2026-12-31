# services.esi.data_sync_config

> 源文件 `services/esi/data_sync_config.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

数据同步策略配置规范化辅助函数（自 data_sync_service 拆分以严守单文件行数门禁）。

## 函数

### `_clamp_ttl`

```python
def _clamp_ttl(raw: Any, fallback: int) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`15`

### `_sanitize_domain_options`

```python
def _sanitize_domain_options(key: str, raw: Any) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`23`

### `_legacy_sync_patch`

```python
def _legacy_sync_patch(settings: dict[str, Any]) -> tuple[bool | None, dict[str, Any]]
```

从旧版顶层设置字段提取兼容的同步配置补丁。

定义行：`45`
