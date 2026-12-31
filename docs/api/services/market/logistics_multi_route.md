# services.market.logistics_multi_route

> 源文件 `services/market/logistics_multi_route.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

多单快递 Pickup & Delivery 约束 TSP 路径规划器。

## 函数

### `plan_multi_courier_route`

```python
def plan_multi_courier_route(start_system_id: int, contracts: list[dict[str, Any]], *, ship_capacity_m3: float, max_collateral_isk: float, route_opts: dict[str, Any] | None=None, timeout_ms: float=50.0) -> dict[str, Any]
```

多单快递 Pickup & Delivery 约束 TSP 求解器（先装后卸 + 动态舱容/抵押上限）。

定义行：`9`
