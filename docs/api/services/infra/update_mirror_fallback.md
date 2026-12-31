# services.infra.update_mirror_fallback

> 源文件 `services/infra/update_mirror_fallback.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

国内镜像 update.json 检测兜底：当直连 GitHub Releases API 超时或限流时自动回退。

## 函数

### `_fetch_and_parse_mirror_manifest`

```python
def _fetch_and_parse_mirror_manifest(cand_url: str, *, current_version: str, mirror_prefix: str, timeout: float, fetch_json_fn: Callable[..., dict[str, Any]] | None, parse_manifest_fn: Callable[..., dict[str, Any]] | None) -> tuple[str, dict[str, Any] | None]
```

拉取并解析单个镜像的 update.json，成功返回 (url, parsed)。

定义行：`21`

### `try_check_via_mirror_manifest`

```python
def try_check_via_mirror_manifest(*, current_version: str, mirror_prefix: str, fetch_json_fn: Callable[..., dict[str, Any]] | None=None, parse_manifest_fn: Callable[..., dict[str, Any]] | None=None) -> dict[str, Any] | None
```

并发竞速拉取内置国内镜像的官方 latest/download/update.json，返回首个成功结果并记录最快镜像。

定义行：`57`

### `safe_urlopen`

```python
def safe_urlopen(req: urllib.request.Request, *, timeout: float) -> Any
```

委托统一出站网关执行带每跳校验与 Fake-IP 放行的安全 urlopen。

定义行：`128`

### `is_newer_version`

```python
def is_newer_version(latest: str, current: str, norm_fn: Any) -> bool
```

SemVer 版本比较：预发布版低于同号正式版。

定义行：`137`
