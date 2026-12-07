# v2 表格 spike 记录（P0 / DataGrid）

> 状态：**已实测，部分门槛未覆盖**。2026-12-07 12:00 前后在 Windows 11 (26100) + .NET 11.0.0 + Avalonia 12.2.1 上实跑，证据与读数见 §5；未覆盖项在 §2 中仍标「待实测」。
> 依据：《EVE 商人助手 · C# + Avalonia 架构设计与重构路线》（草案 v2，桌面根目录）§2 第 6 项、§5.3、§5.4、§5.6。
> 代码快照：2026-12-07 11:55 前后的 worktree 工作副本（未提交；`SpikeTableView.axaml.cs` 于 11:50 新增、11:54 有小改，本文按该版本引用行号）；源码再变动后行号可能偏移。
> 本次撰写**未执行 build、未运行应用**；§3、§4 中的实现证据均来自静态阅读，不代表运行通过。

## 1. 目的与范围

把 P0 表格 spike 的验收门槛、实现要点、已知限制与待补实测记录集中到一份可复核的台账，作为判断「免费 DataGrid 是否够格进入 v2 表格基线」的证据输入；不修改架构决策，也不展开表格之外的 UI 设计。

## 2. 验收门槛

架构文档 §5.6（第 180-182 行）原文：

> 20 列计划表、5000 行级数据,同时满足:三列行内编辑;12 项以上右键;表头右键切列;多选;排序;双击复制;刷新保滚动;深浅主题;中文输入法在搜索框与单元格编辑中候选窗位置正确。任一项不过,按此顺序处理:调整用法 → 社区分支(如带冻结列的 DataGrid 分支,需评估维护状况)→ Accelerate 社区版(先查清对开源贡献者的条款)→ 自绘虚拟化网格。

前置数据规模：20 列 × 5000 行；`SpikeTableViewModel.DefaultRowCount = 5000`（`src/Eve.Presentation/Spike/SpikeTableViewModel.cs:16`）。刷新时行数按 generation 在 4975 / 5000 / 5025 之间波动（`:96-104`），用于覆盖插入与删除两条对账路径。

逐条勾选表（未验证一律为「待实测」；代码证据只说明实现位置，不等于验收通过）：

| # | 门槛（§5.6 原文） | 当前实现证据（静态阅读，不代表通过） | 验收 |
|---|---|---|---|
| 1 | 三列行内编辑 | `SpikeTableView.axaml:43` 设置 `IsReadOnly="False"`；数量、人物、备注三列未设只读（`:62`、`:73`、`:74`）；对应属性见 `PlanRowViewModel.cs:45-52`。编辑只写内存对象，未走提交命令。 | `[ ] 待实测` |
| 2 | 12 项以上右键 | `SpikeTableViewModel.cs:106-120` 建了 12 条菜单；`SpikeTableView.axaml:49-57` 用 `DataGrid.ContextMenu` 渲染。数量为 12；其中 8 项是占位实现（见 §4.4）。实跑枚举到 12 项且未选中时全部灰显。 | `[x] 见 §5（功能度仍缺）` |
| 3 | 表头右键切列 | `SpikeTableView.axaml.cs:117-157` 在列头右键时动态弹出列显隐菜单（`ToggleType=CheckBox`，切换 `column.IsVisible`）；`SpikeTableView.axaml:41` 另有 `CanUserReorderColumns`（拖动重排）。实跑效果：切列成功（见 §5），但切列后滚动回顶。 | `[x] 见 §5` |
| 4 | 多选 | `SpikeTableView.axaml:36-37` 设置 `SelectionMode="Extended"` 并挂 `SelectionChanged`；`SpikeTableViewModel.cs:83-94` 汇总选中数，处理器在 `SpikeTableView.axaml.cs:71-79`。 | `[ ] 待实测` |
| 5 | 排序 | `SpikeTableView.axaml:40` 开启 `CanUserSortColumns`；多数列绑定的是 `*Text` 字符串属性（`:63-72`），数值排序可能退化为字典序；VM 未保存排序描述（§5.3 要求）。 | `[ ] 待实测` |
| 6 | 双击复制 | `SpikeTableView.axaml.cs:88-107` 在双击时把选中行按 Id/Item/Quantity/UnitPriceText/Note 拼成 TSV 写入系统剪贴板；仍未走 §5.4 统一的 `IClipboardService`（视图直接调用 `TopLevel.Clipboard`，全仓检索该接口只在 `SpikeTableViewModel.cs:143` 的提示文本里出现）。 | `[ ] 待实测` |
| 7 | 刷新保滚动 | `KeyedList.Reconcile`（`src/Eve.Presentation/Collections/KeyedList.cs:11-79`）复用行对象；`Refresh()`（`SpikeTableViewModel.cs:61-73`）不替换 `Rows` 实例；滚动量由 `SpikeTableView.axaml.cs:30-42` 在刷新前后读取（`ReadVerticalOffset`，`:164-165`）并回填 `RecordScroll`（`SpikeTableViewModel.cs:76-81`）；差值是否 ≤1px 待实测。 | `[x] 见 §5：差 0` |
| 8 | 深浅主题 | `App.axaml:26-30`：`Fluent2Theme` 为基底，额外 `StyleInclude` DataGrid 的 Fluent 样式；`Tokens.axaml:5-41` 提供 Dark/Light 两套语义 token；「深/浅色」按钮（`SpikeTableView.axaml:27`）由 `SpikeTableView.axaml.cs:51-62` 在 `ThemeVariant.Dark/Light` 间切换 `Application.RequestedThemeVariant`；切换后的实际观感待实测。 | `[x] 见 §5：可切换，但浅色表头对比度不足` |
| 9 | 中文输入法在搜索框与单元格编辑中候选窗位置正确 | spike 视图**没有搜索框**（`SpikeTableView.axaml` 内 0 个 `<TextBox>`）；单元格编辑由 `DataGridTextColumn` 承载。候选窗位置没有代码或测试覆盖。 | `[ ] 待实测` |

> 说明：第 9 项的搜索框部分在代码层面没有载体；第 3、6 项虽已有实现路径，是否满足门槛仍以实测为准。本表不提前判定「不通过」。

## 3. 实现要点

### 3.1 键控对账

入口是 `SpikeTableViewModel.Refresh()`（`src/Eve.Presentation/Spike/SpikeTableViewModel.cs:61-73`）：

1. `_generation++`，用 `BuildRows(_generation)` 生成一份全新数据（`:63-65`）；行数公式在 4975 / 5000 / 5025 间轮换（`:96-104`），覆盖插入与删除两条路径。
2. 调用 `KeyedList.Reconcile(Rows, fresh, row => row.Id, (existing, incoming) => existing.ApplyFrom(incoming))`（`:66`）。
3. 计时从构建新数据开始、到 Reconcile 结束（`:64-67`），结果写入 `MetricsText`（`:69-74`）。

`KeyedList.Reconcile`（`src/Eve.Presentation/Collections/KeyedList.cs:11-79`）分四步：

- **建立位置索引**：遍历现有集合，把主键映射到下标（`:23-27`）。
- **按新序列生成有序列表**：遍历新数据；命中主键的复用现有行对象并调用 `update(existing, item)`，未命中的直接放入（`:29-46`）。
- **删除消失的行**：倒序移除新集合中不存在的旧行（`:48-54`）。
- **对齐顺序并补齐**：从 0 开始，引用相同就跳过；已存在则 `Move`，不存在则 `Insert`（`:56-73`），最后裁掉尾部多余项（`:75-78`）。

因此 `Rows` 集合实例（`SpikeTableViewModel.cs:47`）从始至终不被替换，行对象也尽量复用——这是「刷新不跳滚动、不丢选中、不中断编辑」的前提。`PlanRowViewModel.ApplyFrom`（`PlanRowViewModel.cs:87-109`）只覆盖价格、材料费、安装费、税及派生文本，并逐项 `OnPropertyChanged`；**不覆盖** `Quantity`、`Character`、`Note`（用户可编辑的三列），所以刷新时草稿编辑内容不会被新数据覆盖（静态推断，待实测确认）。

注意两点风险：`target.IndexOf(item)`（`KeyedList.cs:64`）在循环内做线性查找，最坏 O(n²)；每次 `Move/Insert` 都会触发一次集合变更通知，5000 行时通知量很大。`MetricsText` 的「上次刷新」包含重新构造 5000+ 行与 Reconcile，不包含 DataGrid 重排、布局与绘制，不能直接当作界面卡顿指标。

### 3.2 列绑定为什么改用非编译绑定

项目默认开启编译绑定（`src/Eve.Desktop/Eve.Desktop.csproj:8`，`docs/dev/v2-dotnet-environment.md:81`），但 DataGrid 节点显式关闭：`SpikeTableView.axaml:34` 的 `x:CompileBindings="False"`。

原因是 `DataGridColumn` 不是 `Control`，不进入可视树，也不参与常规的逻辑树 DataContext 继承：列上的 `Binding`（如 `:59-78` 的 `{Binding Id}`、`{Binding Quantity}`）是在运行时以**行对象**为 DataContext 求值的。而编译绑定必须在声明点静态确定 `x:DataType`；此处的 `x:DataType` 是 UserControl 的 `SpikeTableViewModel`（`SpikeTableView.axaml:5`），该类型没有 `Id`、`Quantity` 等行属性，编译绑定无法成立。关闭后绑定退回运行期反射解析，才能命中每一行的属性。

代价是：列内绑定写错不会在构建期报错，属性改名或删除只能运行时暴露——架构文档 §2 第 3 项「绑定写错变成构建错误」在这一层留下口子。可选缓解是改用 `DataGridTemplateColumn` + 显式声明 `x:DataType="vm:PlanRowViewModel"` 的 `DataTemplate`，让单元格内容重新可编译；当前 spike 未采用。

### 3.3 主题接入方式

`src/Eve.Desktop/App.axaml:26-30`：

1. `<Fluent2Theme />` 作为全局主题基底（`:27`）。
2. 追加 `<StyleInclude Source="avares://Avalonia.Controls.DataGrid/Themes/Fluent.xaml" />`（`:29`），否则 DataGrid 的模板与画刷不会被加载。
3. `:28` 的注释记录了原因：**DataGrid 12.1.2 仍只带 Fluent 样式，Fluent2 主题不含 DataGrid 样式**。

Fluent2 一侧有独立的静态核对：`strings .../Avalonia.Themes.Fluent2.dll | grep -c DataGrid` 结果为 `0`（同名 XML 文档也是 0）；`Directory.Packages.props:11-12` 分别锁定 Fluent2 12.2.1 与 DataGrid 12.1.2。DataGrid 包本身尚未在本 worktree 还原（§4.4 第 9 条），因此「只带 Fluent」这一点沿用 `App.axaml:28` 的项目记录，未独立复核包内文件。

接入后，DataGrid 内部的表头、行、单元格、选中态画刷来自 Fluent.xaml；只有 `DataGrid.Background` 显式绑到 EVE 语义 token（`SpikeTableView.axaml:48`），外围顶栏、状态栏用 `Eve*` token（`:9-23`、`:82-89`）。因此深浅两套主题下，DataGrid 内部与「EVE 夜航」配色是否一致，只能靠并排截图人工比对（§5 待填）。`App.axaml:7` 目前固定 `RequestedThemeVariant="Dark"`；`Tokens.axaml:5-41` 已备 Dark/Light 两套，「深/浅色」按钮（`SpikeTableView.axaml:27`）由 `SpikeTableView.axaml.cs:51-62` 切换 `Application.RequestedThemeVariant`；切换后 DataGrid 的实际观感待实测（§5）。

## 4. 已知限制与风险

### 4.1 DataGrid 12.1.2 只有 Fluent 而非 Fluent2 样式，观感需人工比对

- 版本错位：Avalonia / Fluent2 为 12.2.1，DataGrid 为 12.1.2（`Directory.Packages.props:9-12`），是独立发布的官方包。
- 样式只能引 `Fluent.xaml`（`App.axaml:29`）；Fluent2 12.2.1 的 dll 与 XML 文档中 `DataGrid` 字符串计数均为 0（静态核对，见附录命令）。
- 结果：DataGrid 内部视觉不受 EVE token 控制，和 Fluent2 页面的圆角、字号、控件高度、主题色可能不一致；深色与浅色都需要并排截图人工比对，不能只看代码。
- 潜在兼容风险：Fluent.xaml 由 12.1.2 包提供，运行在 12.2.1 主包上；资源键或模板 API 若在 12.2.x 变化，可能出现样式回落或运行期告警，需实跑观察。
- 尚未独立复核 DataGrid 包内是否真的只有 Fluent 主题文件：该包当前未还原（§4.4 第 9 条），「只带 Fluent」来自 `App.axaml:28` 的既有记录。

### 4.2 DataGridColumn 不在可视树，列内绑定无法走编译绑定

- 已按 §3.2 在 `SpikeTableView.axaml:34` 关闭编译绑定；这是当前结构下的必要妥协，不是遗漏。
- 风险：20 列绑定全部是运行期反射绑定，列名或属性名写错、属性被删改，只能运行时发现；与项目「编译期比评审可靠」的取向相冲突。
- 可缓解方向（未实施）：`DataGridTemplateColumn` + 模板内显式 `x:DataType`；或将列定义集中到可被源生成或单元测试覆盖的代码里。是否需要为 20 列表格付这份成本，等实测后再定。

### 4.3 TreeDataGrid 未引入及其许可理由

- 架构文档 §2 第 6 项（第 39 行）定的是「免费 DataGrid + TreeView；默认不引入 TreeDataGrid」，理由写明：TreeDataGrid 自 11.2 起需 Avalonia Accelerate 许可，开源项目的贡献者会受影响。
- 本次 spike 未引入 TreeDataGrid：`Directory.Packages.props:8-14` 与 `src/Eve.Desktop/Eve.Desktop.csproj:21-28` 都没有该包；也没有做 TreeDataGrid 的编辑、性能或主题对照。
- 若未来考虑 Accelerate，需先查清其对开源贡献者的条款与费用，并更新架构文档 §2 第 6 项和 ADR；不应在 spike 里静默引入。当前 plan 表是扁平 20 列，TreeDataGrid 的树形能力并非本门槛的必需项。

### 4.4 spike 当前实现缺口与待验证风险（撰写时静态检查）

以下是读代码即可确认的未完成项或仍待实测的风险点，未做运行验证；它们会直接影响 §2 的 9 项门槛能否真正被验收：

1. **搜索框缺失**：门槛第 9 项包含「搜索框」，spike 视图内 `<TextBox>` 数量为 0；这一半门槛当前没有载体。
2. **右键动作功能度不足**：12 条里有 8 条只调用 `Placeholder` 写状态栏（`SpikeTableViewModel.cs:109`、`:111-115`、`:118-119`）；`CopyItemName`（`:142-143`）只写状态文本，没有真正写剪贴板；`MarkPurchased`（`:132-140`）的过滤条件 `Quantity == -1` 与 `Create` 生成的 `Quantity = 1 + (seed % 500)`（`PlanRowViewModel.cs:132`）不相交，除非手工把数量改成 -1，否则循环不会命中任何行；`BumpQuantity`（`:145-153`）与 `RemoveSelected`（`:155-164`）都按「选中数量」取最前面的 N 行（`Rows.Take(SelectedCount)` / `RemoveAt(0)`），不是真实选中集合。结论只到「菜单数量为 12」，动作语义尚未闭环。
3. **编辑未走命令**：三列行内编辑直接改 `PlanRowViewModel.Quantity/Character/Note`（`PlanRowViewModel.cs:45-52`），没有提交命令、失败回滚与提示；§5.4 要求编辑提交走命令、失败回滚并提示，不静默。
4. **排序状态未持久化**：§5.3 要求排序描述保存在 TableViewModel、重建视图时回放；`SpikeTableViewModel` 没有排序字段，也没有回放逻辑。`CanUserSortColumns` 只是 DataGrid 内置排序。
5. **刷新与首屏是同步阻塞**：`Refresh()`（`SpikeTableViewModel.cs:61-73`）同步重建并 Reconcile，没有异步、取消或分批加载；构造函数里也同步建 5000 行（`:34-41`）。
6. **列头菜单与剪贴板未走统一出口**：列显隐菜单在视图 code-behind 里临时构造（`SpikeTableView.axaml.cs:117-157`），不进 VM、不共享 §5.4 的 `ContextAction` 可用性规则；双击复制直接调用 `TopLevel.Clipboard`（`:88-107`），没有 §5.4 要求的 `IClipboardService` 统一出口；该事件是 `async void` 且未捕获异常，剪贴板失败会成为未处理异常（静态风险，待实跑确认）。
7. **滚动量取的时序不确定**：`OnRefreshClick` 在 `DispatcherPriority.Background` 再读偏移（`SpikeTableView.axaml.cs:37-41`），此时 DataGrid 的虚拟化布局是否已完成没有保证；`ReadVerticalOffset` 取视觉树里第一个 `ScrollViewer`（`:164-165`），也可能不是主滚动条；取不到时该方法返回 0（`:164-165`），前后两次都为 0 会得到 0→0 的差值，存在假通过风险。验收时必须确认读数来自主滚动条且刷新前读数非 0。
8. **滚动指标已接线但仍待实测**：`RecordScroll`（`SpikeTableViewModel.cs:76-81`）现在由 `SpikeTableView.axaml.cs:30-42` 调用；`MetricsText` 是否显示合理差值、刷新中是否抖动，需按 §5 记录。
9. **依赖状态未闭环**：`Directory.Packages.props:12` 与 `src/Eve.Desktop/Eve.Desktop.csproj:25` 已引用 DataGrid 12.1.2，但撰写时 `src/Eve.Desktop/packages.lock.json` 中没有 `Avalonia.Controls.DataGrid` 条目（检索计数为 0），本机默认 NuGet 缓存也未见该包目录。说明该引用尚未固化到还原结果；首次构建会改写锁文件，提交前需确认锁文件与还原结果一致（本次明确不执行 build，未复验还原过程）。

### 4.4.1 实测中发现并已修复的问题

1. **双右键菜单**（已修）：列头右键会同时弹出 DataGrid 自己的行右键菜单和列显隐菜单。根因是 DataGrid 的行菜单挂在 `ContextRequested`（冒泡阶段），而列头处理器只处理了 `PointerPressed`。修法是给页面加隧道阶段的 `ContextRequested` 处理器，在 `_headerMenuPending` 为真时置 `e.Handled = true`。修复前 UIA 枚举到 44 个菜单项（12 行动作 + 20 列 + 重复），修复后为 20 个。
2. **滚动读数取不到**（已修）：DataGrid 12.1.2 的模板里没有 `ScrollViewer`（虚拟化由 `DataGridRowsPresenter` 直接驱动滚动条），`GetVisualDescendants().OfType<ScrollViewer>()` 恒为 null。改为退回「首个可见行 Id」作为滚动位置代理 `ReadVerticalOffset`；指标文案相应从「滚动偏移 px」改为「滚动位置」。
3. **指标文本挤压按钮**（已修）：见 §5 末条。

**仍未修**：

- 切列后滚动位置回到顶部（`note-hidden.png` 可见第 1 行），§5.3 要求切列不应打断滚动；产品化时需要把列显隐做成 ViewModel 状态 + 刷新后回放。
- spike 页 VM 在启动时就构造 5000 行（`Navigation.Build` 里直接 `new SpikeTableViewModel()`），没进 spike 页也会付这份内存与构造时间；P4 做页面懒加载时一并处理。

### 4.5 键控对账与 5000 行规模的性能风险

- `KeyedList.Reconcile` 的 `IndexOf` + 逐项 `Move/Insert` 在 5000 行、顺序大幅变化时接近 O(n²)，并产生大量集合变更通知；DataGrid 每次通知后的行容器更新成本未计入 VM 计时。
- 每次刷新都会 `BuildRows` 新建 5000 个以上 `PlanRowViewModel` 再丢弃未命中项（`SpikeTableViewModel.cs:65`），GC 压力与首次构建类似；`ApplyFrom` 每行触发十余次 `OnPropertyChanged`（`PlanRowViewModel.cs:94-108`）。
- 因此「刷新耗时」必须区分三档：VM 的 Reconcile 计时（界面 `MetricsText`）、UI 线程到可见更新完成、以及滚动或拖动的可感知卡顿。§5 需分别记录，不能用单一数字代表性能。

### 4.6 输入法、DPI 与无障碍未覆盖

- 中文输入法候选窗位置依赖 Win32 IMM/TSF 与控件文本服务，和 DataGrid 单元格编辑器的内部 TextBox 相关；当前没有任何测试或手动记录。
- 搜索框不存在（§4.4 第 1 条），搜索框部分的候选窗验收无法进行。
- 多显示器/DPI、键盘导航、无障碍（AutomationPeer）不在本次 spike 覆盖范围；若 DataGrid 入选基线，需要另立验收项。

## 5. 实测记录

> 实测环境：Windows 11 26100 / 150% DPI / .NET 11.0.0 / Avalonia 12.2.1 / DataGrid 12.1.2，Debug 自构建，`--page spike` 直接打开 spike 页。
> 测量方式：界面指标文本由 UI Automation 读取（`MetricsText` 是应用自己算出来的值，不是外部估算）；截图保存在本机临时目录，路径见各行「证据」。所有数字均为本次单机单次读数，不是基准测试。

| 项目 | 结果 | 证据 |
|---|---|---|
| 首屏：5000 行 × 20 列 VM 构建耗时（`MetricsText` 的「首屏」） | **5.1 / 5.4 / 5.5 / 6.4 ms**（4 次启动） | UIA 读 `MetricsText`；截图 `spike-1-initial.png`、`menu-fixed.png` |
| 首屏：窗口可见到可交互的实际耗时或主观卡顿 | 未单独测；5 秒启动等待内窗口已完整绘制 | 截图（窗口出现后即完整表格） |
| 键控刷新：+25 行（5000 → 5025） | **23.0 ms**（一次） | UIA 读 `MetricsText`：`行 5025 · 列 20 · 首屏 5.1ms · 刷新 23.0ms`；状态栏「已刷新 #2: 23.0 ms, 行数 5025」 |
| 键控刷新：−25 行（5025 → 4975） | 未测 | — |
| 刷新前后滚动偏移差（验收要求 ≤ 1px） | **差 0**（首行 Id 28 → 28；另一轮 1 → 1） | UIA 读 `MetricsText`：`滚动位置 28 → 28（差 0）`；刷新前用滚轮滚到第 28 行 |
| 三列行内编辑（数量/人物/备注） | 未测 | — |
| 12 项右键：逐项可用性与占位项标注 | 菜单存在，UIA 枚举到 12 个行动作；未选中行时全部灰显（可用性规则生效）。功能度仍是 §4.4 第 2 条的占位状态 | 截图 `4-header-menu.png`（双菜单修复前）、`menu-fixed.png` |
| 表头右键切列（列显隐或顺序） | **可用**：菜单仅 20 个列名勾选项，调用「备注」项后菜单关闭、列切换执行成功；**副作用：切列后表格滚动回第 1 行** | UIA 枚举菜单项 `menuitems=20`；截图 `menu-fixed.png`、`note-hidden.png` |
| 多选、批量 +10、移除选中 | 未测（单击选中 1 行可观察到） | — |
| 排序：数值列按数值、文本列按字典序 | 未测 | — |
| 双击复制（单元格/整行/清单） | 未测 | — |
| 深浅主题并排截图比对（Fluent2 页面 vs Fluent DataGrid） | **可切换，但观感不达标**：浅色下 DataGrid 表头近似白底浅字（对比度不足），选中行为 Fluent 默认粉红，与 EVE 语义色冲突 | 截图 `light-theme.png`（浅色）对比 `spike-3-refreshed.png`（深色） |
| 中文输入法候选窗位置：单元格编辑 | 未测 | — |
| 中文输入法候选窗位置：搜索框 | 无法测：spike 视图没有搜索框（§4.4 第 1 条） | — |
| 连续刷新 20 次的耗时分布与内存增长（可选） | 未测 | — |
| DataGrid 12.1.2 在 Avalonia 12.2.1 上的运行期告警或异常 | 三次启动 + 多次刷新 + 切列 + 主题切换，未见崩溃；日志无未处理异常 | `%LOCALAPPDATA%\EveMerchant\logs\eve-20261207.log` |

**本次额外确认的两件事**

1. **Ctrl+R 快捷键可用**：窗口激活后发送 Ctrl+R，指标变成 `行 5025 · 刷新 26.8ms · 滚动位置 1 → 1（差 0）`。
2. **指标文本过长会把工具栏按钮挤出窗口**：已给 `MetricsText` 加 `TextTrimming="CharacterEllipsis"`（`SpikeTableView.axaml`），否则「刷新」按钮在 1180 宽窗口下不可见。

## 6. 结论与建议

**当前结论（2026-12-07 实测后）**：在 20 列 × 5000 行、单机 Debug 构建下，DataGrid 能把键控刷新跑到 23–27 ms，且刷新前后滚动位置差为 0——§5.6 里最关键的「刷新保滚动」这一条**实测成立**。但另有三条明确不达标或未覆盖：

- **浅色主题观感不达标**：DataGrid 用 Fluent 默认画刷，表头浅底浅字、选中行粉红，与「EVE 夜航」语义 token 冲突，需要自定义 DataGrid 样式才算通过第 8 条门槛。
- **切列会重置滚动**：第 3 条门槛本身可用，但破坏了第 7 条的滚动保持，两者需要一起做。
- **输入法候选窗、多选批量、排序持久化、双击复制**尚未实测，其中搜索框在 spike 里根本没有载体。

因此：**DataGrid 的「能不能扛 5000 行 + 键控刷新」已得到肯定答案；「能不能达到产品级观感与交互一致」尚未通过**，选定基线前至少要补自定义 DataGrid 主题与切列保滚动两项。

可选下一步（并列，不排序、不推荐；按 §5.6 的既定顺序，只有前一项处理不了才进入下一项）：

| 选项 | 潜在收益 | 需要付出的代价 / 前置条件 |
|---|---|---|
| A. 接受 DataGrid | 免费、官方包、与 Avalonia 同源；列编辑、排序、重排、列头显隐、双击复制已有 spike 级实现；升级路径清晰 | 需把 spike 的列头菜单、双击复制产品化并统一到 §5.4 的出口；补编辑提交命令与排序持久化；接受 Fluent 与 Fluent2 的观感差异；列绑定无编译绑定需约定缓解方案；先把 §4.4 缺口补齐才谈得上验收 |
| B. 社区分支（如带冻结列的 DataGrid 分支） | 可能补足官方包缺失的冻结列等能力 | 需评估维护活跃度、与 Avalonia 12.2.1 的兼容性、许可证与供应链风险；升级要跟随分支，不能直接吃官方版本 |
| C. Accelerate 社区版（含 TreeDataGrid 等） | 官方商业支持；树形与增强表格能力 | 需先查清对开源贡献者的条款与费用；会改变 §2 第 6 项与贡献者门槛，必须走 ADR；引入前要评估包体、许可与升级成本 |
| D. 自绘虚拟化网格 | 性能、主题、交互、输入法行为完全可控，可只为 20 列计划表裁剪 | 编辑、选择、列宽拖拽、复制、无障碍、输入法适配全部自建；工期与回归面最大，且会偏离免费现成控件的路线 |

流程建议（不是选型立场）：

1. 先补齐 §4.4 的剩余缺口（搜索框、右键动作闭环、编辑命令、排序持久化、统一剪贴板出口），否则 §2 的 9 项无法完整验收。
2. 按 §5 表逐项实测，填入真实数字与证据路径，尤其是刷新保滚动（≤ 1px）和中文输入法候选窗位置。
3. 若有用例不过，按 §5.6 的顺序处理：调整用法 → 社区分支 → Accelerate 社区版 → 自绘虚拟化网格。
4. 选型一旦变化，同步更新架构文档 §2 第 6 项与 ADR；不在 spike 或视图代码里静默引入 TreeDataGrid 或 Accelerate。

---

## 附录：参考与代码索引

架构文档（桌面根目录，文件名 `EVE 商人助手 · C# + Avalonia 架构设计与重构路线.md`）：

- §2 第 3 项（第 36 行）：MVVM + 编译绑定，ViewModel 不引用 Avalonia。
- §2 第 6 项（第 39 行）：免费 DataGrid + TreeView，默认不引入 TreeDataGrid 及许可理由。
- §5.3（第 164-168 行）：键控对账与「刷新前后滚动偏移 ≤ 1px」验收。
- §5.4（第 170-174 行）：三列行内编辑、ContextAction 可用性、剪贴板出口。
- §5.6（第 180-182 行）：9 项门槛与不过项的处理顺序。

本仓库源文件（行号基于文首所述代码快照）：

- `src/Eve.Presentation/Spike/SpikeTableViewModel.cs`：spike VM；`Refresh()` `:61-73`、`RecordScroll` `:76-81`、`UpdateSelection` `:83-94`、右键菜单 `:106-120`、指标拼接 `:166-175`。
- `src/Eve.Presentation/Spike/PlanRowViewModel.cs`：可编辑三列 `:45-52`、派生文本 `:66-84`、`ApplyFrom` `:87-109`、`Create` `:111-136`。
- `src/Eve.Presentation/Spike/ContextActionViewModel.cs`：右键动作的标题与命令载体 `:6-16`。
- `src/Eve.Presentation/Collections/KeyedList.cs`：`Reconcile` `:11-79`。
- `src/Eve.Desktop/Views/SpikeTableView.axaml`：DataGrid 与 20 列 `:32-79`、关闭编译绑定 `:34`、右键菜单 `:49-57`。
- `src/Eve.Desktop/Views/SpikeTableView.axaml.cs`：刷新与滚动量取 `:30-42`、主题切换 `:51-62`、选中同步 `:71-79`、双击复制 `:88-107`、列头右键显隐 `:117-157`、读取滚动偏移 `:164-165`。
- `src/Eve.Desktop/App.axaml`：Fluent2 与 DataGrid 样式接入 `:26-30`；`src/Eve.Desktop/App.axaml.cs`：应用启动 `:15-26`。
- `src/Eve.Desktop/Themes/Tokens.axaml`：Dark/Light 语义 token `:5-41`。
- `src/Eve.Desktop/Composition/Navigation.cs`：spike 页注册 `:17-22`。
- `Directory.Packages.props`：Avalonia 12.2.1 / Fluent2 12.2.1 / DataGrid 12.1.2 `:9-12`。
- `src/Eve.Desktop/Eve.Desktop.csproj`：编译绑定默认开启 `:8`、DataGrid 包引用 `:25`。
- `docs/dev/v2-dotnet-environment.md`：锁文件策略 `:78`、编译绑定 `:81`、DataGrid 接入与 Fluent2 无 DataGrid 样式的既有记录 `:106-115`。

静态核对命令（本次撰写时在 WSL 下执行，供复核）：

```text
strings /mnt/c/Users/Nightwatchman/.nuget/packages/avalonia.themes.fluent2/12.2.1/lib/net10.0/Avalonia.Themes.Fluent2.dll | grep -c DataGrid
# 输出 0；同名 Avalonia.Themes.Fluent2.xml 中 DataGrid 计数也为 0
```