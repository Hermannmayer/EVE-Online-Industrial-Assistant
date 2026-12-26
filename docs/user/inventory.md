# 库存管理

库存管理提供机库定义、物品 CRUD、蓝图管理和加权平均成本计算。

## 数据模型

库存数据存储在 `user.db` 中（`services/inventory_manager.py`）：

### 机库（hangars）

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | INTEGER PK | 自增主键 |
| `name` | TEXT UNIQUE | 机库名称 |
| `notes` | TEXT | 备注 |

**默认机库**：矿仓、组件仓、产品仓、通用仓库

### 库存物品（inventory_items）

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | INTEGER PK | 自增主键 |
| `hangar_id` | INTEGER FK | 所属机库 |
| `type_id` | INTEGER | 物品 ID |
| `quantity` | INTEGER | 数量 |
| `cost_price` | REAL | 加权平均成本价 |
| `created_at` | TEXT | 入库时间 |

唯一索引：`(hangar_id, type_id)` — 同一机库同物品只有一条记录。

### 蓝图（user_blueprints）

| 字段 | 类型 | 说明 |
|------|------|------|
| `id` | INTEGER PK | 自增主键 |
| `hangar_id` | INTEGER FK | 所属机库 |
| `blueprint_type_id` | INTEGER | 蓝图物品 ID |
| `is_bpo` | INTEGER | 1=BPO（原件），0=BPC（拷贝件） |
| `me_level` | INTEGER | 材料效率等级（0-10） |
| `te_level` | INTEGER | 技术效率等级（0-20） |
| `runs` | INTEGER | 剩余可运行次数（BPC） |
| `quantity` | INTEGER | 数量 |
| `notes` | TEXT | 备注 |

## 蓝图成本（T2/T3）

蓝图管理表末列「蓝图成本」显示 `user_blueprints.cost_per_run`（ISK/流程）：

- 只有 **T2/T3 蓝图拷贝**显示数值；T1、T3 原图、未填写显示 `—`；
- 右键「修改蓝图每流程成本」可手填；
- 工具栏「批量填充 T2/T3 蓝图成本」按发明期望单流程成本批量写入（多选时同值合并一次写库）；
- 制造计划绑定该 BPC 时，制造利润会计入这笔蓝图成本。

> 发明完成产出的 T2/T3 BPC 会自动记录期望单流程成本；存量 BPC 需要手动批量填充一次。

## 加权平均成本

当多次入库同一物品时，成本按加权平均计算：

```
新均价 = (旧数量 × 旧均价 + 新数量 × 新单价) / (旧数量 + 新数量)
```

这个成本用于制造计划的「个人利润率」计算，确保利润评估反映你的实际持有成本。

## 库存界面

仓库页已迁到 QML（原 `ui_pyside6/views/inventory/` 目录随迁移整体移除），现在 `ui_qml/` 下：

| 文件 | 功能 |
|------|------|
| `ui_qml/qml/pages/StoragePage.qml` | 仓库管理页（机库管理 / 蓝图管理 两个 Tab） |
| `ui_qml/bridge/inventory_bridge.py` | QML ↔ 既有服务 / worker 的通道（含多选与对话框编排） |
| `ui_qml/models/inventory_qml_models.py` | QML 表适配（机库物品 9 列 / 蓝图 14 列，末列为「蓝图成本」） |
| `ui_qml/models/inventory_helpers.py` | 公共表模型与常量（`InvTableModel` / `BlueprintTableModel`） |
| `ui_qml/workers/blueprint_import_worker.py` | 蓝图剪贴板批量导入 Worker |

### 排序

两张表都支持点表头排序（再点同列反向，`▲`/`▼` 画在表头）。

**排序状态归模型所有，刷新后照旧生效** —— 加入制造规划、改蓝图等级/流程数、移库、
切机库、重新过滤等操作换掉整份行数据后，表格仍按当前列与方向排，不会悄悄跳回原始顺序
（`set_rows` 里补 `reapply_sort()`）。换列时从升序开始，与 `QTableView` 的手感一致。

## API 参考

详见 [`services/storage/inventory_manager.py`](/api/services/storage/inventory_manager)。
