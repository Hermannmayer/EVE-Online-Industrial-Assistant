# services.infra.update_common

> 源文件 `services/infra/update_common.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

应用更新检测与下载模块的共享常量、路径与纯工具函数（消除 update_* 间循环导入）。

## 函数

### `record_preferred_mirror`

```python
def record_preferred_mirror(url: str) -> None
```

记录最近一次成功完成检测或下载的镜像主机名，后续自动置顶优先使用。

定义行：`38`

### `get_preferred_mirror`

```python
def get_preferred_mirror() -> str
```

返回当前记忆的最快镜像主机名；无记录时返回空串。

定义行：`48`

### `clear_preferred_mirror`

```python
def clear_preferred_mirror(host: str | None=None) -> None
```

清空优先镜像记忆；传入 host 时仅在匹配当前记忆时清空。

定义行：`54`

### `prioritize_candidate_urls`

```python
def prioritize_candidate_urls(urls: list[str]) -> list[str]
```

若记忆了优先镜像主机名且在候选列表中命中，将其移至首位并保持其余顺序不变。

定义行：`63`

### `downloads_dir`

```python
def downloads_dir() -> Path
```

返回项目根目录下的 ``downloads/`` 安装包下载目录。

定义行：`81`

### `extract_sha256`

```python
def extract_sha256(digest: Any) -> str
```

提取并规范化 64 位小写 SHA-256 摘要，无效返回空串。

定义行：`86`

### `parse_mirror_templates`

```python
def parse_mirror_templates(mirror_spec: str, default_mirrors: tuple[str, ...]=DEFAULT_DOWNLOAD_MIRRORS) -> list[str]
```

解析用户自定义镜像与内置默认镜像列表为去重后的 HTTPS 模板列表。

定义行：`94`

### `apply_mirror_template`

```python
def apply_mirror_template(template: str, asset_url: str, *, version: str='', filename: str='') -> str
```

将资产 URL、版本号与文件名代入镜像模板。

定义行：`121`

### `resolve_candidate_urls`

```python
def resolve_candidate_urls(asset_url: str, *, version: str='', filename: str='', mirror_spec: str='') -> list[str]
```

展开官方 GitHub 资产对应的多镜像候选 URL 列表（末尾保留直连兜底）。

定义行：`127`

### `mirror_label`

```python
def mirror_label(url: str) -> str
```

返回供界面与日志展示的简洁线路名称。

定义行：`152`

### `compute_file_sha256`

```python
def compute_file_sha256(path: Path) -> str
```

流式计算本地文件 SHA-256（小写十六进制）。

定义行：`167`

### `safe_installer_name`

```python
def safe_installer_name(raw_name: str, fallback_url: str) -> str
```

规范化安装包文件名，防止路径穿越并限定扩展名白名单。

定义行：`179`

### `parse_content_range_total`

```python
def parse_content_range_total(header_val: str | None) -> int
```

从 Content-Range 响应头（如 'bytes 100-199/500'）解析总字节数。

定义行：`188`

### `cleanup_stale_installers`

```python
def cleanup_stale_installers(dl_dir: Path, *, keep_names: set[str]) -> int
```

清理 downloads/ 下历史版本的旧安装包及残留 .part 文件，仅匹配官方前缀。

定义行：`197`

### `check_disk_space`

```python
def check_disk_space(dl_dir: Path, required_bytes: int, *, safety_margin_bytes: int=DISK_SAFETY_MARGIN_BYTES) -> tuple[bool, str]
```

预检目标下载目录所在磁盘是否有足够空间（含安全冗余）。

定义行：`219`
