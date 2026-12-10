# 00 · 总览与给 DeepSeek 的施工铁律

> 本文档是 `EVE-Online-Industrial-Assistant` 从 Python (PySide6/QML) 迁移至 C# (Avalonia 12 + .NET) 分支 `v2-csharp-avalonia`（基线提交 `549aa065`）的**全局施工总纲**。每次让 DeepSeek 开发某个页面或底层模块时，请将本文件与对应编号的专题文档（`01`~`14`）一并发送给它。

---

## 一、迁移核心目标

**逐页界面与业务逻辑与 Python v1 完全一致**，同时保留 C# v2 已经建立的工程红利（六层架构、强类型 `Isk`/`StrongIds`、DPAPI 令牌加密、以及已修复的精炼 100 倍量纲与赫克取价 bug）。

---

## 二、C# 解决方案六层架构与依赖铁律（违反会导致 `Eve.Architecture.Tests` 失败）

1. **`Eve.Kernel`**：仅放基础值类型（`Isk`、`Clock`、`StrongIds`），零外部依赖。
2. **`Eve.Domain`**：纯领域公式、规则、解析器（如 `ManufacturingFormulas`、`RigRules`、`ClipboardImport`、`PlanGantt`）。**严禁**引用 `Microsoft.Data.Sqlite`、HTTP 或 UI 框架。
3. **`Eve.Application`**：只放接口（`I*Command`、`I*Query`、`I*Service`）与 DTO/Record 契约，以及 `AppSettings`。
4. **`Eve.Infrastructure`**：SQLite 读写（`EveDatabase`）、ESI HTTP 客户端、SDE YAML 导入、DPAPI。**只允许**此处写 SQL。
5. **`Eve.Presentation`**：`CommunityToolkit.Mvvm` 的 `ViewModelBase` 子类、`[ObservableProperty]`、`[RelayCommand]`、表格列定义。**严禁**直接引用 `Avalonia.Controls` 或 `Microsoft.Data.Sqlite`。
6. **`Eve.Desktop`**：Avalonia `.axaml` 与 `.axaml.cs`、`AppServices.cs`（DI 容器装配）、`Navigation.cs`。

### 数据库双库隔离原则
- **`sde` / `mkt` 只读/市场库** vs **`user` 用户库**：计划、库存、蓝图、机库配置、关注列表均在 `user` 库。
- **任何写操作必须显式事务**：使用 `EveDatabase` 开启事务，条件 `UPDATE` 抢占状态并检查受影响行数，失败整体回滚。

---

## 三、Avalonia 12 已知坑（直接照做，不要踩坑）

1. **`DataGrid.ContextMenu` 不要写在 XAML 里**：本项目已验证 `<DataGrid.ContextMenu>` 在 XAML 中静默不弹出。必须在 `.axaml.cs` 构造函数中用代码构建 `ContextMenu`，并在 `PointerPressedEvent`（`RoutingStrategies.Tunnel`）中先锁定右键命中的行到 `ViewModel.ContextRow`，再刷新菜单项的 `IsEnabled`/`IsVisible`（参考 `PlanTableView.axaml.cs`）。
2. **`DataGrid` 列排序必须绑定数值属性**：禁止只按格式化字符串列（如 `"1,234.56 ISK"`）排序，必须设置 `SortMemberPath` 指向底层数值属性（`Eve.Architecture.Tests/TableSortingGuardTests.cs` 会检查）。
3. **JSON 快照键名必须 camelCase / 小写**：v1 数据库存的 JSON 快照（如材料扣减快照 `cost_snapshot`）用小写键 `"unit"` / `"total"`，序列化时必须使用 `JsonNamingPolicy.CamelCase`，否则与 v1 数据互通时会静默失效。
4. **金额与数量单位**：所有 ISK 金额使用 `Isk` 或 `decimal`/`double`（与对应 `Query` 契约一致），缺价统一显示 `"—"` 而非 `0`。

---

## 四、文档清单索引

| 文档 | 覆盖范围 | 优先级 |
|------|----------|--------|
| `01-底层P0-机库设施配置与税率改装件.md` | `hangar_industry_config.py` → 机库 CRUD、税率、改装件 | P0 |
| `02-底层P0-全局价格来源与设置持久化.md` | `price_settings` 持久化与蓝图/工业共用 | P0 |
| `03-底层P0-计划执行写路径闭环.md` | 绑蓝图、BPC 消耗、成品入库、拆解、研发 | P0 |
| `04-底层P0-合同物品明细同步与物流跳数路由.md` | `contract_items` 拉取与 `logistics.py` 跳数 | P0 |
| `05-底层P0-角色产线容量-评分引擎与市场建议.md` | `char_capacity`、`scoring_service`、`market_advice` | P0 |
| `06-外壳与导航-收口回v1七页与图标主题系统.md` | 14→7 导航、底部三按钮、图标缓存、AI 浮层 | P1 |
| `07-页面1-物品查询施工单.md` | `QueryPage` 全量对齐 | P1 |
| `08-页面2-估价施工单.md` | `EstimatePage` 全量对齐 | P1 |
| `09-页面3-工业制造施工单.md` | `IndustryPage` + 17 项右键 + 启动助手 | P1 |
| `10-页面4-市场贸易与购物车施工单.md` | `TradePage` + `TradeCartWindow` | P1 |
| `11-页面5-市场监控与大盘施工单.md` | `WatchlistPage` + 779L 详情 + 大盘 | P1 |
| `12-页面6-合同市场施工单.md` | `ContractPage` 三页签 + 13 列明细 | P1 |
| `13-页面7-仓库管理施工单.md` | `StoragePage` 双 Tab + 钱包导入 + 12 项蓝图右键 | P1 |
| `14-弹窗体系-35个缺失弹窗规格清单.md` | 35 个缺失弹窗的输入/输出/复用方案 | P2-P3 |

---

## 五、每次改完必跑的验收命令

```powershell
dotnet build EveMerchant.sln
dotnet test EveMerchant.sln
```
所有 `Eve.Architecture.Tests` 与 `Eve.Domain.Tests` 必须 100% 通过。
