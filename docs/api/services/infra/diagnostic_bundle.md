# services.infra.diagnostic_bundle

> 源文件 `services/infra/diagnostic_bundle.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

排障诊断包导出服务 — 白名单打包脱敏日志、崩溃记录、四库元数据与脱敏配置，严禁包含用户库或令牌。

## 函数

### `_sanitize_text`

```python
def _sanitize_text(text: str) -> str
```

对文本执行路径、凭据、令牌、JWT 与 EVE ID 脱敏。

定义行：`97`

### `_redact_base_url`

```python
def _redact_base_url(raw_url: Any) -> str
```

仅保留 scheme + hostname（及端口），剥离用户信息、路径与查询参数。

定义行：`105`

### `_detect_secret_storage_mode`

```python
def _detect_secret_storage_mode(raw_secret: Any) -> str
```

识别凭据槽位的存储模式（不返回凭据本体）。

定义行：`120`

### `_sanitize_settings_whitelist`

```python
def _sanitize_settings_whitelist(obj: Any) -> dict[str, Any]
```

按严格白名单提取可共享的配置项，杜绝泄露钱包余额、角色名、Client ID 或内网密钥。

定义行：`131`

### `_is_forbidden_file`

```python
def _is_forbidden_file(entry: Path) -> bool
```

判断文件是否属于严禁进入诊断包的敏感文件。

定义行：`157`

### `_collect_recent_files`

```python
def _collect_recent_files(target_dir: Path, limit: int, *, suffix: str | None='.log') -> list[Path]
```

按修改时间倒序收集最近白名单文件，跳过数据库、令牌与敏感 JSON。

定义行：`169`

### `_read_tail_text`

```python
def _read_tail_text(path: Path, max_bytes: int) -> tuple[str, bool]
```

读取文件尾部最多 max_bytes 字节并返回 (text, truncated)。

定义行：`184`

### `_collect_db_metadata`

```python
def _collect_db_metadata() -> dict[str, dict[str, Any]]
```

以只读 URI 采集四库结构摘要与 user_version；遇锁库记 locked 而不中断导出。

定义行：`199`

### `export_diagnostic_bundle`

```python
def export_diagnostic_bundle(dest_zip_path: str | os.PathLike[str], *, log_dir: str | os.PathLike[str] | None=None, crashes_dir: str | os.PathLike[str] | None=None, settings_path: str | os.PathLike[str] | None=None, mode: str='backend_healthy') -> Path
```

导出白名单脱敏排障诊断压缩包（ZIP，目标体积 ≤ 2 MB）。

定义行：`248`

### `main`

```python
def main(argv: list[str] | None=None) -> int
```

CLI 入口：供 Electron Sidecar 启动失败时独立调用导出脱敏诊断包。

定义行：`347`
