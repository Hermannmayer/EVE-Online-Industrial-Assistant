# services.esi.data_sync_runner

> 源文件 `services/esi/data_sync_runner.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

统一数据同步执行器，负责多域调度、合同 ESI 回退与缓存失效广播。

## 函数

### `_resolve_deps`

```python
def _resolve_deps(deps: Any | None) -> Any
```

要求调用方显式注入或由 data_sync_service 传入协调器依赖对象（零反向依赖）。

定义行：`17`

### `_sync_contracts_via_esi`

```python
def _sync_contracts_via_esi(*, emit: Callable[[str], None], should_stop: Callable[[], bool] | None=None) -> dict[str, Any]
```

通过 ESI 公开合同列表 + 优先补齐交换/拍卖物品明细。

定义行：`24`

### `_invalidate_contract_route_cache`

```python
def _invalidate_contract_route_cache() -> None
```

触发已注册的缓存失效回调（解除 services -> api 逆向导入）。

定义行：`78`

### `run_data_sync`

```python
def run_data_sync(domains: list[str] | tuple[str, ...] | None=None, *, force: bool=False, only_enabled: bool=False, region_id: int=10000002, progress_cb: Callable[[str], None] | None=None, price_trigger: Callable[[], Any] | None=None, should_stop: Callable[[], bool] | None=None, _db=None, deps: Any | None=None) -> dict[str, Any]
```

统一执行指定领域的数据同步。

定义行：`85`
