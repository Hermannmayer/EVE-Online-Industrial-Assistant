# services.infra.update_download

> 源文件 `services/infra/update_download.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

应用更新安装包的后台多线路下载状态管理、下载线程与本地打开逻辑。

## 函数

### `_is_blocked_ip`

```python
def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool
```

判断官方下载场景下 IP 是否应被拦截（默认放行 IPv4/IPv6 Fake-IP）。

定义行：`45`

### `_validate_https_host_and_dns`

```python
def _validate_https_host_and_dns(parsed: urllib.parse.SplitResult) -> tuple[bool, str]
```

校验 HTTPS 语法；有系统代理时跳过本机 DNS 预检，否则核验解析结果非污染地址。

定义行：`50`

### `_is_github_asset_url`

```python
def _is_github_asset_url(url: str) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`84`

### `_parse_mirror_templates`

```python
def _parse_mirror_templates(mirror_spec: str) -> list[str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`88`

### `_apply_mirror_template`

```python
def _apply_mirror_template(template: str, asset_url: str, *, version: str='', filename: str='') -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`92`

### `_resolve_candidate_urls`

```python
def _resolve_candidate_urls(asset_url: str, *, version: str='', filename: str='', mirror_spec: str='') -> list[str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`96`

### `_mirror_label`

```python
def _mirror_label(url: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`106`

### `_validate_download_url`

```python
def _validate_download_url(url: str, *, mirror_prefix: str='', check_dns: bool=True) -> tuple[bool, str]
```

校验更新下载地址白名单与 HTTPS 语法；按需执行本机 DNS 核验。

定义行：`110`

### `get_download_status`

```python
def get_download_status() -> dict[str, Any]
```

返回当前安装包下载任务状态快照。

定义行：`157`

### `_update_dl_state`

```python
def _update_dl_state(**kwargs: Any) -> None
```

线程安全地更新模块级下载状态字段。

定义行：`163`

### `_check_disk_space`

```python
def _check_disk_space(dl_dir: Path, required_bytes: int) -> tuple[bool, str]
```

预检目标下载目录所在磁盘是否有足够空间（含安全冗余）。

定义行：`175`

### `check_local_verified_installer_for_asset`

```python
def check_local_verified_installer_for_asset(asset: dict[str, Any], *, downloads_dir_fn: Any | None=None) -> tuple[bool, Path | None, str]
```

检测 downloads/ 下是否已有与目标资产 SHA-256 完全匹配的安装包；命中时同步置为已完成状态。

定义行：`180`

### `cancel_download`

```python
def cancel_download() -> dict[str, Any]
```

触发取消事件，立即中止当前安装包后台下载并保留 .part 供下次断点续传。

定义行：`227`

### `_download_worker`

```python
def _download_worker(candidate_urls: list[str], target_path: Path, expected_sha256: str, expected_size: int, mirror_spec: str) -> None
```

后台线程按优先级多线路流式下载（支持 Range 断点续传、低速熔断与取消），并校验大小与 SHA-256。

定义行：`244`

### `start_download`

```python
def start_download(url: str | None=None, *, sha256: str | None=None, filename: str | None=None, mirror: str | None=None, version: str | None=None, check_fn: Any | None=None, downloads_dir_fn: Any | None=None) -> dict[str, Any]
```

启动后台线程多线路自动切换下载更新安装包到项目 ``downloads/`` 目录。

定义行：`443`

### `open_installer_or_dir`

```python
def open_installer_or_dir(*, dir_only: bool=False, silent: bool=False, downloads_dir_fn: Any | None=None) -> dict[str, Any]
```

打开已通过 SHA256 校验的安装包或仅打开 ``downloads/`` 目录。

定义行：`640`
