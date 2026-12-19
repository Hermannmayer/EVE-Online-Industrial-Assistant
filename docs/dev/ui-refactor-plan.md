# UI 整体重构与测试稳定性治理方案

> 基线提交：`556cf5ac`（`0.28.2+`）  
> 目标：根治 QML 界面不可推拉、文字裁切与溢出、交互割裂等系统性易用性问题，同时根治 CI / 测试长期环境泄漏与前端覆盖盲区。

## 一、深度审计结论（问题与根因）

### 1. 界面易用性 4 类结构性病灶
1. **静态比例硬锁、缺乏可拖拽分栏**：
   - 首页空闲态 `QueryDashboard.qml`（产线 | 资产折线图 | 挂单）使用固定 `RowLayout`（`22% / fill / 24%`），无法推拉；
   - 首页详情态 `QueryDetailPane.qml` 四宫格使用固定 `leftRatio: 0.28` / `topRatio: 0.58`，横竖均不可推拉；
   - 左侧导航栏 `ShellNavPanel.qml` 固定 `160px` 不可折叠。
2. **窄栏与固定高度导致的真实裁切/溢出**（`1280×720` 离屏场景图实测）：
   - `OpenOrdersPanel.qml` 顶部 4 按钮单行宽 `400px > 249px`（溢出 +151px）；「位次」列超长 `fitTexts` 吃掉 ~285px，导致 `PanelTable` 其余 5 列（物品、价格、剩余·总量、位置、角色）被压到近乎 `0px`；
   - `AssetChartPanel.qml`、`OpenOrdersPanel.qml`、`OrderPanel.qml`、`MaterialPanel.qml`、`RefinePanel.qml` 强行把 `FButton` 压至 `20~24px` 高，导致中文字高 `19px > 内容区 12px` 上下裁切，部分长按钮被压窄至小于自身文案；
   - `PulseIndexCards.qml` 卡片写死 `cardH: 130 * fontScale` 且无 `clip: true`，6 行内容实需 145px+ 导致底部溢出；涨跌幅列写死 `chgColW: 38 * fontScale`，两位数涨跌幅横向撞列/越界。
3. **18 处表格 / 3 套实现 / 交互割裂**：
   - 8 个页面/弹窗各自复制粘贴整段 `TableView` 样板，仅 `PlanTablePane` 支持列宽拖拽；`PanelTable` 与 `FSummaryTable` 缺横向滚动、缺列宽拖拽、缺截断悬浮全文；
   - 7 个带搜索框页面里，实时过滤 vs 回车过滤、有无一键清空按钮均不统一；
   - 7 个非 `FDialogFrame` 弹窗各自手写壳层，6 个缺少 `Esc` 关闭。
4. **空库边界报错**：
   - `services/contract_service.py::region_name` 在 `reference.db` 尚无 `region` 表时抛出 `sqlite3.OperationalError`，导致 `ContractPage.qml:33` 启动报错。

### 2. CI 与测试长期问题的 3 类根因
1. **测试环境隔离不完整（本地有库、CI 无库）**：
   - `tests/conftest.py` 仅自动隔离了 `settings.json` 与窗口几何，未默认隔离 `data/char_config.json`，导致大量测试反复访问仓库根目录并刷告警；部分测试未显式挂 `mock_db`/`temp_db` 时会穿透到仓库真实 `database/` 目录。
2. **CI 与 UI 脱节**：
   - `.github/workflows/ci.yml` 仅跑 `-m "not ui"`，从未在 CI 中运行 `-m ui`（应通过 `xvfb-run` 提供虚拟 X 显示器，而非 offscreen 硬顶）。
3. **UI 测试缺乏几何守卫**：
   - 3 万行 QML 仅有 90 条 UI 测试且只测“加载/切页不崩”，没有任何溢出、裁切、控件挤压或最小列宽断言。

---

## 二、分里程碑执行路线（M1 → M4）

### M1：重建统一 UI 底座组件（首批落地）
- [x] `ThemeBridge` 暴露 `uiLayoutGet(key, default)` / `uiLayoutSet(key, val)`，基于 `services/user_settings.py` 持久化分栏比例与折叠状态。
- [x] 新建 `FSplitView.qml`：统一 6px 拖拽热区 + 莱茵/Fluent 悬停高亮手柄 + 双击复位 + 比例持久化。
- [x] 新建 `FSearchField.qml`：统一搜索图标、200ms 防抖实时筛选、回车立即提交、有内容显示 `×` 一键清空、`Esc` 清空。
- [x] 升级 `FButton.qml`：`compact` 档位收紧 `topPadding/bottomPadding` 并使用 `Theme.fs(11)`，根治按钮文字纵向裁切。
- [x] 升级 `PanelTable.qml` 与 `FSummaryTable.qml`：最小列宽保底 + 自动横向滚动条 + 表头列宽拖拽 + 单元格文字 `truncated` 自动 Tooltip。

### M2：重构痛点最集中的核心区域（首批落地）
- [x] 壳层 `Main.qml` + `ShellNavPanel.qml`：左侧导航栏支持一键折叠/展开（`160px ↔ 54px` 图标态）并记忆。
- [x] 首页空闲态 `QueryDashboard.qml`：三栏改 `FSplitView`（默认 `22% : 46% : 32%`，可自由推拉与双击复位）。
- [x] 首页详情态 `QueryDetailPane.qml`：四宫格改横纵嵌套 `FSplitView`（全部可推拉与记忆）。
- [x] 右侧挂单 `OpenOrdersPanel.qml`：顶部按钮改 `Flow` 自适应折行 + `FButton { compact: true }`；「位次」列改为紧凑列宽配截断悬浮完整提示，释放金额/数量/位置/角色列。
- [x] 资产图 `AssetChartPanel.qml` 与 `OrderPanel.qml` / `MaterialPanel.qml` / `RefinePanel.qml`：全面切到 `FButton { compact: true }`，消除文字纵向裁切与按钮挤压。
- [x] 大盘指数卡片 `PulseIndexCards.qml`：改内容驱动高度 + `clip: true` + `RowLayout` 弹性涨跌幅列，根治文字出框。
- [x] 容错修复：`services/contract_service.py::region_name` 捕获缺表异常安全回退 `星域 {region_id}`。

### M3：其余业务页统一收口与交互对齐（第二批已落地）
- [x] 抽取通用表头列宽拖拽手柄 `FTableResizeHandle.qml`，并为 `PanelTable` 补齐 `persistKey` 列宽记忆与双击复位。
- [x] 将 `StoragePage`、`EstimatePage`、`TradePage`、`ContractPage/ContractTabPane`、`WatchlistPage`、`QueryPage`、`IndustryPage` 全面统一至 `FSearchField`（200ms 防抖/回车提交/一键清空/空框不吞 Esc）、`FSplitView`（推拉+持久化+双击复位）、表头列宽拖拽持久化及单元格截断自动 `ToolTip`。
- [x] 统一 `FDialog` 显式 `closePolicy: Popup.CloseOnEscape`，结合 `QmlDialog` 原生 `QDialog.reject()` 与 `FSearchField` 空框放行策略，消除弹窗 `Esc` 失效。

### M4：测试稳定性根治与 UI 几何守卫防线（已全面落地）
- [x] `tests/conftest.py` 新增 `autouse=True` 的 `isolate_char_config` 隔离 `data/char_config.json`。
- [x] `.github/workflows/ci.yml` 增加 `EVE_TEST_LEDGER=0` 与基于 `xvfb-run` 的独立 `ui-test` job，让 UI 几何守卫测试在 CI 自动把关。
- [x] 新增 `tests/test_ui_layout_invariants.py`：在 `1280×720` 下自动遍历全部 7 个页面断言零溢出/零纵向裁切/零控件挤压，并专项断言 `PanelTable` 窄栏列宽保底、`PulseIndexCards` 长文本零溢出、`ThemeBridge` 布局持久化。
- [x] 新增 `tests/test_ui_interactions.py`：覆盖 `FSearchField` 清空/防抖/Esc、`FSplitView` 比例持久化与越界防护、`PanelTable` 列宽持久化、`FDialog` `CloseOnEscape` 及全部 M3 页面 QML 编译零告警。
