# services.market.logistics_routing

> 源文件 `services/market/logistics_routing.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

星门图缓存、基础跳数计算与带权避险 Dijkstra 路由。

## 函数

### `_default_db`

```python
def _default_db()
```

惰性获取 DatabaseManager（经容器）。

定义行：`39`

### `clear_gate_cache`

```python
def clear_gate_cache() -> None
```

清空进程内星门邻接表、安等表、星系名表与跳数缓存。

定义行：`44`

### `_load_gate_graph`

```python
def _load_gate_graph() -> tuple[dict[int, set[int]], dict[int, float]]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`54`

### `compute_jumps`

```python
def compute_jumps(origin_system_id: int, destination_system_id: int, mode: str='shortest', min_security: float | None=None) -> int | None
```

两个星系之间的跳跃数；不可达返回 None。

定义行：`110`

### `get_distance_jumps`

```python
def get_distance_jumps(source: str, destination: str) -> int | None
```

两个**贸易中心**之间的跳跃数（按高安路线 —— 跑货实际会飞的那条）。

定义行：`170`

### `list_trade_hub_distances`

```python
def list_trade_hub_distances() -> list[dict]
```

返回所有贸易中心对的跳跃距离（走高安路线），供 UI 使用。

定义行：`185`

### `get_system_name`

```python
def get_system_name(system_id: int) -> str
```

从常驻内存的星门图缓存返回星系英文名。

定义行：`199`

### `_resolve_route_mode`

```python
def _resolve_route_mode(route_mode: str | None, highsec_only: bool=True) -> str
```

将可选 `route_mode` 与旧版 `highsec_only` 统一归一化为三档之一。

定义行：`206`

### `_dijkstra_targets`

```python
def _dijkstra_targets(src: int, targets: set[int], graph: dict[int, set[int]], security: dict[int, float], *, effective_mode: str, blocked: set[int], whitelist: set[int], shortcut_max_kills: int, gank_kill_threshold: int, kills: dict[int, tuple[int, int]], gank_penalty: float) -> dict[int, dict[str, Any]]
```

从 `src` 执行单次带权 Dijkstra，求解到所有 `targets` 的避险路线与低安/高危星系元数据。

定义行：`216`

### `compute_safe_route`

```python
def compute_safe_route(src_sys: int, dst_sys: int, *, highsec_only: bool=True, avoid_systems: set[int] | None=None, gank_kill_threshold: int=5, kill_map: dict[int, tuple[int, int]] | None=None, gank_penalty: float=50.0, route_mode: str | None=None, safe_whitelist: set[int] | None=None, shortcut_max_kills: int=1) -> dict[str, Any]
```

带权避险 Dijkstra 路由：支持三档路由模式、白名单、手动黑名单与近 1h 高损星系惩罚绕行。

定义行：`366`

### `compute_safe_routes_batch`

```python
def compute_safe_routes_batch(pairs: list[tuple[int, int]] | set[tuple[int, int]], *, highsec_only: bool=True, avoid_systems: set[int] | None=None, gank_kill_threshold: int=5, kill_map: dict[int, tuple[int, int]] | None=None, gank_penalty: float=50.0, route_mode: str | None=None, safe_whitelist: set[int] | None=None, shortcut_max_kills: int=1) -> dict[tuple[int, int], dict[str, Any]]
```

按起点分组批量执行带权避险 Dijkstra，与逐对调用 `compute_safe_route` 结果严格等价。

定义行：`430`
