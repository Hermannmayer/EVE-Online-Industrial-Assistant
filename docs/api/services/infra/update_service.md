# services.infra.update_service

> 源文件 `services/infra/update_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

应用更新检测与安装包多镜像自动切换下载服务。

下载状态管理、后台下载线程与本地打开逻辑见 ``update_download``。

## 函数

### `downloads_dir`

```python
def downloads_dir() -> Path
```

返回项目根目录下的 ``downloads/`` 安装包下载目录。

定义行：`119`

### `get_current_version`

```python
def get_current_version() -> str
```

从 ``pyproject.toml`` 解析当前版本号；失败时回退 ``DEFAULT_VERSION``。

定义行：`124`

### `_normalize_version_tuple`

```python
def _normalize_version_tuple(version_str: str) -> tuple[int, ...]
```

把语义化版本字符串转为可比较整数元组（去除前导 v 及预发布后缀）。

定义行：`138`

### `_is_newer_version`

```python
def _is_newer_version(latest: str, current: str) -> bool
```

判断 ``latest`` 是否严格高于 ``current``（预发布版低于同号正式版）。

定义行：`153`

### `_extract_sha256`

```python
def _extract_sha256(digest: Any) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`158`

### `_fetch_json`

```python
def _fetch_json(url: str, *, timeout: float=_REQUEST_TIMEOUT_SECONDS) -> dict[str, Any]
```

发起受限 HTTPS GET 并解析 JSON 对象。

定义行：`165`

### `_pick_preferred_asset`

```python
def _pick_preferred_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None
```

优先挑选 Windows 安装包（``.exe`` / ``.msi``），否则退回首个含 URL 的资产。

定义行：`188`

### `_parse_manifest_payload`

```python
def _parse_manifest_payload(data: dict[str, Any], *, current_version: str, mirror_prefix: str) -> dict[str, Any]
```

解析 SurveyKing 风格 ``update.json`` 清单。

定义行：`203`

### `_parse_github_release_payload`

```python
def _parse_github_release_payload(data: dict[str, Any], *, current_version: str, mirror_prefix: str) -> dict[str, Any]
```

解析 GitHub Releases API ``releases/latest`` 响应。

定义行：`264`

### `_enrich_sha256_from_official_manifest`

```python
def _enrich_sha256_from_official_manifest(result: dict[str, Any]) -> None
```

若首选资产缺少 SHA-256，仅直连官方 Release 的 ``update.json`` 尝试补齐校验值。

定义行：`324`

### `start_download`

```python
def start_download(url: str | None=None, *, sha256: str | None=None, filename: str | None=None, mirror: str | None=None, version: str | None=None) -> dict[str, Any]
```

启动更新安装包后台多线路下载（显式注入 check_for_update 与 downloads_dir）。

定义行：`370`

### `cancel_download`

```python
def cancel_download() -> dict[str, Any]
```

请求取消当前正在进行的安装包后台下载，保留 .part 以便断点续传。

定义行：`390`

### `open_installer_or_dir`

```python
def open_installer_or_dir(*, dir_only: bool=False, silent: bool=False) -> dict[str, Any]
```

打开已校验安装包或所在目录（显式注入 downloads_dir）。

定义行：`395`

### `check_for_update`

```python
def check_for_update(*, force: bool=False, mirror: str | None=None) -> dict[str, Any]
```

双源检测更新（含国内镜像 update.json 兜底），内置 12 小时内存节流缓存。

定义行：`400`
