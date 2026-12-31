# services.storage.hangar_service

> 源文件 `services/storage/hangar_service.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

机库管理数据层 — 机库 CRUD、默认机库解析、工业配置与删除前引用改指。

## 函数

### `_hangar_config_path`

```python
def _hangar_config_path() -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`20`

### `_default_db`

```python
def _default_db() -> DatabaseManager
```

惰性获取 DatabaseManager（经容器，消除模块级单例双轨）。

定义行：`35`

### `get_hangars`

```python
def get_hangars(*, _db: DatabaseManager | None=None) -> list[dict]
```

获取全部机库列表，按 id 升序返回；空库无表时降级返回空列表。

定义行：`40`

### `create_hangar`

```python
def create_hangar(name: str, solar_system_id: int | None=None, *, _db: DatabaseManager | None=None) -> int
```

新建机库，返回新 id；写库失败时记录异常并返回 -1。

定义行：`67`

### `rename_hangar`

```python
def rename_hangar(hangar_id: int, name: str, *, _db: DatabaseManager | None=None) -> bool
```

重命名机库，返回是否命中更新。

定义行：`80`

### `update_hangar_system`

```python
def update_hangar_system(hangar_id: int, solar_system_id: int | None, *, _db: DatabaseManager | None=None) -> bool
```

设置机库所在星系（None 清除）。

定义行：`88`

### `get_hangar_system_id`

```python
def get_hangar_system_id(hangar_id: int | None, *, _db: DatabaseManager | None=None) -> int | None
```

读取机库所在星系的 solar_system_id（无机库/未设置返回 None）。

定义行：`96`

### `get_hangar_name`

```python
def get_hangar_name(hangar_id: int | None, *, _db: DatabaseManager | None=None) -> str
```

读取机库名称（无机库/未设置返回空串）。

定义行：`106`

### `get_default_mat_hangar_and_system`

```python
def get_default_mat_hangar_and_system(*, _db: DatabaseManager | None=None) -> tuple[int | None, int | None]
```

返回 (默认材料机库 id, 其所在星系 id)。settings 未配置/读取失败 → (None, None)。

定义行：`120`

### `get_default_mat_hangar_system_id`

```python
def get_default_mat_hangar_system_id(*, _db: DatabaseManager | None=None) -> int | None
```

从 settings.json 默认材料机库带出星系（无计划上下文的 SCI 依据）。

定义行：`143`

### `get_default_finished_hangar_id`

```python
def get_default_finished_hangar_id() -> int | None
```

返回成品下产线默认入库机库 id：优先 `default_trade_hangar_id`，未配置回退 `default_deposit_hangar_id`。

定义行：`148`

### `update_hangar_config`

```python
def update_hangar_config(hangar_id: int, facility_type: str | None, facility_tax: float | None, rigs: list[int] | None, *, _db: DatabaseManager | None=None) -> bool
```

更新机库工业配置（设施类型/设施税/改件）。rigs 存 JSON 数组。

定义行：`163`

### `get_hangar_config`

```python
def get_hangar_config(hangar_id: int | None, *, _db: DatabaseManager | None=None) -> dict
```

读取机库工业配置 &#123;facility_type, facility_tax, rigs: list[int]&#125;；无机库/未配置返回默认。

定义行：`181`

### `hangar_references`

```python
def hangar_references(hangar_id: int, *, _db: DatabaseManager | None=None) -> list[str]
```

返回引用该机库的位置描述，如 ['默认材料机库', '3 条计划的材料机库']。

定义行：`201`

### `_is_missing_table_error`

```python
def _is_missing_table_error(exc: sqlite3.OperationalError) -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`230`

### `_repoint_default_hangar_settings`

```python
def _repoint_default_hangar_settings(old_id: int, new_id: int) -> int
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`234`

### `repoint_hangar_references`

```python
def repoint_hangar_references(old_id: int, new_id: int, *, _db: DatabaseManager | None=None) -> int
```

把指向 old_id 的引用改指到 new_id，返回改动处数。

定义行：`247`

### `delete_hangar`

```python
def delete_hangar(hangar_id: int, *, repoint_to: int | None=None, _db: DatabaseManager | None=None) -> bool
```

删除机库及其物品（蓝图/物品由 ON DELETE CASCADE 连带删除）。

定义行：`270`

### `normalize_esi_binding`

```python
def normalize_esi_binding(raw: object) -> dict
```

规范化机库 ESI 绑定对象，保证 `mode` 合法且只保留约定字段。

定义行：`324`

### `_binding_source_key`

```python
def _binding_source_key(binding: dict) -> tuple[str, int, int, str] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`353`

### `get_all_hangar_esi_bindings`

```python
def get_all_hangar_esi_bindings() -> dict[str, dict]
```

从 `hangar_config.json` 读取全部机库的 ESI 绑定映射（key 为机库 ID 字符串）。

定义行：`371`

### `get_hangar_esi_binding`

```python
def get_hangar_esi_binding(hangar_id: int | None) -> dict
```

读取指定机库的 ESI 绑定配置；未配置时默认返回 `&#123;"mode": "manual"&#125;`。

定义行：`383`

### `save_hangar_esi_binding`

```python
def save_hangar_esi_binding(hangar_id: int, binding: object) -> dict
```

将指定机库的 ESI 绑定持久化写入 `hangar_config.json`（不改 `user.db` schema）。

定义行：`390`

### `delete_hangar_esi_binding`

```python
def delete_hangar_esi_binding(hangar_id: int) -> None
```

删除指定机库在 `hangar_config.json` 中的 ESI 绑定记录。

定义行：`414`
