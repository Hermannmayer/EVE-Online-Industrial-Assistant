# services.esi.esi_oauth_actions

> 源文件 `services/esi/esi_oauth_actions.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

ESI 角色技能/增效体导入、全角色钱包挂单同步及游戏内 UI 交互动作服务。

## 函数

### `_resolve_skill_names`

```python
def _resolve_skill_names(skill_ids: list[int]) -> dict[int, str]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`23`

### `_import_async`

```python
async def _import_async(character_name: str | None, *, force_browser: bool=False, requested_scopes: Sequence[str] | None=None, cancel_event: threading.Event | None=None, on_stage: Callable[[str], None] | None=None, decouple_skills: bool=False) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`35`

### `import_character_esi_payload`

```python
def import_character_esi_payload(character_name: str | None=None, *, force_browser: bool=False, requested_scopes: Sequence[str] | None=None, cancel_event: threading.Event | None=None, on_stage: Callable[[str], None] | None=None, decouple_skills: bool=False) -> dict[str, Any]
```

同步入口：从 ESI 获取单个角色的技能与增效体（有绑定且非强制浏览器则静默刷新）。

定义行：`99`

### `_map_order`

```python
def _map_order(raw: dict[str, Any], char_id: int) -> dict[str, Any]
```

ESI 订单对象映射为 `open_orders` 记录；`is_buy_order` 缺失代表卖单（0）。

定义行：`133`

### `_fill_order_names`

```python
def _fill_order_names(records: list[dict[str, Any]]) -> None
```

用本地 reference.db 批量补齐挂单的 `type_name` 与 NPC 空间站 `location_name`。

定义行：`154`

### `_sync_wallets_and_orders_async`

```python
async def _sync_wallets_and_orders_async(include_corp: bool, progress_cb: Any=None, should_stop: Any=None) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`190`

### `sync_all_characters_wallet_and_orders`

```python
def sync_all_characters_wallet_and_orders(include_corp: bool=True, progress_cb: Any=None, should_stop: Any=None) -> dict[str, Any]
```

同步全部已绑定 ESI 角色的钱包余额（可选含军团钱包）与未结挂单并覆盖落库。

定义行：`313`

### `_open_contract_in_game_async`

```python
async def _open_contract_in_game_async(character_id: int, contract_id: int) -> dict[str, Any]
```

调用 ESI `POST /ui/openwindow/contract/` 远程在游戏客户端弹出指定合同窗口。

定义行：`389`

### `open_contract_in_game`

```python
def open_contract_in_game(character_id: int, contract_id: int) -> dict[str, Any]
```

同步入口：调用 ESI 远程在 EVE 客户端打开指定合同窗口。

定义行：`446`

### `_open_market_in_game_async`

```python
async def _open_market_in_game_async(character_id: int, type_id: int) -> dict[str, Any]
```

调用 ESI `POST /ui/openwindow/marketdetails/` 远程在游戏客户端弹出指定物品市场窗口。

定义行：`451`

### `open_market_in_game`

```python
def open_market_in_game(character_id: int, type_id: int) -> dict[str, Any]
```

同步入口：调用 ESI 远程在 EVE 客户端打开指定物品市场详情窗口。

定义行：`499`

### `_set_autopilot_waypoint_async`

```python
async def _set_autopilot_waypoint_async(character_id: int, destination_id: int, *, add_to_beginning: bool=False, clear_other_waypoints: bool=False) -> dict[str, Any]
```

调用 ESI `POST /ui/autopilot/waypoint/` 远程设置角色自动驾驶航点。

定义行：`504`

### `set_autopilot_waypoint`

```python
def set_autopilot_waypoint(character_id: int, destination_id: int, *, add_to_beginning: bool=False, clear_other_waypoints: bool=False) -> dict[str, Any]
```

同步入口：调用 ESI 远程为 EVE 客户端设置自动驾驶航点。

定义行：`572`

### `_get_character_location_async`

```python
async def _get_character_location_async(character_id: int) -> dict[str, Any]
```

调用 ESI `GET /characters/&#123;character_id&#125;/location/` 获取角色当前所在星系并补全本地名称与安等。

定义行：`590`

### `get_character_location`

```python
def get_character_location(character_id: int) -> dict[str, Any]
```

同步入口：获取角色当前所在星系 ID、名称与安全等级。

定义行：`663`
