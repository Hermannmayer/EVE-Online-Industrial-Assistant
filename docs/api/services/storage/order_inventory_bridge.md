# services.storage.order_inventory_bridge

> 源文件 `services/storage/order_inventory_bridge.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

挂单与默认商业机库守恒桥接器：维护成本快照、纯手工商业机库自动扣减/回库与成交利润事件。

## 函数

### `_get_trade_hangar_info`

```python
def _get_trade_hangar_info() -> tuple[int | None, str]
```

返回 ``(default_finished_hangar_id, esi_mode)``，未配置返回 ``(None, 'manual')``。

定义行：`12`

### `_lookup_unit_cost`

```python
def _lookup_unit_cost(hangar_id: int, type_id: int) -> float
```

从指定机库查询 ``type_id`` 的当前加权单位成本，不存在或失败返回 ``0.0``。

定义行：`28`

### `apply_manual_hangar_settlement`

```python
def apply_manual_hangar_settlement(*, is_buy: bool, outcome: str, type_id: int, volume: int, price: float, unit_cost: float=0.0, hangar_id: int | None=None, mode: str | None=None) -> bool
```

纯手工商业机库单笔结算：卖单撤单退回、买单成交入库；ESI 绑定机库跳过手工改库。

定义行：`44`

### `reconcile_orders_with_trade_hangar`

```python
def reconcile_orders_with_trade_hangar(old_orders: Sequence[Mapping[str, Any]], new_orders: Sequence[Mapping[str, Any]], *, char_ids: set[int] | None=None, source: str='esi') -> dict[str, Any]
```

比对新旧挂单，延续/快照 ``unit_cost``，联动纯手工商业机库并产出 ``order_events``。

定义行：`81`
