# services.importers.sde_constants

> 源文件 `services/importers/sde_constants.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

SDE zip 缓存共享工具 — 下载/缓存/加载 SDE 的 YAML 数据文件

被 getitems.py、geticon.py、getimplantdata.py、sde_loader.py 等模块共用。

## 函数

### `cache_path`

```python
def cache_path(name: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`109`

### `load_yaml`

```python
def load_yaml(name: str) -> dict
```

从本地缓存加载 SDE YAML 文件（CSafeLoader 加速；≥1MB 走磁盘 pickle 缓存；进程内二次缓存）

定义行：`124`

### `_json_cache_path`

```python
def _json_cache_path(name: str) -> str
```

YAML 解析结果的磁盘 JSON 缓存路径（name.yaml → name.json）

定义行：`146`

### `_restore_int_keys`

```python
def _restore_int_keys(obj: object) -> object
```

将 JSON 反序列化后的纯整数字符串键还原为 int。

定义行：`151`

### `_load_yaml_from_disk`

```python
def _load_yaml_from_disk(name: str, path: str) -> dict
```

解析 YAML，优先命中磁盘 JSON 缓存（缓存不可用/损坏时静默回退正常解析）

定义行：`170`

### `load_yaml_async`

```python
async def load_yaml_async(name: str) -> dict
```

异步加载 SDE YAML：首次大文件（typeIDs.yaml 148MB 约 29s）在
to_thread 中解析，不阻塞事件循环；二次命中进程内缓存（瞬时）。

定义行：`207`

### `clear_yaml_cache`

```python
def clear_yaml_cache() -> None
```

释放 YAML 解析缓存（初始化完成后调用，释放 typeIDs.yaml 等大文件内存）

定义行：`225`

### `reset_async_locks`

```python
def reset_async_locks() -> None
```

重置按文件名隔离的 asyncio.Lock（_load_locks）。

定义行：`231`
