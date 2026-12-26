# services.infra.user_settings

> 源文件 `services/infra/user_settings.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

用户设置集中读写 — settings.json。

现有各调用方（TopToolbar 等）各自 json 读改写同一文件，本模块提供集中读写，
不强迁既有调用方；新增的默认机库设置等统一走这里。

## 函数

### `normalize_language`

```python
def normalize_language(value: object) -> str
```

把任意设置值归一为受支持的语言代码；缺失或白名单外回落 zh-CN。

定义行：`29`

### `get_language`

```python
def get_language() -> str
```

读取界面/物品显示名语言（settings.language，缺失或非法回落 zh-CN）。

定义行：`35`

### `_migrate_settings`

```python
def _migrate_settings(data: dict) -> dict
```

惰性升级 settings 结构：版本 < CURRENT 时逐级迁移并落盘。

定义行：`40`

### `_read_raw`

```python
def _read_raw() -> dict | None
```

读原始 JSON：文件不存在 → &#123;&#125;；存在但读不出来（损坏/被占用）→ None。

定义行：`57`

### `_backup_corrupt`

```python
def _backup_corrupt() -> None
```

settings.json 读不出来时先另存现场，再让调用方重建。

定义行：`71`

### `load_settings`

```python
def load_settings() -> dict
```

读取 settings.json，文件不存在或损坏时返回 &#123;&#125;；结构过期时先升级再返回。

定义行：`82`

### `_write_all`

```python
def _write_all(data: dict) -> None
```

全量写盘（含删除键），通过临时文件 + fsync + os.replace 原子替换。

定义行：`93`

### `save_settings`

```python
def save_settings(data: dict) -> None
```

read-modify-write：把传入键合并进现有 settings.json（保留其它键）。

定义行：`99`

### `get_default_hangar_id`

```python
def get_default_hangar_id(key: str) -> int | None
```

读取默认机库设置（default_*_hangar_id 键）。

定义行：`114`

### `set_default_hangar_id`

```python
def set_default_hangar_id(key: str, hangar_id: int | None) -> None
```

写默认机库设置；None 时删除该键（对齐 TopToolbar -1 pop 语义）。

定义行：`120`

### `_price_setting_defaults`

```python
def _price_setting_defaults() -> dict
```

价格设置的默认值（hub 取贸易中心列表首项）。

定义行：`143`

### `get_price_settings`

```python
def get_price_settings() -> dict
```

价格来源设置 &#123;mat_hub, mat_price_type, mat_mult, prod_hub, prod_price_type, prod_mult&#125;。

定义行：`158`

### `get_material_price_mult`

```python
def get_material_price_mult() -> float
```

材料价格调整系数（默认 1.0）。

定义行：`171`

### `set_material_price_mult`

```python
def set_material_price_mult(value: float) -> None
```

写回材料价格调整系数（读-改-写，只动 price_settings.mat_mult，保留其它键）。

定义行：`185`

### `get_material_price_overrides`

```python
def get_material_price_overrides() -> dict[int, str]
```

读取单品采购定价方向覆写 `&#123;type_id: 'buy'|'sell'&#125;`。

定义行：`197`

### `set_material_price_override`

```python
def set_material_price_override(type_id: int, order_type: str | None) -> dict[int, str]
```

写入或清除单品采购定价方向覆写；传入 None/''/'auto' 时恢复分级默认。

定义行：`214`

### `get_min_make_save_pct`

```python
def get_min_make_save_pct() -> float
```

读取自制推荐的最小省钱率门槛（百分比，默认 5.0，范围 0.0~50.0）。

定义行：`231`

### `set_min_make_save_pct`

```python
def set_min_make_save_pct(value: float) -> float
```

写入自制推荐的最小省钱率门槛（百分比，自动钳制在 0.0~50.0）。

定义行：`241`

### `get_min_make_save_isk`

```python
def get_min_make_save_isk() -> float
```

读取自制推荐的最小绝对省钱额门槛（ISK，默认 5,000,000）。

定义行：`255`

### `set_min_make_save_isk`

```python
def set_min_make_save_isk(value: float) -> float
```

写入自制推荐的最小绝对省钱额门槛（ISK，范围 0~1e9）。

定义行：`265`

### `resolve_char_buy_broker_pct`

```python
def resolve_char_buy_broker_pct(hub: str='Jita') -> tuple[float, str]
```

按首个角色的技能与市场声望计算买单中介费率(%)，返回 (费率, 来源名)。

定义行：`273`

### `get_buy_order_broker_info`

```python
def get_buy_order_broker_info(hub: str='Jita') -> tuple[float, str, bool]
```

返回挂买单中介费率详情：(生效费率%, 来源角色名或'手动设定', 是否手动覆盖)。

定义行：`293`

### `get_buy_order_broker_pct`

```python
def get_buy_order_broker_pct(hub: str='Jita') -> float
```

读取挂买单评估时计入的中介费率（未手动设定时自动按角色技能与声望计算）。

定义行：`305`

### `set_buy_order_broker_pct`

```python
def set_buy_order_broker_pct(value: float | None) -> float | None
```

写入或清除挂买单中介费率（传入 None 恢复自动读取角色技能）。

定义行：`310`

### `get_min_buy_net_save_pct`

```python
def get_min_buy_net_save_pct() -> float
```

读取挂买单的最低净省钱率门槛（百分比，默认 2.0，范围 0.0~50.0）。

定义行：`322`

### `set_min_buy_net_save_pct`

```python
def set_min_buy_net_save_pct(value: float) -> float
```

写入挂买单最低净省钱率门槛（百分比，自动钳制在 0.0~50.0）。

定义行：`332`

### `get_min_buy_net_save_isk`

```python
def get_min_buy_net_save_isk() -> float
```

读取挂买单的单品最低净省钱额门槛（ISK，默认 5,000,000）。

定义行：`340`

### `set_min_buy_net_save_isk`

```python
def set_min_buy_net_save_isk(value: float) -> float
```

写入挂买单单品最低净省钱额门槛（ISK，范围 0~1e9）。

定义行：`350`

### `get_manual_decision_plan_ids`

```python
def get_manual_decision_plan_ids() -> set[int]
```

读取用户已手动配置过拆解方案的母项计划 ID 集合（全表一键最优时跳过）。

定义行：`361`

### `set_plan_manual_decision`

```python
def set_plan_manual_decision(plan_id: int, is_manual: bool) -> set[int]
```

标记或解除某条母项计划的手动拆解锁定。

定义行：`377`

### `get_target_child_hours`

```python
def get_target_child_hours() -> float
```

读取拆解子项自动拆分并行的目标单线工期（小时，默认 24.0，0 表示不自动拆）。

定义行：`395`

### `set_target_child_hours`

```python
def set_target_child_hours(value: float) -> float
```

写入拆解子项自动拆分并行的目标单线工期（小时，0~720）。

定义行：`405`

### `get_bp_reuse_strategy`

```python
def get_bp_reuse_strategy() -> str
```

读取蓝图复用与排线策略（slot_saver / speed / clear_scraps，默认 slot_saver）。

定义行：`418`

### `set_bp_reuse_strategy`

```python
def set_bp_reuse_strategy(value: str) -> str
```

持久化蓝图复用与排线策略。

定义行：`424`

### `get_ignore_tiny_scraps`

```python
def get_ignore_tiny_scraps() -> bool
```

读取是否默认跳过极小残图避免白占角色槽位（默认 True）。

定义行：`434`

### `set_ignore_tiny_scraps`

```python
def set_ignore_tiny_scraps(value: bool) -> bool
```

持久化是否默认跳过极小残图开关。

定义行：`440`

### `get_include_corp_wallet`

```python
def get_include_corp_wallet() -> bool
```

ESI 同步是否合计军团钱包（默认 False）。settings.json 可手改，只认真值。

定义行：`453`

### `set_include_corp_wallet`

```python
def set_include_corp_wallet(value: bool) -> None
```

写回「含军团钱包」开关（读-改-写，保留其它键）。

定义行：`458`

### `get_esi_orders_synced_at`

```python
def get_esi_orders_synced_at() -> str
```

上次 ESI 同步挂单的时刻；从没同步过返回空串（空串不挡任何导入）。

定义行：`468`

### `set_esi_orders_synced_at`

```python
def set_esi_orders_synced_at(value: str) -> None
```

记下 ESI 同步挂单的时刻（读-改-写，保留其它键）。

定义行：`477`

### `get_backup_enabled`

```python
def get_backup_enabled() -> bool
```

是否每天自动备份用户数据。**默认开**：这是保护性功能，默认关掉就没人受益。

定义行：`495`

### `set_backup_enabled`

```python
def set_backup_enabled(value: bool) -> None
```

写回「每天自动备份」开关（读-改-写，保留其它键）。

定义行：`501`

### `get_backup_keep`

```python
def get_backup_keep() -> int
```

最大保留备份份数。非数值 / 不在白名单 → 回落 ``BACKUP_KEEP_DEFAULT``。

定义行：`506`

### `set_backup_keep`

```python
def set_backup_keep(value: int) -> None
```

写回保留份数；不在白名单内按默认值落盘（UI 只给白名单选项，这里兜住手改）。

定义行：`515`

### `get_last_backup_date`

```python
def get_last_backup_date() -> str
```

上次自动备份的日期（``YYYY-MM-DD``）；从没备过返回空串。

定义行：`521`

### `set_last_backup_date`

```python
def set_last_backup_date(value: str) -> None
```

记下本次自动备份的日期（读-改-写，保留其它键）。

定义行：`530`
