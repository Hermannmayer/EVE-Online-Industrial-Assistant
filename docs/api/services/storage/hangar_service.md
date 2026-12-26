# services.storage.hangar_service

> 源文件 `services/storage/hangar_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

机库管理数据层 — 机库 CRUD、默认机库解析、工业配置与删除前引用改指。

## 函数

### `_default_db`

```python
def _default_db() -> DatabaseManager
```

惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。

定义行：`19`

### `get_hangars`

```python
def get_hangars(*, _db: DatabaseManager | None=None) -> list[dict]
```

获取全部机库列表，按 id 升序返回。

定义行：`24`

### `create_hangar`

```python
def create_hangar(name: str, solar_system_id: int | None=None, *, _db: DatabaseManager | None=None) -> int
```

新建机库，返回新 id；写库失败时记录异常并返回 -1。

定义行：`43`

### `rename_hangar`

```python
def rename_hangar(hangar_id: int, name: str, *, _db: DatabaseManager | None=None) -> bool
```

重命名机库，返回是否命中更新。

定义行：`56`

### `update_hangar_system`

```python
def update_hangar_system(hangar_id: int, solar_system_id: int | None, *, _db: DatabaseManager | None=None) -> bool
```

设置机库所在星系（None 清除）。

定义行：`64`

### `get_hangar_system_id`

```python
def get_hangar_system_id(hangar_id: int | None, *, _db: DatabaseManager | None=None) -> int | None
```

读取机库所在星系的 solar_system_id（无机库/未设置返回 None）。

定义行：`72`

### `get_hangar_name`

```python
def get_hangar_name(hangar_id: int | None, *, _db: DatabaseManager | None=None) -> str
```

读取机库名称（无机库/未设置返回空串）。

定义行：`82`

### `get_default_mat_hangar_and_system`

```python
def get_default_mat_hangar_and_system(*, _db: DatabaseManager | None=None) -> tuple[int | None, int | None]
```

返回 (默认材料机库 id, 其所在星系 id)。settings 未配置/读取失败 → (None, None)。

定义行：`96`

### `get_default_mat_hangar_system_id`

```python
def get_default_mat_hangar_system_id(*, _db: DatabaseManager | None=None) -> int | None
```

从 settings.json 默认材料机库带出星系（无计划上下文的 SCI 依据）。

定义行：`119`

### `update_hangar_config`

```python
def update_hangar_config(hangar_id: int, facility_type: str | None, facility_tax: float | None, rigs: list[int] | None, *, _db: DatabaseManager | None=None) -> bool
```

更新机库工业配置（设施类型/设施税/改件）。rigs 存 JSON 数组。

定义行：`124`

### `get_hangar_config`

```python
def get_hangar_config(hangar_id: int | None, *, _db: DatabaseManager | None=None) -> dict
```

读取机库工业配置 &#123;facility_type, facility_tax, rigs: list[int]&#125;；无机库/未配置返回默认。

定义行：`142`

### `hangar_references`

```python
def hangar_references(hangar_id: int, *, _db: DatabaseManager | None=None) -> list[str]
```

返回引用该机库的位置描述，如 ['默认材料机库', '3 条计划的材料机库']。

定义行：`162`

### `repoint_hangar_references`

```python
def repoint_hangar_references(old_id: int, new_id: int, *, _db: DatabaseManager | None=None) -> int
```

把指向 old_id 的引用改指到 new_id，返回改动处数。

定义行：`191`

### `delete_hangar`

```python
def delete_hangar(hangar_id: int, *, repoint_to: int | None=None, _db: DatabaseManager | None=None) -> bool
```

删除机库及其物品（蓝图/物品由 ON DELETE CASCADE 连带删除）。

定义行：`223`
