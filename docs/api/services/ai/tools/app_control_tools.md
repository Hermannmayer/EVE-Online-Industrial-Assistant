# services.ai.tools.app_control_tools

> 源文件 `services/ai/tools/app_control_tools.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 软件闭环操控工具：页面导航、实体高亮、数据同步触发、快递扫描/派单/星系提案与 ESI 游戏内操作。

## 函数

### `_require_confirm_if_needed`

```python
def _require_confirm_if_needed(action_label: str, args: dict[str, Any]) -> dict[str, Any] | None
```

在持久化执行模式为 confirm 时，要求显式 `confirmed=True` 才执行副作用工具。

定义行：`22`

### `_check_esi_rate_limit`

```python
def _check_esi_rate_limit() -> str | None
```

对游戏内 ESI UI 操作做简单限流，避免误触连续弹窗。

定义行：`39`

### `_resolve_authorized_char`

```python
def _resolve_authorized_char(char_name: str='') -> dict[str, Any] | None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`51`

### `_wrap_untrusted`

```python
def _wrap_untrusted(text: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`65`

### `_h_ui_navigate`

```python
def _h_ui_navigate(args: dict[str, Any]) -> dict[str, Any]
```

生成切页动作描述符，由聊天流式路由转为 `ui_action` SSE 事件下发前端。

定义行：`72`

### `_h_ui_select_entity`

```python
def _h_ui_select_entity(args: dict[str, Any]) -> dict[str, Any]
```

生成实体选中/高亮动作描述符，由聊天流式路由转为 `ui_action` SSE 事件。

定义行：`85`

### `_h_sync_trigger`

```python
def _h_sync_trigger(args: dict[str, Any]) -> dict[str, Any]
```

调用 `services.esi.data_sync_service` 触发指定数据域同步。

定义行：`106`

### `_h_courier_scan`

```python
def _h_courier_scan(args: dict[str, Any]) -> dict[str, Any]
```

调用 `services.market.courier_scanner_service` 扫描本地公开快递合同并包裹不可信标题。

定义行：`137`

### `_h_courier_recommend_chains`

```python
def _h_courier_recommend_chains(args: dict[str, Any]) -> dict[str, Any]
```

调用 `courier_scanner_service` + `logistics.recommend_courier_chains` 推荐顺路/智能派单链路。

定义行：`169`

### `_h_courier_manage_systems`

```python
def _h_courier_manage_systems(args: dict[str, Any]) -> dict[str, Any]
```

生成增删快递星系黑/白名单的 `courier_systems_update` 提案。

定义行：`212`

### `_h_esi_set_waypoint`

```python
def _h_esi_set_waypoint(args: dict[str, Any]) -> dict[str, Any]
```

调用 ESI 远程设置自动驾驶航点（含确认门控、限流与未授权引导）。

定义行：`261`

### `_h_esi_open_contract`

```python
def _h_esi_open_contract(args: dict[str, Any]) -> dict[str, Any]
```

调用 ESI 远程在 EVE 客户端打开合同窗口（含确认门控、限流与未授权引导）。

定义行：`292`

### `_h_esi_open_market`

```python
def _h_esi_open_market(args: dict[str, Any]) -> dict[str, Any]
```

调用 ESI 远程在游戏内打开市场详情（当前未实现时给出清晰引导）。

定义行：`318`
