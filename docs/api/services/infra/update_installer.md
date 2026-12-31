# services.infra.update_installer

> 源文件 `services/infra/update_installer.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

更新安装包本地校验与静默/交互式启动工具（零循环依赖）。

## 函数

### `is_windows`

```python
def is_windows() -> bool
```

判断当前是否运行在 Windows 平台（便于单测精准替身而不污染全局 os.name）。

定义行：`17`

### `open_path`

```python
def open_path(target: Path) -> None
```

使用操作系统默认程序打开文件或目录。

定义行：`22`

### `launch_silent_installer`

```python
def launch_silent_installer(target: Path) -> None
```

在 Windows 下以 Inno Setup 静默升级 + 自动重启参数启动安装包。

定义行：`37`

### `find_verified_local_installer`

```python
def find_verified_local_installer(target_path: Path, expected_sha256: str, expected_size: int) -> tuple[bool, str]
```

核验本地是否已存在大小与 SHA-256 完全匹配的目标安装包。

定义行：`58`

### `open_installer_or_dir_from_state`

```python
def open_installer_or_dir_from_state(state: dict[str, Any], *, dir_only: bool=False, silent: bool=False, downloads_dir_fn: Any | None=None, open_path_fn: Any | None=None, silent_launch_fn: Any | None=None) -> dict[str, Any]
```

根据当前下载状态安全打开已校验安装包或仅打开 ``downloads/`` 目录。

定义行：`79`
