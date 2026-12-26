# services.infra.diagnostic_bundle

> 源文件 `services/infra/diagnostic_bundle.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

排障诊断包导出服务 — 打包脱敏日志、运行环境与脱敏配置，严禁包含用户库或令牌。

## 函数

### `_sanitize_text`

```python
def _sanitize_text(text: str) -> str
```

对文本中的 API Key 与 Bearer 令牌执行正则脱敏。

定义行：`45`

### `_is_sensitive_key`

```python
def _is_sensitive_key(key: str) -> bool
```

判断配置键名是否属于必须抹除的敏感字段。

定义行：`53`

### `_sanitize_settings`

```python
def _sanitize_settings(obj: Any) -> Any
```

递归抹除配置字典中的敏感字段，并对保留字符串做令牌脱敏。

定义行：`61`

### `_collect_recent_logs`

```python
def _collect_recent_logs(target_log_dir: Path) -> list[Path]
```

按修改时间倒序收集最近日志文件，自动跳过数据库与令牌文件。

定义行：`78`

### `export_diagnostic_bundle`

```python
def export_diagnostic_bundle(dest_zip_path: str | os.PathLike[str], *, log_dir: str | os.PathLike[str] | None=None, settings_path: str | os.PathLike[str] | None=None) -> Path
```

导出脱敏排障诊断压缩包（ZIP）。

定义行：`93`
