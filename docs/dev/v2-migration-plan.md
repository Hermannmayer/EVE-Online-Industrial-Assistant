# v2 重构与迁移计划

> 2026-12-07 编制。输入：`C# + Avalonia 架构设计与重构路线`（草案 v2，桌面根目录）+ 本仓库 v1 实测盘查。
> 本文回答三件事：**迁移什么、按什么顺序、每步怎么算做完**。技术选型见架构文档，本文不重复论证。
> 所有 v1 事实均带 `文件:行号`，可在仓库内复核；无法核实的标「未记载」。
>
> **2026-12-08 增补**：本文写于项目早期，实际进度已远超文中记录。各阶段状态已按实况重标，
> 现行状态见 **§11 当前进度（2026-12-08）**，文中约定与实现的出入见 **§12 文档与实现的差异**。
> **历史记录（为什么这样定、当时踩了什么坑）一律保留**，被推翻的结论用删除线标出并注明理由。

---

## 0. 一页结论

| 项 | 事实 |
| --- | --- |
| v1 规模 | Python 75,927 行 + QML 27,437 行 = **103,364 行**；161 个测试文件 / 55,036 行 |
| 分层现状 | `core` 1,818 · `domain` 2,528 · `services` 29,967 · `ui_qml` 41,448（桥接 59 文件 / 25,479 行 / 156 Signal + 546 Slot；QThread 43 文件；空 except 265 处） |
| 已完成（2026-12-07 视角，历史） | ~~v2 骨架可编译可运行（提交 `ee5b012`）；表格 spike 实测通过刷新保滚动（`c136957`）~~ **← 已过时，现行状态见 §11** |
| 当前卡点（2026-12-07 视角，历史） | ~~主题需按 v1 ADR-006 重做（单一 token 源 + 对比度契约）；表格剩余交互未闭环~~ **← 已解决；现行卡点见 §11.4** |
| 总路线 | 10 个阶段，按「数据不可逆程度」升序：纯函数 → 可重建缓存 → 只读界面 → 写用户数据 |
| **阶段进度（2026-12-08）** | P0 ✅ · P1 🔶 · P2 🔶 · P3 🔶 · P4 🔶 · P5 🔶 · P6 🔶 · P7 🔶 · P8 ⏳（详见 §11.5；§13 的逐项审计比阶段判据更严） |
| 关键约束 | 用户数据只在 `user.db`；v1 全程可用作对拍基准；新版不原地写旧文件 |

**本文档的验收原则**：v1 文档里有大量「实测数值」（如某页 485ms→58ms、CI 62% 崩），这些**随环境漂移**，只作量级参考；真正能当断言的，是 `tests/` 里锁住的不变量与金标准数值。

---

## 1. 迁移对象：v1 全资产盘点

### 1.1 代码规模（实测）

| 目录 | 文件 | 行数 | 迁移去向 |
| --- | --- | --- | --- |
| `core/` | 19 | 1,818 | Kernel（常量、ID、路径、日志、单实例） |
| `domain/` | 13 | 2,528 | Domain（纯函数，逐模块平移） |
| `services/` | 76 | 29,967 | Application（编排）+ Infrastructure（持久化、网络、导入） |
| `ui_qml/bridge` | 59 | 25,479 | **删除**，逻辑并入 Presentation VM + Application |
| `ui_qml/workers` | 24 | 3,483 | **删除**，改为 async + CancellationToken |
| `ui_qml/models` | 17 | 3,735 | Presentation（TableViewModel 基类） |
| `ui_qml/qml` | 106 | 27,437 | Desktop（AXAML 重写，不复用） |
| `tests/` | 161 | 55,036 | 拆成黄金向量 + 不变量用例 |

> 桥接层 25,479 行 + workers 3,483 行 = **约 2.9 万行在 v2 中直接消失**，这是换栈的最大净收益。

### 1.2 页面与窗口（迁移验收对象）

**七个导航页**（单一事实来源 `ui_qml/constants.py:NAV_TREE`，对应 `README.md:68,94,139,184,212,240,270`）：

| # | 页面 | key | 复杂度 | 主要依赖 |
| --- | --- | --- | --- | --- |
| 1 | 物品查询 | `query` | 高（候选搜索 + 5 中心价格 + 精炼 + 材料 + 仪表盘 + 挂单） | market_repo、order_workers、bom_expander、refining_service |
| 2 | 估价 | `estimate` | 中（剪贴板解析 + 8 列 + 精炼价值） | pricing_service、refining_service |
| 3 | 工业制造 | `industry` | **极高**（20 列大表 + 甘特 + 汇总 4 弹窗 + 3 小窗） | plan_execution、plan_aggregator、scoring_service |
| 4 | 市场贸易 | `trade` | 中（A→B 排行 11 列 + 购物车） | market_browser_service |
| 5 | 市场监控 | `watchlist` | 高（5 指数 + 异动榜 + 关注 + 抽屉） | market_index_service、market_movers_service |
| 6 | 合同市场 | `contract` | 中（三页签 + 估值 + 跳数） | contract_service、logistics |
| 7 | 仓库管理 | `storage` | 高（2 页签 + 10 列物品表 + 13/14 列蓝图表 + 三种入库） | inventory_manager、blueprint_sync |

**置顶小窗 4 个**：可制造物品、采购小助手、产线启动小助手、贸易购物车。
**对话框 39 个**（`ui_qml/qml/dialogs/`），其中必须先做的 8 个：初始化向导、设置、人物设置、机库设置、库存修正预览、蓝图导入预览、成本明细、完成下线。

### 1.3 数据资产

四库分离（ADR-010）。**实测版本：`ref=1, mkt=4, user=24, bp=3`**——注意 `docs/dev/data.md:75` 写的 `user=11, mkt=3, bp=2` 已过期，且该文档 `type_materials` 表已不存在（现为 `reprocessing_materials`），迁移时不可引用这些旧数字。

| 库 | 内容 | 可重建 | v2 策略 |
| --- | --- | --- | --- |
| `reference.db` | item / market_tree / industry_system_costs / item_dogma / type_materials | ✅ 从 SDE 重建 | 新版导入器重新生成 |
| `market.db` | market_prices / market_volume_snapshots / price_history / global_price_daily | ✅ 从 ESI 重建 | 同上；旧副本可只读对拍 |
| `blueprint.db` | blueprint_activities / materials / products / skills | ✅ 从 SDE 重建 | 同上 |
| `user.db` | **13 张有效表**：hangars / inventory_items / user_blueprints / production_plans（49 列）/ plan_blueprint_bindings / price_snapshots / watchlist_items / user_skills / asset_snapshots / open_orders / order_events / **esi_tokens** / _split_migration_complete | ❌ **唯一用户数据** | 迁移链从 **v24** 起算（23 条迁移，v1 为初始态）；迁移前强制 VACUUM INTO 备份 |

**配置文件**：`settings.json`（含 `settings_version` 惰性迁移）、`char_config.json`、`score_settings.json`、`search_history.json`、`window_geometry.json`、`trade_cart.json`、`blueprints.yaml`。
**密钥**：DPAPI（`CryptProtectData`）存 ESI/AI Key，与旧版密文能否互通需实测。
**SDE 源**：`https://sde.jita.space/latest`（当前不可达；BL-024/036 要求改新源，v2 直接按新源实现）。

---

## 2. 必须原样继承的领域口径（迁移红线）

这些是 v1 用缺陷换来的结论，v2 改了就是回归。**每条对应一个自动化断言**。

### 2.1 数值与舍入

| # | 口径 | 出处 | v2 落点 |
| --- | --- | --- | --- |
| N1 | 制造时长中间量**不舍入**，只在终点舍入 | BL-014 | `Eve.Domain.Rounding` 单点 |
| N2 | 科研时长统一 ×(1 − 0.03 × 高级工业理论)；**TE 不影响拷贝/发明时长** | BL-010 | `Research.ScienceJobTime` |
| N3 | 蓝图技能「每级 −1%」只对 dogma 属性 1982 的技能生效 | BL-015 | `Formulas` + 术语常量 |
| N4 | ME/TE 研究时长**逐级累加**，不是「首级 × 等级」 | BL-016 | `Research.ResearchLevelTime` |
| N5 | 材料需求按**整批取一次整**，不逐轮取整再乘 | `flows.md:309-314` | `Formulas.MaterialTotalForRuns` |
| N6 | 声明尝试数 = `runs × parallels`，必须与实际可用流程守恒 | BL-019 | `Research.InventionAttempts` |
| N7 | **缺值一律 `—`，绝不用 0 冒充** | 全仓口径 | `Isk?` 与 `Metric<T>` 三态 |

### 2.2 价格与可信度

| # | 口径 | 出处 |
| --- | --- | --- |
| P1 | 价格可信度**三态**：无卖价→不判断（不算不可信）；盘口过薄或没买盘→不可信；其余可用 | README 十 / R19 |
| P2 | 不可信项**不计入合计**，但数字照常显示不藏 | R19 |
| P3 | 取价按挂单量累计，阈值受「该侧总量 1%」与「挂单量中位数」**双重封顶** | R20 |
| P4 | 同一套判据同时用于库存估值与资产快照，不得两页两个数 | R21 |
| P5 | PLEX 走全服区域 19000001 | BL-012 |
| P6 | 历史拉取前过滤「有挂单 ∪ 已有历史」 | BL-013 |
| P7 | 日订单量/日成交量 = **最近 N 个日历天**（缺日按 0），不是最近 N 条记录 | X7 |

### 2.3 计划与库存

| # | 口径 | 出处 |
| --- | --- | --- |
| J1 | `is_bpo=1` ⇒ `runs=0`；原图视为无限流程，永不消耗/删除 | X1 |
| J2 | 筛选只影响显示，**绝不参与判定** | X4 |
| J3 | 需求传播：先累齐需求 → 再定稿 runs → 最后展开下一级 | X3 |
| J4 | 个人利润率：已有材料按**加权平均成本**，缺口按市价 | R4 |
| J5 | 自制成本/件不含经纪费/改单费/销售税；无配方显示 `—` | `flows.md:379-402` |
| J6 | 启动时**扣料之前**采样成本快照，在产期间价格波动不改变已完成/撤销金额 | `flows.md:245-248` |
| J7 | 重算失败**不得清零成本**，保留上次值并提示 | `flows.md:249` |
| J8 | 无料造物拒绝启动 | BL-026 |
| J9 | 增量粘贴只增不减；钱包记录按**记录里的单价**入库 | R15 |

### 2.4 架构不变量

| # | 口径 | 出处 | v2 落点 |
| --- | --- | --- | --- |
| A1 | 分层单向：Domain/Core 不得 import UI/Services | ADR-008 | `Eve.Architecture.Tests`（已有 3 条） |
| A2 | **配色只有一个 token 源**，禁止 hex/rgb/颜色名 | ADR-006 | `ThemeRegistry` + 生成式 AXAML + 对比度契约 |
| A3 | **术语只有一个来源**：SDE `reference.db.item` 优先于 `terminology.json` | ADR-007 | `Eve.Kernel.Terminology` |
| A4 | 只有 `user.db` 做版本化迁移；迁移前备份失败则**阻断启动** | ADR-003 | `Infrastructure.Migrations` |
| A5 | 表结构变更唯一入口是迁移类，业务代码禁写 `ALTER TABLE` | ADR-003 | 架构测试扫描 |
| A6 | 新增抽象必须有 ≥2 个现存调用方 | ADR-001 | 代码评审 + 架构测试 |
| A7 | 禁止空 catch；吞异常必须带日志与说明 | BL-027 | 分析器 `CA1031` + 代码评审 |
| A8 | 不可达功能（批量查价/全物品独立窗/价格走势图/批量对比/贸易评分/CSV 导出）**不计入对等项** | R29 | 范围清单 |

---

## 3. 阶段计划

**排序原则**：按数据不可逆程度升序。纯函数最安全，写用户数据最危险。每阶段有出口准则，未过不进下一阶段。

### P0 · 决策与脚手架（**已完成：脚手架全部就位，主题取值/图表/Markdown/IME 四项未收尾**）

> 状态（2026-12-08）：**阶段完成**。下表「状态」列已按实况重标，产出里的路径是现行代码位置。

| 任务 | 状态 | 产出 |
| --- | --- | --- |
| 解决方案骨架 + CPM + 锁文件 + 分析器 | ✅ 完成 | `EveMerchant.sln`，**9 个项目** = 7 分层（Kernel/Domain/Application/Infrastructure/AI/Presentation/Desktop）+ 2 测试 |
| 构建/运行/发布脚本 | ✅ 完成 | `build.ps1` / `run.ps1` / `publish.ps1` |
| 自包含可运行产物 | ✅ 完成 | `artifacts/app/EveMerchant.exe`（当前 **254 文件**，随依赖增长；原文 246） |
| 表格 spike（20 列 × 5000 行） | ✅ 完成 | 首屏 5.1–6.4ms，键控刷新 23–27ms，滚动差 0 |
| 主题基础设施（单一 token 源 + 对比度契约） | ✅ 完成 | `ThemeRegistry`（16 键色板）/ `ContrastContract`（14 条契约）/ `ThemePaletteWriter` 生成 `Tokens.axaml` |
| 表格状态基础设施（列/排序/选择持久化） | ✅ 完成 | `Presentation/Tables/` 六个文件（`TableState` / `TableColumnState` / `TableSortState` / `TableSelection` / `TableStatePersistence` / `V1TableColumns`）+ `JsonTableLayoutStore` 落 `table-layouts.json` |
| 剪贴板与搜索抽象 | ✅ 完成 | `IClipboardService` / `ClipboardTextFormat` / `SearchMatcher` / `ClipboardItemListParser` |
| 主题终选（色板、字体、密度） | 🔶 结构完成，取值待定 | 16 键色板仍是**占位色值**（`ThemeRegistry.cs` 明写），用户明确不满足；替换不动任何视图 |
| 图表选型 spike | 🔶 调研完成，未实机验证 | `docs/dev/v2-chart-spike.md`（ScottPlot 5 入选，未加包、未写代码） |
| Markdown 渲染 spike | ⏳ 未开始 | AI 对话页当前用纯文本气泡，未渲染 Markdown |
| 中文输入法候选窗实测 | ⏳ 未开始 | `v2-table-spike.md` §2 第 9 项仍标「待实测」；四个功能页已用 DataGrid 但没有 IME 真机记录 |
| 空 catch 与 `ALTER TABLE` 的架构测试 | ✅ 完成 | `SourceHygieneTests`：裸 catch / 硬编码色值 / 写只读库三条，各带「扫到文件数 > 0」自检 |

**出口准则**：CI 绿 ✅（`.github/workflows/v2-ci.yml` 两个 job：build+test、黄金向量重导比对）；表格 9 项门槛——**除 IME 外全绿**；主题契约可自动断言 ✅（`ContrastContract.Validate` 14 条）；决策备忘录——表格/数据目录已定，图表已调研，Markdown/更新器未定。

### P1 · 领域层（纯函数平移）（**基本完成，评分缺 trade/reaction 两套**）

> 状态（2026-12-08）：**13 个模块都有对应实现，但评分只迁了制造一套**（v1 的 `calc_trade_score` /
> `calc_reaction_score` 未迁，详见 §13.2）。其余模块与 v1 对拍 0 差异。下表「状态」列已按实况重标。

**范围**：`domain/` 13 个模块 2,528 行 + `core/` 的常量与工具。

| 模块 | v1 文件 | 函数数 | 对应 v2（**以实际目录为准**） | 状态 |
| --- | --- | --- | --- | --- |
| 制造公式 | `domain/formulas.py` | 7 | `Eve.Domain.Formulas` | ✅ 已迁 + 对拍 |
| 科研与发明 | `domain/research.py` | 12 | `Eve.Domain.Research.ResearchFormulas` | ✅ 已迁 + 对拍 |
| 科研价值 | `domain/research_value.py` | 3 | `Eve.Domain.Research.ResearchValue` | ✅ 已迁 + 对拍 |
| 市场深度 | `domain/market_depth.py` | 3 | `Eve.Domain.Market.MarketDepth` | ✅ 已迁 + 对拍 |
| 改件 | `domain/rigs.py` | 2 | `Eve.Domain.Industry.RigRules` | ✅ 已迁 + 对拍 |
| 蓝图同步 | `domain/blueprint_sync.py` | 4 | `Eve.Domain.Blueprints.BlueprintSync` | ✅ 已迁 + 对拍 |
| 评分 | `domain/scoring.py` | 3 | `Eve.Domain.Scoring.ScoringFormulas` | 🔶 **只迁了制造一套**（`CalcManufacturingScore`）；v1 的 `calc_trade_score` / `calc_reaction_score` **未迁**（见 §13.2） |
| BOM 展开 | `domain/bom.py` | 1 | `Eve.Domain.Bom.BomExpander` | ✅ 已迁 |
| 合同估算 | `domain/contract_analysis.py` | 13 | `Eve.Domain.Contracts.ContractAnalysis` | ✅ 已迁 |
| AI 度量 | `domain/ai_metrics.py` | 9 | `Eve.Domain.Analytics.AiMetrics` | ✅ 已迁 |
| 端口协议 | `domain/ports.py` | — | `Eve.Application.*Query` / `*Command` 端口 | ✅ 已迁 |
| 对比度 | `domain/theme_contrast.py` | — | `Eve.Domain.Theming.ContrastContract` | ✅ 已迁 |

> **上表之外还有 v2 新增的领域模块**（v1 没有对应文件，属于 P5 计划聚合拆分出来的纯函数）：
> `Eve.Domain.Planning` 的 `PlanAggregation` / `PlanDecomposition` / `ChildForest` / `BomTree` / `InventoryDerived`，
> 以及 `Eve.Domain.Market.HistoryRetention`（BL-017 裁剪口径）、`Eve.Domain.Text`（剪贴板解析 + 搜索匹配）、
> `Eve.Domain.Skills`（技能键 + dogma 解析）、`Eve.Domain.Sde.SdeLocalizedName`（§6.1 的 i18n 落点）、
> `Eve.Domain.Security`（`SecretEnvelope` / `EsiAuth`）、`Eve.Domain.Assets.AssetMapper`。

> 命名空间按「目录即命名空间」：`src/Eve.Domain/Market/` → `Eve.Domain.Market`，以此类推。
> 本文早期版本写的 `Eve.Domain.MarketDepth` / `Eve.Domain.Rigs` / `Eve.Domain.ResearchValue` 已按实际目录更正。

**方法**：先把 `tests/` 里与领域相关的用例导出成 JSON 黄金向量（`tools/GoldenExport`），再逐模块平移，C# 侧以数据驱动测试逐条对齐。

**出口准则**：黄金向量 100% 通过 ✅（390 用例 / 29 函数 / 30 条预期抛异常，CI 重导比对）；
§2.1/2.2/2.3 的每条不变量至少 1 条断言——**部分达成**（见 §11.3 剩余项）；
`Eve.Domain` 无 IO 依赖 ✅（`LayeringTests.Domain_must_not_reference_io_or_data_access`）。

> 实测提醒：黄金向量抓出过 4 个真实移植 bug（int32 溢出、`quantity or 1` 把 0 兜成 1、
> **Python `round()` 是银行家舍入而 `AwayFromZero` 不是**），全部已修并补钉中点的用例。
> 这类差异单靠读代码看不出来，必须靠对拍。

### P2 · 读路径（Infrastructure + Application 查询）（**基本完成，指数与合同两项未做**）

> 状态（2026-12-08）：连接、查询、术语、设置**四项里三项完成**；「指数序列」与「合同价差」查询尚未实现。

| 任务 | 状态 | 说明 |
| --- | --- | --- |
| 4 库只读连接 + ATTACH | ✅ 完成 | 别名 `ref`/`mkt`/`bp`/**`user`**（附录 E1 写的 `usr` 未落地，见 §12.1 第 3 条）；**内存主库 + 四库全 ATTACH**，修掉 v1「主库 schema 名恒为 main」的雷。只读用 `PRAGMA query_only=ON`（ATTACH 的 `?mode=ro` 在 MS.Data.Sqlite 不可用），ATTACH 路径按 SQLite 字面量转义 |
| 查询用例 | 🔶 部分完成 | 已有 **12 个 `Sqlite*Query`**（估价/库存估值/计划指标/市场链/蓝图经济性/资产快照/套利/科研成本/价格历史/计划占用等）+ `Analytics/StartableQuery`（可开工反查）；**指数序列、合同价差没有** |
| 术语服务 | 🔶 部分完成 | `data/terminology.json` 仍在，但 v2 没有独立的 `ITerminology` 服务：命名直接取 `ref.item` 的 `zh_name`/`en_name`（ADR-007 的「SDE 优先」事实上已落地，兜底分支未实现） |
| 设置读取 | ✅ 完成 | `JsonAppSettingsStore` 落 `settings.json`；`settings_version` 惰性迁移未做（当前只有 `esi.client_id` 等少量键） |

**出口准则**：ParityHarness 在同一份真实库副本上跑 v1 与 v2，逐项对比——**未按此形式执行**。
替代做法是「查询层接真库 + 结果与 v1 已知值核对」（如库存 149 行 × 10 列、蓝图 1,368 条 × 14 列、
计划 8 条 × 20 列、三钛合金买 3.85 卖 3.96）。定义冲突逐项见 §12.2。

### P3 · 数据管线（只写可重建库）（**部分完成：SDE / OAuth / 基础价刷新完成，历史拉取与指数未做**）

| 任务 | 状态 | 风险点 / 实况 |
| --- | --- | --- |
| ESI 客户端 | 🔶 完成基础版 | `HttpClient` + 按 `Retry-After` 退避（上限 60s，429 只重试一次）；失败分类 401/403/429/网络/服务端，`ScopeHint` 按接口传。**ETag/Expires 与令牌桶限流未实现** |
| OAuth2 PKCE | ✅ 完成 | 本机回环监听 + state 校验 + 只接受一次；**超时 10 分钟**（EVE 登录带邮箱验证码）；刷新令牌走 DPAPI（`SecretEnvelope` + `DpapiSecretProtector`），加密不可用时**抛异常而不降级** |
| SDE 导入器 | ✅ 完成（六条链） | 官方 AWS 源（`sde.zip` 112 MB），非 `developers.eveonline.com`（后者 403）。三条防护：先下 `.part` 再改名、Range 续传（服务器不认 Range 时从头写）、解压完成标记最后写。**只写 `ref` 库**：物品 50,219 / 蓝图 6,266+36,193+19,023 / 空间站 5,154 / 地图 113+1,175+8,437 / 回收配方 46,389 / 市场分组 2,038。站名缺失用 ESI 批量补**未实现**（改用 SDE 自带的 `invNames`） |
| 价格刷新 | 🔶 **基础价已实现**（2026-12-08 并入） | `IPriceRefreshService` + `EsiPriceRefreshService`：走 ESI `/markets/prices/` 一次拿全服价，设置页「更新价格」按钮触发。`adjusted_price` 可为零（v1 侧实测约 47% 为 0），写 `sell_price` 时 **adjusted>0 用 adjusted，否则退回 average，绝不写 0**——写 0 会让下游可信度判定把「有价」误判成「无价」。**订单簿与成交量未做**。**只 upsert `market_prices` 的价格列与时间列，不动量列**——`/markets/prices/` 不提供盘口量，用 0 覆盖会把「有量」变成「无量」，直接影响可信度判定。这是 v2 第一段写 `mkt` 库的业务代码，已在架构测试例外表登记（与 `HistoryRetention` 同性质） |
| 历史刷新与裁剪 | 🔶 裁剪完成，历史拉取未做 | `PriceHistoryPruner` + `HistoryRetention`：天数夹 [90, 730]，全库一次裁、UTC 日期避免跨日偏差（修掉 v1「只裁本轮抓到的 (type, region)」的缺陷）。**按物品增量拉 `/markets/{region}/history/` 未做** |
| 指数物化 | ⏳ **未实现** | 没有 `market_index_daily` 相关代码；市场监控页也未做 |

**出口准则**：新版独立完成一次完整刷新——**SDE 侧已做到**（实测 2790s / 112 MB，9,769 个 yaml）；
**基础价刷新已能独立跑通**（`/markets/prices/` 一次拿全服价→写 `mkt.market_prices`）；
缺的是订单簿、成交量与历史行情，故整条出口仍未达。

### P4 · 只读界面（首个可用版本）（**基本完成：10 页已接真数据**）

> 状态（2026-12-08）：原计划「七页导航」已扩到 **10 页 + 1 个开发期 spike 页**，
> 全部接真库。表结构见 `src/Eve.Desktop/Composition/Navigation.cs`。

| 顺序 | 内容 | 状态 |
| --- | --- | --- |
| 1 | 壳层：导航、顶栏、状态栏、设置骨架 | ✅ 10 页导航 + 表格 spike 页（`Navigation.cs`） |
| 2 | 表格基础设施：TableViewModel、列状态持久化、键控对账、右键 ContextAction、窗口管理、剪贴板侦听 | 🔶 多数完成：列宽/显隐/排序落盘（`TableState` ⇄ 快照）、双击复制与 Ctrl+C 多选、用户排序（九个视图均 `CanUserSortColumns="True"`）。**剪贴板侦听、窗口管理、计划表的行右键 15 项未见实现** |
| 3 | 物品查询页（含全物品内嵌态） | 🔶 基础版：按名称搜索（`SearchMatcher`，200 条分页）、分组与体积。**五中心价格面板 / 实时订单 / 精炼 / 制造材料 / 仪表盘 / 全物品内嵌态均未做** |
| 4 | 估价页 | 🔶 基础版：粘贴清单（`ClipboardItemListParser`）→ 逐行估价 + 三态可信度 + 总金额。**8 列中缺体积/精炼价值/折扣，行右键 7 动作未做** |
| 5 | 市场贸易页 + 购物车小窗（只读） | 🔶 基础版：五个常用星域 A→B 套利扫描 + 最小毛利率。**11 列排行、日期成交量、购物车小窗未做** |

**出口准则**：表格 9 项门槛全绿——**除中文输入法外全绿**；可日常查价——**部分**（只能查本地已有报价，
基础价可以刷新了，但订单簿与历史行情没有）；冷启动与内存基线**未测**。

### P5 · 写路径与核心工作流（最重）（**领域聚合完成，界面与小窗未做**）

| 顺序 | 内容 | 状态 | 依赖 |
| --- | --- | --- | --- |
| 1 | 迁移链与备份（`user.db` v11 起） | ⏳ **未实现**（见 §12.1 第 1 条） | P2 |
| 2 | 仓库管理页（机库/库存/蓝图三种入库） | 🔶 库存页 10 列已接真库（149 行）+ ESI 资产同步；**三种入库与蓝图导入未做** | 迁移链 |
| 3 | 工业制造计划表（20 列 + 甘特 + 行右键 15 项） | 🔶 20 列已接真库（8 条 × 20 列）+ 备注/人物/设施三列行内编辑走 `IPlanRepository`；**甘特图与行右键 15 项未做** | 仓库 |
| 4 | 采购小助手、产线启动小助手、可制造物品窗、四个汇总弹窗 | 🔶 **领域层已完成**（`PlanAggregation` / `ChildForest` / `PlanDecomposition` / `BomTree` / `InventoryDerived`，共 2,336 行，三个纯函数各对应 v1 一处真实缺陷）；**界面小窗一个没做**，其中 `ChildForest` / `PlanDecomposition` / `BomTree` 目前**零调用方**（只被测试引用，见 §13.2） | 计划表 |
| 5 | 贸易购物车（可写） | ⏳ 未开始 | — |

**出口准则**：一周真实游戏并行使用无数据差错——**未执行**（缺迁移链与小窗，尚不能日用）；
§2.3 的 J1–J9 已全部在领域层落成断言（口径分歧见 §12.2 第 4 条）。

> **口径分歧已归档**：`PlanAggregation.TotalRuns`（runs=0 → 0）与
> `PlanDecomposition.CollectParentNeeds`（runs=0 → 1）处理相反。核实 v1 源码确认这是
> **v1 本来就有的两套口径**，裁决是两处都保留原样并互相 cref 说明，让分歧可见而不是统一掉。

### P6 · 其余页面与游戏联动（**部分完成：资产与传导链做了，游戏联动没做**）

| 内容 | 状态 | 说明 |
| --- | --- | --- |
| OAuth、钱包、挂单、技能同步 | 🔶 **仅 OAuth** | 授权流程与令牌存取已完成（设置页可列 3 个已授权角色）；**钱包、挂单、技能同步都没有 ESI 代码** |
| 合同市场页 | ⏳ 未开始 | 领域层 `ContractAnalysis` 已移植，界面与 ESI 合同端点未做 |
| 市场监控页 | ⏳ 未开始 | 无指数物化（P3），页面无从做起 |
| 资产快照与图表 | 🔶 快照做了，图表没做 | 资产页：每日快照 + 「钱在哪」四项拆分，接真库；**折线图未做**（图表 spike 只到调研） |
| G1 游戏联动 | ⏳ 未开始 | 剪贴板侦听、置顶小窗、全局热键、点击穿透一项未做 |
| G2 ESI 界面端点 | ⏳ 未开始 | 无 `ui/` 端点调用 |
| **（新增）资产同步** | ✅ 完成 | **v2 新增能力、非 v1 移植**（经用户确认）：只收 Hangar + CorpSAG1–7，排除唯一物品与 Deliveries，同位置同类型累加；只动 `ESI·`/`军团·` 前缀机库，手工库一行不碰 |
| **（新增）传导链页** | ✅ 完成 | 从产物逐级下钻材料：用量、成本占比、涨跌与「未跟涨度」 |

**出口准则**：功能对等清单全勾——**未达**（合同页、监控页、游戏联动均空白）。

### P7 · AI 层（**主体完成：客户端 + 17/17 工具 + 对话页 + 编排循环；提案、用量落盘、流式未做**）

| 内容 | 状态 | 说明 |
| --- | --- | --- |
| LLM 客户端 | ✅ 完成 | `OpenAiCompatibleClient` + `AiChatService`；OpenAI 兼容非流式。重试策略：最多 1 次且只对 5xx 与网络错误（4xx 是配置问题，重试无用）；状态码翻人话（400/401/402/403/404/429）。`DefaultMaxTokens = 4000`（v1 教训：模型先吐工具调用再吐正文，预算常在工具段烧完） |
| 只读工具 | ✅ **17/17 完成** | 见下方工具清单。只引用 Application 查询接口，**复用已有查询层不重写 SQL** |
| 提案机制 | ⏳ 未做 | `purchase.propose` 只生成清单不落库；没有「提案 → 用户应用」的卡片与写入路径 |
| 对话停靠栏 | 🔶 页面完成，非停靠 | `ChatViewModel` 是独立导航页（AI 助手），不是停靠栏；**流式约 30Hz 节流未做**（客户端是整轮阻塞）；工具痕迹以 `ToolSummary` 折叠显示 |
| 用量与密钥 | 🔶 部分 | 每轮累计 prompt/completion tokens 并回传界面；**不落盘、不按天记录**；密钥走 DPAPI + 打码 |

**17 个工具**（`src/Eve.Infrastructure/Ai/Tools/Sources/`）：
`inventory.stock` / `inventory.cost_map` / `inventory.summary` / `market.price` / `market.advice` /
`market.chain` / `market.analyze` / `blueprint.materials` / `bom.expand` / `purchase.propose` /
`plan.list` / `plan.metrics` / `research.cost` / `analytics.appraise` / `analytics.startable` /
`analytics.blueprints` / `analytics.investment`。

**编排循环**（`AiChatService`）：**16 轮**工具上限、单次工具结果 **8000 字符**截断，均照 v1 实测值。
8000 字符裁剪是结构化的：按 JSON 节点裁剪后重新序列化，不切字符串（`text[..8000]` 会切断转义序列，
中文结果必踩）。

**出口准则**：同问题同数据 v1 与 v2 工具返回一致——**逐项核对过关键项**（如 `plan.metrics` 的
profit=-127409647.38 / margin=-100 与查询层逐位相同，有显式断言）；只读由结构保证——
工具拿到的连接走 `AcquireReadOnly`（`PRAGMA query_only=ON`），但**尚无架构测试断言 AI 侧连接必须只读**。

### P8 · 收口与切换（**未开始，仅打包与崩溃落盘两项就绪**）

| 内容 | 状态 | 说明 |
| --- | --- | --- |
| 打包（self-contained + R2R） | ✅ 完成 | `publish.ps1` → `artifacts/app`（254 文件），`-SkipReadyToRun` 可关 |
| 崩溃对话框 | 🔶 落盘完成，UI 未做 | `CrashReporter` 三类未处理异常统一写崩溃文件并记日志；**可见对话框未做**（源码注释明写「P0 收尾时补」） |
| 安装与更新器 | ⏳ 未开始 | — |
| 性能对标 | ⏳ 未开始 | — |
| 文档站重写 | ⏳ 未开始 | `docs/` 仍是 v1 的文档站（`docs.yml`） |
| 导入向导 | ⏳ 未开始 | §9 的并行运行策略依赖它 |
| 双跑结束 / 旧仓库归档 | ⏳ 未开始 | — |

---

## 4. 验收体系

### 4.1 三层对拍

1. **黄金向量**：Python 脚本把每个领域函数的输入输出导成 JSON，C# 数据驱动测试逐条对齐。
2. **真实库差分**：同一份 `user.db`/`market.db` 副本，新旧各跑一遍，逐项对比；差异登记到裁决日志（谁错、依据、处理）。
3. **视觉对照**：每页截图与 v1 并排人工审阅，不做像素比对。

### 4.2 功能对等清单

已由盘查产出完整版（七页 + 4 小窗 + 39 对话框 + 外壳横切），每项含「v1 行为」与「验收判据」，见 §1.2 与下方附录。

### 4.3 不变量回归（每条一个断言）

§2 的 N1–N7、P1–P7、J1–J9、A1–A8 共 **31 条**，逐条落到对应测试项目。

> **执行状态（2026-12-08）**：**部分达成**。已落为断言的是 N1/N4/N5/N6/N7（领域层）、
> P1/P3/P4（`MarketDepth` + `AiMetrics`）、J1/J2/J3/J5/J7（`Planning` 五个纯函数）、
> A1/A2/A5/A7（`LayeringTests` + `SourceHygieneTests`）。
> **未落断言**：A4（迁移链不存在，见 §12.1 第 1 条）、A3（无独立术语服务）、
> A6（无自动检查）、A8（范围清单是文档约定，无代码载体）。
> 逐条核对见 §11.4。

---

## 5. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| `user.db` 迁移出错 | **用户数据不可逆丢失** | 迁移前强制 VACUUM INTO；备份失败即阻断；迁移链每步幂等；对拍用副本 |
| SDE 旧源失效 | 无法初始化 | v2 直接实现新源；旧包只作对拍夹具 |
| 表格能力不足 | P4 返工 | 已实测：5000 行 + 刷新保滚动通过；**P0 收尾已完成**（仅 IME 实测未做） |
| 主题反复 | 界面返工 | 单一 token 源 + 对比度契约，色板可整体替换而不动视图 |
| 桥接层逻辑遗漏 | 功能不对等 | 以「功能对等清单」逐项勾选，不以代码行数判断完成 |
| 文档自相矛盾 | 验收基线错 | 已识别 13 处冲突（如蓝图表 13 vs 14 列），**主要几项已裁决**（见 §6）；余项记入 §12.2 |
| AI 写出 WPF 风格 AXAML | 编译报错或静默失败 | 编译绑定 + `x:DataType` 强制 + 范例页模板 |

---

## 6. 待裁决事项

> 状态（2026-12-08）：**8 项中 4 项已裁决**，结论写在条目后；未裁决的保留原样。

1. ✅ **已裁决**：蓝图表 **14 列**（`V1TableColumns` 逐字收录 + `TableColumnParityTests` 钉死）。~~蓝图表列数：13 还是 14（`README.md:295` vs `feature-inventory.md:243`）。~~
   —— 当时文档两头都写错过；断据是 v1 的 `BlueprintTableModel._HEADERS`。**注意数据库物理列数是另一回事**。
2. ✅ **已裁决**：计划表 **20 列**（`NUM_COLUMNS`）。~~计划表列数：19 还是 20（BL-009 记载文档写 19、代码 20）。~~
   另：库存 **10 列**（`InvTableModel._HEADERS`）。三张主表列数已由架构测试钉死。
3. ✅ **已裁决**：保留天数夹 **[90, 730]**，默认 180，全库一次裁、用 UTC 日期避免跨日偏差（`HistoryRetention`）。
   ~~历史保留窗口（BL-017）。~~ 根因不是窗口值，而是 v1 的裁剪只对本轮抓到的 `(type, region)` 生效，
   掉出抓取列表的物品历史永远不裁（实测 `price_history` 371 万行 / 18,839 组 / 8,871 组超 180 天）。
4. 🔶 **部分裁决**：`AppPaths` 两种模式都支持——`portable.flag` 存在即便携，否则 LocalAppData，
   另有 `EVE_DATA_DIR` 环境变量覆盖。终选待 ADR（架构文档 §15 第 5 项）。~~数据目录：LocalAppData 还是便携模式。~~
5. ⏳ 未裁决：G2 是否提前进首发；G3 是否启用。
6. ⏳ 未裁决：剪贴板侦听默认状态（该功能本身未实现）。
7. ⏳ 未裁决：主题色板终选（**16 键色板仍是占位色值，用户已明确「现在的主题不能满足要求」**）。
8. 🔶 **部分裁决**：图表 **ScottPlot 5** 已选定（`docs/dev/v2-chart-spike.md`，仅调研、未实机验证）；
   Markdown 渲染未选，AI 对话页当前不渲染 Markdown。~~图表库与 Markdown 渲染终选。~~

---

## 6.1 多语言（i18n）预留 —— 用户明确要求

**要求**：考虑后续的多语言版本，尽量不要硬编码相关条目。

**这条不是「以后再说」的待办，而是写代码时的约束**。它的价值在于：硬编码语言代码的错误
**不会报错**，只会静默给出空值或错误值 —— 那类问题最难被发现。

### 现状盘点（**2026-12-07 快照，已部分过时**）

> 状态（2026-12-08）：下表前 3 行的风险**已消除**（解析层改走 `SdeLocalizedName`，整份读成字典），
> 第 4 行按要求保持不动。差异细节见 §12.1 第 8、9 条；本表作为「为什么要立这条规则」的历史证据保留。

| 位置 | 硬编码内容 | 风险 | 现状 |
|---|---|---|---|
| `SdeItemImporter.ReadLocalizedName` | 取 `"en"` 与 `"zh"` 两个键 | 换语言（如 ja）时整体读不到 | ✅ 已修：读整份语言映射 |
| `SdeItemImporter` 的 `SdeItemRow` | 字段名 `EnName` / `ZhName` | 结构上只容得下两种语言 | ✅ 已修：改用 `SdeLocalizedName` |
| `SdeYamlSource.YamlLocalized.Get(lang)` | `lang == "zh" ? Zh : En` | 只能二选一 | 🔶 代码仍在但**已无调用方** |
| `ref.item` 表 | 列名 `en_name` / `zh_name` | 表结构层面写死 | ➖ 按用户要求不动 |
| 界面 | 中文硬编码在 AXAML | 换语言需改视图 | ⏳ 未处理（本轮不引入 i18n 框架） |

### 必须遵守的规则

1. **解析层不得写死语言代码**：SDE 的 `name` 是 8 种语言的映射（de/en/es/fr/ja/ko/ru/zh），
   解析时应当**整份读出来**存成字典，而不是按固定键取两个。取值时按「当前语言 → 回退语言 →
   任意可用语言」的次序挑，而不是 `if lang == "zh"`。
2. **新增代码禁止出现 `"zh"` / `"en"` 字面量**（展示层除外）。语言代码应当是**配置值**，
   集中在一处（`AppLanguage` / `ILocalizationSettings`），不散落在各处。
3. **数据库列名已经写死的（`en_name`/`zh_name`）不改表结构**（用户要求数据不错乱），
   但在**读取侧**加一层适配：新增语言时通过映射表落到现有列或扩展列，而不是改代码逻辑。
4. **界面文案**：本轮不引入完整 i18n 框架（超出重构范围），但**新增字符串不要散落在 AXAML 里**，
   集中到资源文件，为后续切换留出口。
5. **验收方式**：写一个「换成第三种语言」的演练 —— 用 `ja` 跑一次解析，
   应当能取到日文名而不是空值。**取到空值就说明还有硬编码没清干净**。

### 与既有约束的关系

- 与「数据不错乱」不冲突：不动表结构，只在读取侧做语言选择。
- 与「只保留领域/架构测试」不冲突：语言选择是纯函数，进领域测试。
- CI 可加一条 grep 护栏：`src/` 下除展示层外出现 `"zh"` 字面量即失败（参照既有的三条源码护栏）。

---

## 7. 工作分解与规模估计

规模用相对档位（S/M/L/XL），**不承诺日期**——单人 + AI 代理的节奏波动太大，承诺日期只会让计划失真。

### 7.1 P0 剩余（**多数已关闭**）

| # | 任务 | 规模 | 依赖 | 状态（2026-12-08） |
| --- | --- | --- | --- | --- |
| 0.1 | 主题基础设施：单一 token 源 + 对比度契约 + 生成式 AXAML | M | — | ✅ 关闭（`ThemeRegistry` + `ContrastContract` + `ThemePaletteWriter`） |
| 0.2 | 表格状态：列/排序/选择持久化 | M | — | ✅ 关闭（`TableState` ⇄ 快照，落 `table-layouts.json`） |
| 0.3 | 表格门槛补完：行内编辑走命令、双击复制、多选批量、排序持久化 | L | 0.2 | ✅ 关闭（发现并修掉四个功能页原先都没开 `CanUserSortColumns`——只有真实点击才暴露） |
| 0.4 | 中文输入法候选窗实测（单元格编辑 + 搜索框） | S | 0.3 | ⏳ **仍开放**（唯一未过的表格门槛） |
| 0.5 | 图表库 spike（ScottPlot 5 vs LiveCharts2） | M | — | 🔶 调研完成（ScottPlot 5 入选），未实机验证 |
| 0.6 | Markdown 渲染 spike（AI 面板用） | S | — | ⏳ **仍开放** |
| 0.7 | 架构护栏：空 catch 扫描、ALTER TABLE 扫描、AXAML 十六进制色扫描 | S | — | ✅ 关闭（`SourceHygieneTests` 三条，另加「对只读库写」检查，各带扫到文件数自检） |
| 0.8 | CI 流水线（复用 build.ps1） | S | — | ✅ 关闭（`.github/workflows/v2-ci.yml`：build+test、黄金向量重导比对） |

### 7.2 P1 领域层

> **状态（2026-12-08）**：§7.2–§7.7 是 2026-12-07 的**规模估算表**，保留以记录当时的判断依据。
> 完成情况见 §3 各阶段与 §11.5。要点：
> §7.2 全部完成（1.1–1.7）；§7.3 的 2.1/2.3/2.5 完成、**2.2 ParityHarness 未做**、2.4 未做；
> §7.4 的 3.2/3.3 完成、3.1 部分、**3.4 只完成基础价（历史与订单簿未做）**、3.5 未做；
> §7.5 的 4.1/4.2/4.4/4.5/4.6 完成到基础版、**4.3 未做**；
> §7.6 **5.1 未做**、5.2/5.3 完成到只读半侧、5.4 只有领域层、5.5 未做；§7.7 中 P7 主体完成、P8 仅打包。

| # | 模块 | 规模 | 黄金向量来源 |
| --- | --- | --- | --- |
| 1.1 | 黄金向量导出工具（Python 侧脚本） | M | 遍历 domain 函数 + 边界值 |
| 1.2 | Formulas（材料/安装费/时长） | M | `test_manufacturing_calculator_golden.py` 等 9 个测试文件 |
| 1.3 | Scoring（制造/贸易/反应） | L | 20 个测试文件 |
| 1.4 | Research（发明/拷贝/研究时长） | L | 31 个测试文件（**最重**） |
| 1.5 | MarketDepth（可信度三态 + 累计取价） | M | 2 个测试文件 + README 十 |
| 1.6 | Bom / Contracts / Rigs / BlueprintSync / AiMetrics | M | 各 1–2 个测试文件 |
| 1.7 | 术语常量与技能键 | S | ADR-007 |

### 7.3 P2 读路径

| # | 任务 | 规模 |
| --- | --- | --- |
| 2.1 | 连接工厂 + ATTACH + 只读模式 | S |
| 2.2 | ParityHarness（读真实库副本跑新旧对比） | L |
| 2.3 | 查询用例：估价、库存估值、计划指标、指数、合同、挂单建议 | XL |
| 2.4 | 术语服务 | S |
| 2.5 | 设置读取与版本迁移 | S |

### 7.4 P3 数据管线

| # | 任务 | 规模 |
| --- | --- | --- |
| 3.1 | ESI 客户端（限流/ETag/退避） | L |
| 3.2 | OAuth2 PKCE + DPAPI | M |
| 3.3 | SDE 新源导入器（流式） | L |
| 3.4 | 价格与历史刷新（PLEX 区域、前置过滤） | M |
| 3.5 | 5 个指数物化 | L |

### 7.5 P4 只读界面

| # | 任务 | 规模 |
| --- | --- | --- |
| 4.1 | 壳层（导航/顶栏/状态栏/主题/设置骨架） | M |
| 4.2 | TableViewModel + 列状态 + 键控对账 + ContextAction | L |
| 4.3 | 窗口管理 + 剪贴板侦听 + 全局热键 | M |
| 4.4 | 物品查询页 | XL |
| 4.5 | 估价页 | L |
| 4.6 | 市场贸易页 + 购物车 | L |

### 7.6 P5 写路径

| # | 任务 | 规模 | 备注 |
| --- | --- | --- | --- |
| 5.1 | 迁移链 + 备份 | L | **最高风险**，必须先做 |
| 5.2 | 仓库管理页 | XL | 三种入库 + 10 列 + 蓝图表 |
| 5.3 | 工业制造计划表 | XL | 20 列 + 甘特 + 15 项右键 |
| 5.4 | 采购/启动/可制造窗/4 汇总弹窗 | XL | 强依赖 5.3 |
| 5.5 | 贸易购物车（可写） | S | — |

### 7.7 P6–P8

| 阶段 | 内容 | 规模 |
| --- | --- | --- |
| P6 | OAuth/钱包/挂单/技能、合同页、市场监控页、资产快照、G1、G2 | XL |
| P7 | LLM 客户端、~~19~~ **17** 工具、提案、停靠栏、用量 | L |
| P8 | 打包、更新器、崩溃对话框、性能对标、文档站、导入向导 | L |

**总规模**：P0 剩余 M+2L、P1 2L+4M、P2 2L+2M、P3 3L+2M、P4 2XL+3L、P5 3XL+2L、P6 XL、P7 L、P8 L。

---

## 8. 版本与依赖策略

| 项 | 策略 |
| --- | --- |
| SDK | `global.json` 锁 11.0.100，`rollForward: latestFeature` |
| 包版本 | 全部集中于 `Directory.Packages.props`（CPM），`.csproj` 不写版本 |
| 锁定 | `RestorePackagesWithLockFile`，锁文件入库；不一致即失败 |
| 升级节奏 | 安全补丁随月度；Avalonia/.NET 次版本合并前跑 fast+validate+ui 三档；主版本单开分支并重跑对拍 |
| 准入 | 声明支持 Avalonia 12；MIT/Apache 许可；近半年有发布；需 Accelerate 许可的组件须 ADR 批准 |

---

## 9. 与 v1 并行运行的策略

迁移期 v1 **完全不动**，v2 只读 v1 的数据副本：

1. v2 首次启动的导入向导让用户选 v1 数据目录 → **复制**（不移动）`user.db` 到新数据目录。
2. 复制前对源库执行 `VACUUM INTO` 备份。
3. v2 的迁移链从复制品起算，源库零改动。
4. 双跑期内两侧各用各的副本；最终切换时**重新导入一次**（须提醒会覆盖评估期数据）。
5. 旧版可随时回退，因为它的文件从未被触碰。

---

## 10. 建议的启动顺序（**2026-12-07 版，已完成**）

> 状态（2026-12-08）：**5 步全部完成**，作为历史记录保留。现行下一步见 **§11.4**。

1. ~~**补完 P0**：主题基础设施 + 表格门槛（当前进行中的三项并行任务）。~~ ✅ 已完成（IME 实测除外）。
2. ~~**导出黄金向量**：P1 的前置，越早做越能锁定口径。~~ ✅ 已完成（390 用例 / 29 函数 / 30 条预期抛异常）。
3. ~~**裁决 §6 的 8 个待决项**：尤其蓝图表 13 vs 14 列、计划表 19 vs 20 列。~~ ✅ 已裁决 4 项，其余见 §6。
4. ~~**图表与 Markdown 选型 spike**：P4/P7 的输入。~~ 🔶 图表已调研，Markdown 未做。
5. ~~**搭 CI**：让每次提交都自动跑，避免重蹈 v1「带标记的文件根本没被收集」的假绿。~~ ✅ 已完成（`v2-ci.yml`）。
---


---

## 附录 A：文档缺口与矛盾（迁移前须裁决）

> 状态（2026-12-08）：第 1、2 项**已裁决**（14 列 / 20 列，见 §6）；第 3、6 项因两页（市场监控、
> 合同市场）在 v2 尚未实现，**暂无法裁决**；第 4、5、7、8、9 项是 v1 文档自身的欠账，v2 未处理。

1. ✅ 蓝图表列数 **14**（~~13 vs 14~~，已裁决）。
2. ✅ 计划表列数 **20**（~~19 vs 20~~，已裁决）。
3. 市场历史「只拉 Jita / 180 天」与「勾了哪些中心就拉哪些」矛盾。
4. BL 条目头部状态与收口表不一致 12 处（以收口表为准）。
5. 大盘/关注页规格文档 `market-monitor-plan.md` 不存在（BL-046）。
6. `architecture.md:153` 七页写成「关注列表」，与 `NAV_TREE` 不一致。
7. 六线审计 68 条全文只在本地 `audit/`，不入库，证据链会断。
8. 合同页「每 500 条连续回灌」未端到端验证。
9. 验收判据在 v1 文档里没有统一体系，需在 v2 立项时补齐。

## 附录 B：v1 缺陷台账索引（46 条）

open/deferred 且**必须在 v2 解决或明确接受**的：
- BL-021（玩家建筑挂单首位判定）— 需 ESI 结构接口授权
- BL-022（研究安装费系数 0.02105 存疑）— 缺官方原文
- BL-024 / BL-036（新 SDE 源）— v2 直接实现新源
- BL-034 / BL-035（T3 古文物输入契约）
- BL-046（大盘页规格文档缺失）
- BL-040（指数增量两限制）
- BL-001（查询页手册写了不存在的按钮）

已关闭的 33 条中，与本计划 §2 相关的已逐条转成不变量。
---


---

## 附录 C：功能对等清单（迁移验收勾选表）

> 判据分两类：**【原】**= v1 文档原文可核对；**【推】**= 由行为描述推导，建议 v2 立项时补成用例。
> 迁移时逐项勾选，**不以代码行数判断完成度**。
>
> **状态（2026-12-08）：本清单是 2026-12-07 编制的 v1 对等判据表，方框按原始编制状态保留，
> 不代表 v2 当前完成度**——多数条目已实现，但判据本身（如「五中心价格面板」「行右键 15 项」）
> 尚未逐条验证，因此不勾。v2 页面现行完成度见 §11.2，缺口清单见 §11.4。
> 这样处理是为了避免「拿未验证的勾选当地对等证据」，那正是 v1 出过的问题。

### C1 外壳与横切（必须先行验收）

- [ ] **七页导航**：`NAV_TREE` 单一来源，key/标题/图标/配色语义键。判据【原】：7 项与 README 一~七对应。
- [ ] **主工具栏 = 全库唯一全量取价入口**：区域勾选、价格时效、自动更新开关、「更新价格」；页面内不得自起全量取价。判据【原】。
- [ ] **双主题 + 全局字号**：深/浅两套，点卡片即切并持久化。判据【原】。
- [ ] **4 库分离 + 备份**：每天自动备份开关、保留份数、立即备份、导出/还原。判据【原】。
- [ ] **启动顺序**：splash → 启动检查 → 缺数据进初始化向导 → 主窗。判据【推】：缺数据不得静默跳过。
- [ ] **单实例锁**：载荷含进程创建时刻，PID 复用判为残留锁。判据【原】：`test_reused_pid_is_treated_as_stale`。
- [ ] **AI 层零网络**：只读本机 4 库，不直连 ESI；估值与仓库页同一个数。判据【原】。
- [ ] **不可达功能不计入对等**：批量查价、全物品独立窗、价格走势图对话框、批量对比、贸易评分、CSV 导出。判据【原】。

### C2 物品查询页

- [ ] 前缀候选搜索（Type ID 全等、排除垃圾类、**不设条数上限**、200ms 防抖）
- [ ] 候选即详情、回车选第一条、**无结果表格**
- [ ] 搜索历史（清空输入框后点击出现）
- [ ] 五中心价格面板（只显示英文键，标最便宜/最贵）
- [ ] 实时订单面板（Top5 买/卖，复制最优价）
- [ ] 精炼面板（产率按人物技能，未配按 **0 级**）
- [ ] 制造材料面板（改数量/中心整表重算）
- [ ] 区域切换 / 清空回仪表盘
- [ ] 全物品内嵌态（分类树 + 7 列 + 排序 + 双击回详情；**内嵌时不显示**评分/设置/导出/置顶与右键菜单）
- [ ] 首屏仪表盘：产线详情（`RUNNING_STATUSES`）+ 资产折线 5 条
- [ ] 挂单列表 / 导入（游戏导出、ESI 同步、手填、变动确认）/ `order_id` 幂等

### C3 估价页

- [ ] 粘贴剪贴板估价（解析在后台 worker）
- [ ] 8 列表（图标/名字/数量/单价/卖价合计/买价合计/体积/精炼价值）
- [ ] 价格中心 + 折扣
- [ ] 精炼价值列（与查询页同口径）
- [ ] 行右键 7 动作
- [ ] 「更新价格」**不联网**（只重读本地）
- [ ] 复制总价（纯数字）/ 批量添加到机库（只增不减）

### C4 工业制造页（最重）

- [ ] **20 列**计划大表，第 0 列备料勾选
- [ ] 行内编辑 3 列（备注/人物/设施）
- [ ] 双行价格来源（材料/成品各自 hub+类型+倍率；**倍率不作用于 EIV**）
- [ ] 行右键 15 项
- [ ] 表头切列/排序/列宽，**切列不丢排序状态**
- [ ] 启动/部分启动/完成/撤销/删除语义（部分启动必须**先拆行后启动**；删除**不返还材料**）
- [ ] 需求传播：先累需求 → 再定稿 runs → 最后展开（共享中间件实测 60 不等于 80）
- [ ] 筛选不影响判定（`make_cost`/`market_margin`/`personal_margin` 在两筛选下逐字相同）
- [ ] 个人利润率（无库存时与市场 margin 2 位小数严格相等）
- [ ] 自制成本/件（不含经纪费/改单费/销售税；无配方显示 `—`）
- [ ] 采购小助手（6 列，买卖差价是金额且不吃倍率；列按索引对齐）
- [ ] 自制件集合按**全量计划**算（否则子线产物被重复计为待采购）
- [ ] 甘特图（BOM 依赖串行，柱条末端给完成时刻）
- [ ] 定向价格刷新（只拉活跃计划涉及 type_id，5 分钟缓存）
- [ ] 启动成本快照（扣料之前采样，在产期间价格波动不影响）
- [ ] 重算失败不清零（保留上次值 + 状态栏提示）
- [ ] 五条下线入口共用同一预检
- [ ] 原图不变量 `is_bpo=1 ⇒ runs=0`
- [ ] 并行产线逐线计算（未绑取已绑最差那张；时长取 max）
- [ ] 科研计划（拷贝/发明/研究；活动契约唯一真源；发明必须回填 `actual_output_runs`）
- [ ] 绑定流程不足可强制启动（`allow_bp_short` 启动与完成**成对**）

### C5 市场贸易页

- [ ] A→B 排行**零网络**
- [ ] 切换方向（两个中心 + 价格类型一起对调）
- [ ] 排行 11 列 + 表头排序
- [ ] 筛选在内存做（不重算 SQL）；两个开关默认全开
- [ ] 日成交量 = **最近 7 个日历天**（缺日按 0）
- [ ] 价格时效**如实读**（不用 worker 的 success）
- [ ] 贸易购物车（独立置顶窗，`trade_cart.json`，关窗重开数据仍在）

### C6 市场监控页

- [ ] 5 个指数卡（MPI/PPPI/SPPI/CPI/PLEX，基期 100，只用 Jita 成交均价）
- [ ] 折线 + 7 日均线 + 粒度切换（**只重画已加载点**）
- [ ] 篮子成员表（单成分上限 25%）
- [ ] 市场诊断免责文案（「不是预测、也不是投资建议」）
- [ ] 异动榜两区 + ≥200% 标「极端」+ 5 项门槛
- [ ] 点行开抽屉（BOM 传导 + 挂单建议四档）
- [ ] **刷新指数 = 本页唯一联网动作**
- [ ] 使用引导可永久关闭
- [ ] 关注物品（阈值提醒、变化检测、「当前/加入时」是挂单价而「N 天前」是成交均价、缺数据一律 `—`）

### C7 合同市场页

- [ ] 三页签 + 条数徽标
- [ ] 星域选择（中英文都可）+ 发布者反查
- [ ] 拉取 / 补齐全部物品 / 停止 / **进页自动补齐当前列表**
- [ ] 筛选条 6 项 + 跳数 4 档（**选了口径才算跳数**）
- [ ] 三张表列定义（10/12/9 列）
- [ ] 合同估值：**缺价单独计数不当 0**；本星域缺价回落 Jita
- [ ] 含蓝图合同另算制造利润
- [ ] 物品明细 + 表尾 + 右键 3 项
- [ ] 滚动位置保持（`rowsAboutToChange` + contentY 记/还原；**点表头排序回顶是故意的**）

### C8 仓库管理页

- [ ] 两页签 + 机库切换（新建机库**无需重启**即可见）
- [ ] 物品表 10 列 + 排序松弛（刷新/移库后排序状态保持）
- [ ] 多选批量移动/删除（菜单带选中数量）
- [ ] 库存修正预览表（解析与落库都在后台线程，主线程只弹框）
- [ ] 三种入库：增量粘贴（只增不减）/ 钱包记录（按记录单价）/ 库存修正（全量覆盖）
- [ ] 底部合计说实话（「N 项市价不可信，Y ISK 未计入」）
- [ ] 价格可信度三态（不可信行**不计入合计但数字照显**）
- [ ] 深度取价防凑数（双重封顶，两处聚合器共用）
- [ ] 蓝图表 **14** 列（~~待裁决~~ **已裁决**，见 §6 第 1 条与 `TableColumnParityTests`）
- [ ] 蓝图经济性 + 4 项筛选 + 8 项行操作 + 加入四种规划
- [ ] 粘贴导入蓝图三重保护（预览默认不勾删除、确认前列清单、被占用行硬阻断）
- [ ] 加权平均成本闭环（与工业页个人利润率一致）

### C9 置顶小窗与对话框

- [ ] 可制造物品窗（11 列、7 类筛选、单击复制、双击看材料、零 ESI）
- [ ] 采购小助手（两分区、复制整单、增量入库、一键完成）
- [ ] 产线启动小助手（L1 工具条/L2 占用/L3 列表/L4 执行；1s tick + 5s 轮询）
- [ ] 贸易购物车
- [ ] 8 个优先对话框：初始化向导、设置、人物设置、机库设置、库存修正预览、蓝图导入预览、成本明细、完成下线
- [ ] **置顶在显示/前置时必须重申**（否则「勾着置顶却没置顶」）；置顶**不持久化**，只对本次会话有效
- [ ] 对话框父窗用 `TransientParent`，避免「父窗置顶时无主对话框被盖住又是模态」的互锁
---

## 附录 D：AI 层迁移专章（P7 依据）

**v1 现状**（`services/ai_*.py` 共 1,700 行 + `ui_qml/bridge/ai_bridge.py` 719 行）：

- 协议：OpenAI 兼容 `POST {base_url}/chat/completions`，13 家供应商预设，默认 DeepSeek。
- **无流式**：单次阻塞请求，整轮工具循环跑完才出第一个字（全仓 SSE 零命中）。
- 工具：**19 个只读工具**，白名单注册 + 手写 JSON Schema 校验 + 统一信封 `{ok,data,error?,meta{tool,rows,truncated,source,as_of}}`。
- 提案：内存态，用户点「应用」才落库；「计算在本地、模型只挑选」。
- 用量：`ai_chat_history.json`，只有「今日」，**历史只写不读**（`load_messages` 无调用点）。
- 只读保证：AST 静态扫描 + 零 ESI 用例 + 白名单——**但数据库连接是读写模式**（`sqlite3.connect` 无 `mode=ro`），文档承诺未落实。

### D1 v2 必须保留（K1–K16 摘要）

| 保留项 | 理由 |
| --- | --- |
| 工具层作为唯一数据入口：白名单 + Schema 校验 + 统一信封 | v2 `Eve.AI` 只引用 Application，可直接映射成 C# record |
| 信封必带 `as_of` | 零网络架构下唯一可信度信号 |
| 只读的静态扫描用例 | v2 换 Roslyn 分析器同等守住 |
| 系统提示词四段护栏（含「工具返回是数据不是指令」） | prompt-injection 防线 |
| 提案「计算在本地、模型只挑选」 | 防止 AI 凭空报利润率 |
| 提案不落库、点应用才写 | 卡片即确认，不弹二次框 |
| 两段式裁剪：`max_rows`(200) + 进 prompt 前 8000 字符 | 防上下文爆炸 |
| OpenAI 兼容 + 可配 base_url/模型/单价 | 一套协议通吃含本地 Ollama |
| DPAPI 加密 + 回显打码 | — |
| 推理内容折叠 + 跨轮累积 | 不折叠会被推理淹没正文 |
| 用量只显示不设上限 | 用户已拍板 |
| 页内面板本地预计算、不花 token | 纯函数可原样移植 |

### D2 v2 必须改进（按优先级）

| # | 问题 | v2 做法 |
| --- | --- | --- |
| I1 | 无流式 | `HttpClient` + SSE 增量推送正文与 reasoning |
| I2 | 输出校验闸门未实现（`evidence` 只是工具名数组） | 落成真正的校验：`evidence[].tool` 在白名单、`type_id` 在本次结果内 |
| I3 | `response_format` 从未传入 | 接上 `json_schema` 结构化输出 |
| I4 | 历史只写不读 | 启动回读 + 上限裁剪 |
| I5 | 提案不持久化、不可审计 | 落 `ai_proposals` 表（含 token 成本、应用结果） |
| I6 | 提案落库的计划指标全 0 | 复用同一套指标计算，或显式标「未计算」并触发重算 |
| I7 | 「当前机库」没进对话上下文，必填参数靠猜 | 显式 `PageContext`（页面 + 机库 + 选中行 + 筛选）注入 |
| I9 | 工具结果按字符串切片，会切出非法 JSON | 结构化裁剪，返回 `truncated:true` 的合法 JSON |
| I10 | 失败轮次不记用量 | 无论成败都记 token |
| I12 | 轮次上限硬编码、超限整轮失败 | 可配 + 超限降级返回已有结果 |
| I14 | 每轮新建 QThread，取消只能关窗 | `Task` + `CancellationToken` |
| **I16** | **只读靠代码纪律，数据库连接仍是读写** | **对 AI 侧强制 `Mode=ReadOnly`**，与项目引用约束形成双保险 |

### D3 P7 出口准则

1. 同问题同数据，v1 与 v2 的工具返回逐项一致。
2. 只读由**结构**保证：工具拿到的连接是 `Mode=ReadOnly`（架构测试断言连接字符串）。
3. 提案写入只出现在「应用」命令里（架构测试断言 `Eve.AI` 不引用 `Eve.Infrastructure` 写 API）。
4. 流式输出按约 30Hz 节流重绘，不闪烁。
---

## 附录 E：数据层迁移专章（P5 依据）

### E1 四库实况

| 库 | 版本 | 体积 | 主要表（行数为本机实测） | 可重建 |
| --- | --- | --- | --- | --- |
| `reference.db` | ref=1（**零迁移**） | 23 MB | item 50219 / market_tree 2092 / industry_system_costs 32910 / structure_rigs 111 / 另有 4 张 `blueprint_*` **孤儿副本** | ✅ |
| `market.db` | mkt=4 | 914 MB | price_history 3,711,646 / market_volume_snapshots 1,517,498 / market_prices 87,728 / public_contracts 35,000 / contract_items 31,473 / market_index_daily 1,338 | ✅（但全量重拉耗时长） |
| `blueprint.db` | bp=3 | 3.6 MB | blueprint_materials 36,193 / blueprint_skills 22,252 / blueprint_activities 19,023 / blueprint_products 6,266 | ✅ |
| `user.db` | **user=24** | 188 KB | 13 张有效表（见 §1.3） | ❌ **唯一不可重建** |

连接配置：四库全 WAL、`busy_timeout=30000`、`cache_size=-8000`（user 为 -4000）；**只有 user 库开 `foreign_keys=ON`**；跨库查询靠 `ATTACH`。

### E2 user.db 迁移链（23 条，v1→v24）

三条硬规则（v1 已验证，v2 必须继承）：
1. `user_version = 0` 视为**未知旧库**，从 v1 起全部重跑，不跳过。
2. 迁移函数缺失就**停住不推进版本号**。
3. **user 库备份失败即阻断迁移**（缓存库不阻断）。

主要节点：v1→v2 加 `cost_per_run`；v5→v6 加机库设施列；v6→v7 建绑定表；v10→v11 建 `price_snapshots`；v11→v13 加科研作业列与需求列；v14→v15 加**启动成本快照**；v15→v16 **原图权威化**（`runs<0` → `is_bpo=1, runs=0`）；v16→v18 建资产/挂单/订单事件；v18→v19 建 `esi_tokens`；v20→v21 按 ref.item 权威名回填产品名；v23→v24 加 `subitem_cost_snapshot`。

### E3 v2 必须原样继承

| 项 | 理由 |
| --- | --- |
| `user.db` 13 张表与 `production_plans` 的 49 列 | 唯一不可重建，列语义密集（14 条迁移都在它身上） |
| `hangars` → 子表的 `ON DELETE CASCADE` | 实况存在，且只在 user 库开 FK |
| **`esi_tokens` 原值** | 丢了要用户重新 OAuth；**每次刷新后必须原样写回**（CCP 令牌会轮换） |
| `is_bpo=1 ⇒ runs=0` 归一 | 剪贴板同步依赖它做不动点 |
| `price_settings` 六个键的语义 | 工业页与仓库页**共用同一字段**，改语义会静默错价 |
| `default_*_hangar_id` 四个键与 `hangars.id` 的引用 | 机库 id 漂移会让「默认机库变回默认」→ v2 必须做 id 稳定映射 |
| `ai.api_key_enc` 的 `dpapi:` 载荷 | 应能直接解出，避免用户重填 Key |
| 迁移快照目录与用户备份目录**分开** | 否则「保留 3 份」会清掉迁移回滚点 |
| `VACUUM INTO` 作为备份手段 | WAL 下直接拷文件会漏 `-wal` 未落盘事务 |
| 三个 JSON 快照列（`deducted_materials`/`material_cost_snapshot`/`subitem_cost_snapshot`）+ `order_events` + `asset_snapshots` | 都是「当时发生了什么」的凭据，事后算不回来 |

### E4 v2 可以重新设计

- ref/mkt/bp 三库全部表（可重下发）。
- 四库拆分形式本身。
- **`procurement_items` 死表**：0 行、无建表代码、无读写方（仅测试与 demo 脚本自建）。
- **ref 库 4 张 `blueprint_*` 残留表**：与 bp 库行数完全相同的孤儿副本。
- `settings.json` 四个死键：`window_pin`/`production_launcher_pin`/`procurement_pin`/`order_export_dir`。
- `settings.json` 默认值**散落各读者**的现状 → v2 收口成一份声明式默认表。
- `marketGroups.pkl`（无引用死缓存）、`data/agents.yaml` 等 SDE 原始缓存。

### E5 ⚠️ 安全缺口（v2 必须修）

**`esi_tokens.refresh_token` / `access_token` 是明文 TEXT 列**，无任何加密（`services/schema_migrations.py:510-519`）。而 v1 只对 AI Key 用了 DPAPI。

v2 要求：
1. ESI 令牌与 AI Key **统一走 `ProtectedData`（CurrentUser scope）**。
2. 旧版明文令牌在导入时**加密后迁移**，迁移完清除明文列。
3. 架构测试断言：`user.db` 中不存在明文 token 形态的字段。

### E6 备份策略

| 用途 | 位置 | 保留 |
| --- | --- | --- |
| 迁移前快照 | `<库目录>/backups/` | 最近 5 份 |
| 用户数据备份/导出 | `<库目录>/backups/user/` | 用户可选 3/5/10/20 |

还原流程：只读探测备份可用 → 再备一份当前库 → 关闭所有连接 → **连删 `.db`/`-wal`/`-shm` 三者**再拷贝 → 要求重启。

---

## 11. 当前进度（2026-12-08）

> 本节是**现行状态**，与上文 §0–§10 的 2026-12-07 视角冲突时，**以本节为准**。
> 上文保留原样作为历史记录（记录了当时为什么这样定），过时结论已就地标删除线。

### 11.1 一句话结论

**v2 主干已贯通：五层全部就位、十个页面全部接真数据、SDE 六条链全部导入、AI 17 个工具全部完成。**

> ⚠️ 但**「页面接真数据」不等于「功能对等」**：§13 的逐项审计把对等度估到约 27%，
> 并指出若干领域模块虽已移植却**零界面入口**（合同分析、计划分解/子项森林、BOM 树）。
> 判断完成度请以 §13 为准，本节只描述**已经接上数据的那一层**。
剩余缺口集中在三块：**订单簿与历史行情拉取、指数物化（P3）、写路径的用户库迁移链（P5 第 1 项）、
依赖这些领域能力的界面小窗与游戏联动（P5 第 4 项 / P6）**。

> ⚠️ 「十页」指**v2 现有的十个导航页**，不等于 v1 七页全部对等：
> v1 的「市场监控」「合同市场」在 v2 **还没有**，而 v2 多出了「资产」「传导链」「AI 助手」「设置」。
> 详见 §12.1 第 12 条。

### 11.2 分层与页面

| 项 | 实况 | 落点 |
| --- | --- | --- |
| 分层 | **Desktop → Presentation → Application → Domain → Kernel 全部就位** | `EveMerchant.sln`，**9 个项目** = 7 分层 + 2 测试（`dotnet build` 报「10 个项目」是把解决方案文件夹也算了一个） |
| 依赖方向 | Presentation → Application → Domain → Kernel；Infrastructure → Application；Desktop 引用全部 | 由 `LayeringTests` 三条断言守住（Presentation 不引 Avalonia、Domain 不引 IO、Application 不引 Infrastructure/Avalonia） |
| 导航页 | **10 个**，全部接真数据 | `src/Eve.Desktop/Composition/Navigation.cs` |
| 开发期页 | 1 个「表格 spike」页（P0 验收用，随发布自带） | `Presentation/Spike/` + `Views/SpikeTableView.axaml` |

| # | 页面 | 数据源 | 完成度 |
| --- | --- | --- | --- |
| 1 | 物品查询 | `ref.item` | 基础版：名称搜索 + 分组 + 体积，200 条分页 |
| 2 | 估价 | `INameAppraisalQuery` | 基础版：粘贴清单 → 逐行估价 + 三态可信度 + 总额 |
| 3 | 市场贸易 | `IArbitrageQuery` | 基础版：五枢纽 A→B 套利 + 最小毛利率 |
| 4 | 工业计划 | `IPlanQuery` / `IPlanRepository` | 20 列接真库，三列行内编辑走命令 |
| 5 | 蓝图库 | `IBlueprintLibraryQuery` + `IBlueprintEconomicsQuery` | 14 列 + 经济指标（成本/收入/利润/利润率） |
| 6 | 库存 | `IInventoryQuery` / `IPlannedUsageQuery` / `IMarketValuationQuery` + ESI 资产同步 | 10 列 + 缺口 + 占用资金 + 估值三态 |
| 7 | 资产 | `IAssetSnapshotQuery` | 每日快照 + 「钱在哪」四项拆分 |
| 8 | 传导链 | `IMarketChainQuery` | 逐级下钻：用量、成本占比、涨跌、未跟涨度 |
| 9 | AI 助手 | `IAiChatService` + 17 个工具 | 对话 + 工具编排（16 轮 / 8000 字符） |
| 10 | 设置 | `IAppSettingsStore` + `IEsiLoginFlow` | ESI 应用配置 + 角色授权（实测列出 3 个角色） |

### 11.3 SDE 导入、AI、领域层、测试

**SDE 导入六条链全部完成**（`SdeImportService`，源 `https://eve-static-data-export.s3-eu-west-1.amazonaws.com/tranquility/sde.zip`）：

| 链 | 落点 | 实测行数 |
| --- | --- | ---: |
| 物品 | `ref.item` | 50,219 |
| 蓝图产物 | `bp.blueprint_products` | 6,266 |
| 蓝图材料 | `bp.blueprint_materials` | 36,193 |
| 蓝图活动 | `bp.blueprint_activities` | 19,023 |
| 空间站 | `ref.station` | 5,154 |
| 地图（区域 / 星座 / 星系） | `ref.region` / `constellation` / `solar_system` | 113 / 1,175 / 8,437 |
| 回收配方 | `ref.reprocessing_materials` | 46,389 |
| 市场分组 | `ref.market_tree` | 2,038 |

> 六条链各自独立捕获异常：一条失败不该让其余白做。市场分组**必须排在物品导入之后**
> ——它的第二步是把分组名回填到 `item` 的两列，顺序颠倒会被物品导入用空字典覆盖回空串。

**AI 工具 17/17 全部完成**：
`inventory.stock` / `inventory.cost_map` / `inventory.summary` / `market.price` / `market.advice` /
`market.chain` / `market.analyze` / `blueprint.materials` / `bom.expand` / `purchase.propose` /
`plan.list` / `plan.metrics` / `research.cost` / `analytics.appraise` / `analytics.startable` /
`analytics.blueprints` / `analytics.investment`。

**AI 对话页 + 编排循环**：`ChatViewModel`（导航页「AI 助手」）+ `AiChatService`；
**16 轮**工具上限、单次结果 **8000 字符**截断，两个数字都照 v1 实测值
（6 轮偏紧——「能造什么」要连查库存/蓝图/行情/计划；库存清单可能 200 行，全塞进 prompt 会一次烧光上下文）。

**领域层 13 个模块都有对应实现，已迁部分与 v1 对拍 0 差异**：详表见 §3 P1。
对拍载体是 `tools/GoldenExport`（390 用例 / 29 函数 / 30 条预期抛异常），CI 每次重导比对。

> **对拍覆盖的边界**：29 个函数里**没有任何评分函数**——评分没有被黄金向量覆盖。
> 且 v2 只实现 v1 `scoring.py` 三个函数中的制造那一个（trade / reaction 未迁，见 §13.2 ④）。
> 所以「对拍 0 差异」这句话只对**已纳入黄金向量的那 29 个函数**成立，不等于整个领域层。

**测试基线**：**25 领域 + 10 架构，零跳过**。项目只有 `Eve.Domain.Tests` 与 `Eve.Architecture.Tests`
两个（遵守只保留领域与架构测试的口径）。

> **口径说明**：上面这组数字是**实跑基线**（在装了 .NET 11 的环境上跑出来的）。
> 本次更新文档的环境里没有 `dotnet`（WSL 的 PATH 中不存在），**因此没有重跑测试**；
> 只做了源码静态清点以确认结构对得上：6 个源文件 / 23 个测试方法，其中 3 个 `[Theory]`
> 按 `[InlineData]` 展开后合计 35 个用例（13 方法 → 25 用例；10 方法 → 10 用例），全仓无 `[Skip]`。
> 结构与基线一致，但**「零跳过」这一条本次未实跑复验**。
>
> 分布：领域侧 `Golden/GoldenVectorParityTests`（6 方法，吃掉 390 条黄金向量）、
> `Kernel/IskTests`（5 方法，含后缀解析 `1.5K`/`1.23M`/`2.5T` 与非法输入）、`RoundingTests`（2 方法）；
> 架构侧 `LayeringTests` 3、`SourceHygieneTests` 3、`TableColumnParityTests` 4。

**数据一致性核查已完成**：`docs/dev/data-consistency.md` 逐条 `NOT EXISTS` 核对十项外键，
**23 处悬空引用全部来自 SDE 源数据缺口，没有一处是导入逻辑的缺陷**。
其中最大一项是蓝图产物缺 20 个（连续区间 37236–37286，全是建筑类蓝图），
证据是逐点探测 `types.yaml`（50,235 条）确认该区间成段缺失。

### 11.4 尚未完成（按影响排序）

| # | 缺口 | 影响 | 相关阶段 |
| --- | --- | --- | --- |
| 1 | **`user.db` 迁移链与备份** | 用户数据无法从 v1 迁入，v2 还不能日常用 | P5-1 |
| 2 | **订单簿、成交量与历史行情拉取** | 基础价已能刷新，但盘口深度与历史序列仍停在导入时的快照 | P3 |
| 3 | **指数物化（5 个指数）** | 市场监控页无从做起 | P3 / P6 |
| 4 | **合同市场页、市场监控页——v1 的两页在 v2 没有对应物** | 功能对等清单最大一块空白；「十页」是 v2 现有页面，**不是 v1 七页全对等**（见 §12.1 第 12 条） | P6 |
| 5 | 置顶小窗（可制造 / 采购 / 启动器 / 购物车） | 核心工作流缺界面 | P5-4 |
| 6 | 三种入库、蓝图导入、甘特、行右键 15 项 | 仓库与计划页只有只读半侧 | P5-2 / P5-3 |
| 7 | 游戏联动 G1/G2 | 剪贴板侦听、置顶、热键、`ui/` 端点全未做 | P6 |
| 8 | 主题色板终选 | **占位色值，用户明确不满足** | P0 |
| 9 | 中文输入法候选窗实测 | 表格 9 项门槛唯一未过项 | P0-0.4 |
| 10 | 图表与 Markdown 渲染 | 资产折线、AI 面板富文本都缺 | P0-0.5 / 0.6 |
| 11 | 提案机制、用量落盘 | AI 层最后两块 | P7 |
| 12 | 安装器、更新器、导入向导 | 收口 | P8 |

### 11.5 阶段状态总表

> 判据取自 §3 各阶段的「出口准则」，**比 §13 的逐项功能对等审计宽松**：
> 出口准则是「这一层的技术能力是否就位」，§13 是「v1 的每个功能是否真的能用」。
> 两者不一致时，以 §13 为完成度依据。

| 阶段 | 状态 | 判据 |
| --- | --- | --- |
| P0 决策与脚手架 | ✅ 完成 | CI 绿、主题契约可断言、架构护栏三条在跑；仅 IME 实测未做 |
| P1 领域层 | 🔶 基本完成 | 13 模块都有实现、对拍 0 差异（390 用例）；**评分缺 trade / reaction 两套** |
| P2 读路径 | 🔶 基本完成 | 连接/12 类查询/设置完成；指数与合同查询未做 |
| P3 数据管线 | 🔶 部分完成 | SDE 六链 + OAuth + 基础价刷新完成；订单簿、历史拉取、指数物化未做 |
| P4 只读界面 | 🔶 基本完成 | 10 页接真数据；多数页面是基础版而非全功能 |
| P5 写路径 | 🔶 领域完成，界面未做 | 五个聚合纯函数 2,336 行 0 差异，但 **`ChildForest` / `PlanDecomposition` / `BomTree` 三个零调用方**（§13.2）；迁移链与小窗空白 |
| P6 其余页面与联动 | 🔶 部分完成 | 资产页与传导链完成；合同/监控/游戏联动空白 |
| P7 AI 层 | 🔶 完成主体 | 客户端 + 17/17 工具 + 对话页 + 编排循环；**提案机制、用量落盘、流式未做** |
| P8 收口 | ⏳ 未开始 | 仅打包与崩溃落盘就绪 |

---

## 12. 文档与实现的差异

> 本节记录**本文档（及其他 v1 文档）写的约定与 v2 实现不一致**的地方。
> 每条给出「文档怎么说 / 实现怎么做 / 为什么」。**不修改历史章节**，只在此处列明。

### 12.1 与本文档约定直接冲突

| # | 文档写的 | 实际实现 | 说明 |
| --- | --- | --- | --- |
| 1 | §3 P5 第 1 项：迁移链与备份「`user.db` v11 起」；附录 E2 详述 23 条迁移（v1→v24） | **v2 没有任何 user 库迁移链**。全仓只有一个 `EsiTokenMigration`（加密已有 token，不动版本号），没有 `PRAGMA user_version` 相关代码 | 这是最大的一处约定未落地。v2 直接读 v1 的 `user.db`（version 24），不做版本推进。想日常使用必须先补这一块 |
| 2 | §3 P3：ESI 客户端带「ETag/Expires」与「令牌桶限流，按响应头分组配额动态调整」 | `EsiApiClient` 只有 `Retry-After` 退避（上限 60s、429 只重试一次）+ 失败分类；**无 ETag、无 Expires、无限流桶** | 当前调用量很低（资产同步 + 角色列表 + 单次基础价），限流未成为问题；接订单簿/历史这类高频端点前必须补 |
| 3 | §3 P2 / 附录 E1：别名 `ref`/`mkt`/`bp`/**`usr`** | 实际 schema 名是 **`user`**（`EveDatabasePaths.SchemaName`），SQL 里写 `user.xxx` | 文中 `usr` 从未落地。注意：SQLite 里 `user` 是否保留字取决于上下文，现已全仓统一并跑通 |
| 4 | §1.3 / 附录 E1：ref 库「另有 4 张 `blueprint_*` 孤儿副本」 | **v2 新建的 ref 库不含这些孤儿表**，v2 的 SDE 导入只建 `item`/`market_tree`/`reprocessing_materials`/`station`/`region`/`constellation`/`solar_system` 等 | 原文是描述 v1 库的实况（「v2 可以重新设计」也因此成立），不是 v2 的约定；此处只是提示：**别拿 v1 的库结构去对照 v2 新建的库** |
| 5 | §3 P4 出口：表格 9 项门槛全绿 | **8 项绿，中文输入法候选窗未实测**。`v2-table-spike.md` §2 第 9 项仍标「待实测」，且 spike 视图里没有搜索框 | 该项需要真机 + IME 交互，无法用单测覆盖；其余八项（含 5000 行、切列保滚动、排序、双击复制、多选）已实测 |
| 6 | §3 P7 / 附录 D2-I1：v2 必须做「`HttpClient` + SSE 增量推送正文与 reasoning」 | **客户端是整轮阻塞非流式**。`OpenAiCompatibleClient` 用普通 `SendAsync`，无 SSE | 流式是 v1 遗留缺点的改进项，不是迁移红线；当前不影响正确性，只影响首字延迟 |
| 7 | §3 P7：「只读工具 v1 有 16 个，v2 按架构文档扩到 19 个」；附录 D 写「19 个只读工具」 | 实际 **v2 实现 17 个**；v1 源码 `services/ai_tools.py:TOOLS` 实为 **19 个**，另有文档写 16 个 | 三个数字互相打架：`feature-inventory.md:261` 写 16、`ai-plan.md` 写 19、本文写「16 → 19」。**以 v1 源码为准是 19**。v2 少的两个是 `blueprint.owned`（被 `analytics.blueprints` 覆盖）与 `plan.propose_build`（提案机制未做，见 §3 P7） |
| 8 | §6.1 规则 2：「新增代码禁止出现 `"zh"`/`"en"` 字面量」（展示层除外） | `SdeMarketGroupImporter` 仍定义 `EnglishLanguage`/`ChineseLanguage` 常量，`SdeYamlSource.YamlLocalized.Get(lang)` 仍是 `lang == "zh" ? Zh : En` | 部分落地：`SdeItemImporter` / `SdeMarketGroupImporter` 已改走 `SdeLocalizedName.Pick`（整份读成字典，按偏好挑），`SdeYamlSource` 这条旧路径**已无调用方**但代码还在。CI 的 grep 护栏未做 |
| 9 | §6.1 现状盘点表：`SdeItemImporter.ReadLocalizedName` 取 `"en"`/`"zh"` 两个键 | 已改成读取整份语言映射（`SdeLocalizedName`），并处理「`name` 是纯字符串」的老格式（记成 `und`，不猜语言） | §6.1 那张「现状盘点」表是 2026-12-07 的快照，**第 1、2、3 行的风险已消除**，第 4 行（表结构 `en_name`/`zh_name`）按要求保持不动 |
| 10 | §2.4 A4：只有 `user.db` 做版本化迁移；迁移前备份失败则阻断启动 | 无迁移链（见第 1 条），因此这条不变量**当前无对应断言** | 随第 1 条一起补 |
| 11 | §3 P6：「OAuth、钱包、挂单、技能同步」 | 只有 OAuth 完成（授权、令牌加密存取、设置页列角色）；**钱包/挂单/技能同步无 ESI 代码** | 原文把四件事并列，实况只有其中一件 |
| 13 | §3 P3：「指数物化 → 5 个指数，基期 100，篮子成员上限 25%」 | **无任何指数代码**。`market_index_daily` 只出现在 v1 文档里，v2 未实现 | 市场监控页依赖它，两者一起顺延 |
| 12 | §1.2 / §3 P4：「七个导航页」，沿 v1 的 `NAV_TREE` | v2 是**另一套十页**：新增「资产」「传导链」「AI 助手」「设置」四个一级页，**没有** v1 的「市场监控」「合同市场」两页；v1 的「仓库管理」拆成了「库存」+「蓝图库」，v1 的「工业制造」改名「工业计划」 | v1 的设置是 39 个对话框之一，v2 提成了一级页；v1 的市场监控与合同市场在 v2 尚未实现（见 §11.4 第 4 项）。对等判据应按**功能**而非页数比对，否则「10 > 7」会造成已完成两页的错觉 |

### 12.2 与 v1 文档的差异（迁移中发现的定义冲突）

| # | 项 | v1 文档两说 | 裁决 |
| --- | --- | --- | --- |
| 1 | 蓝图表列数 | `README.md:295` 写 13，`feature-inventory.md:243` 写 14 | **14**。`V1TableColumns` 逐字收录 + `TableColumnParityTests` 钉死。文档写 13 是漏数 |
| 2 | 计划表列数 | BL-009 记载文档写 19，代码 20 | **20**（`NUM_COLUMNS`）。注意 `production_plans` 表物理有 **49 列**，跟界面 20 列不是一回事 |
| 3 | 库存表列数 | 各处不一致 | **10**（`InvTableModel._HEADERS`） |
| 4 | `runs=0` 的语义 | `_plan_total_runs` 写 `or 0`；`parent_needs` 写 `or 1` | **两套口径都保留**。核实 v1 源码确认这是 v1 本来就有的分歧（前者为修 bug，后者那条路径从没被报告过）。两处互相 cref 说明，让分歧可见而不是统一掉 |
| 5 | `market_prices` 的列 | 照邻表推断会写成 `average_price`/`max_price` | 实际是 `(type_id, region_id, buy_price, sell_price, adjusted_price…)`。**照邻表推断会在运行时 `no such column`，编译期完全正常** |
| 6 | `reference.db.category` 表 | 47 行名称全为空串 | v1 自己只拿它做存在性检查；v2 改取 `item.zh_group_name` |
| 7 | 蓝图 `wastefactor` 默认值 | 直觉是 0 | **DDL 里是 10**。`COALESCE(wastefactor, 0)` 会让 `ApplyMe` 少算废料、成本系统性偏低 |
| 8 | `procurement_items` 表 | 看似在用 | **死表**：0 行、无建表代码、无读写方（仅测试与 demo 脚本自建） |
| 9 | 可开工反查（`reverse_lookup`） | 文档描述为「按蓝图汇总材料」 | v1 实现直接 JOIN `user_blueprints`，同一张蓝图在多个机库各一份时产生笛卡尔积（本机 200 种蓝图里 129 种是多行，最多一张 38 行）：蓝图 41610 真实 4 种材料却输出 84 种。**v2 已修**（先聚合为每张蓝图一行再 JOIN，ME 取 MAX）。这个 bug 只在多份蓝图时出现，单份时完全看不出来 |
| 10 | AI 工具数量 | 16 / 19 两说 | **19**（v1 源码 `TOOLS` 实数个） |

### 12.3 实现与文档一致但值得记下的地方

- **静态检查守住了分层**：工厂接口误写进 Presentation 时，Infrastructure 引用直接 CS0234，编译器当场拦住。
- **架构护栏是注入验证过的**：三条源码级检查（裸 catch / 硬编码色值 / 写只读库）各故意注入违规后确认会失败，
  且每条带「扫到的文件数 > 0」自检，防止规则因为路径写错而静默空跑。
- **对只读库的写检查需要例外口子**：BL-017 的裁剪必须写 `mkt.price_history`，规则对但需要例外，
  做法是「必须写理由的登记表 + 断言例外文件真实存在」。


---

## 13. 功能对等审计（2026-12-08）

> 一次独立的逐项核对，**结论比预期悲观**，记录在此以免后续再按「模块名对上了」判断完成度。

### 13.1 方法

1. 读本文档附录 C1–C9 的对等清单作为起点；
2. `grep -E '^(async )?def [A-Za-z]'` 扫 v1 的 `services/*.py` + `domain/*.py`，
   抓出 **441 个公开函数 / 59 个模块**（覆盖 v1 全部 75 个 .py 文件）；
3. 把 441 个 snake_case 转 PascalCase，与 v2 全部 4,469 个标识符机器比对 → 77 个命中；
4. 命中的逐个打开确认**是不是空壳**；没命中的用 30+ 组业务关键词二次搜索；
5. 打开核对约 40 个 v2 C# 文件与 15 个 v1 关键文件。

### 13.2 结论：97 项里真正可用的约 27%

| 状态 | 数量 |
| --- | ---: |
| 已迁移 | 26 |
| 部分迁移 | 30 |
| 未迁移 | 37 |
| 有意舍弃 | 4 |

**「部分迁移」这一档是这次审计最重要的贡献**：v2 有若干模块移植完整、
黄金向量全绿，但 `src` 内**零调用方** —— 只被测试引用，界面上没有任何入口。
按「代码在 = 已迁移」判会严重高估完成度。

已确认属于此类（实测 grep：Presentation 层零引用，只在测试二进制里出现）：

| 模块 | 行数 | 状态 |
| --- | ---: | --- |
| `ContractAnalysis`（合同分析） | 807 | 实现完整，**无界面入口**（v1 有 `ContractPage`） |
| `ChildForest` / `PlanDecomposition` / `BomTree` | 1,396 | 同上，计划小窗未做 |
| `ScoringFormulas` | — | 只有制造一套；v1 的 trade / reaction 两套根本不存在 |
| `RigRules` | — | 同上 |

### 13.3 五个 P0 缺口（不补则程序不可日用）

| # | 缺口 | v1 规模 | 影响 | 状态 |
| --- | --- | ---: | --- | --- |
| ① | 行情刷新 `getprices.py` | 888 行 | **v2 原本没有任何代码写价格**，所有 ISK 静默过期 | ✅ **已补**（提交 `0f9f2e4`） |
| ② | 计划执行 `plan_execution.py` | 2,599 行 | 工业页纯只读，`PlanCommands` 只有 CRUD | ⏳ |
| ③ | 计划指标重算 `plan_metrics.py` | 576 行 | 四列利润率不更新 | ⏳ |
| ④ | 评分 trade / reaction 两套 | ~2,450 行 | 只有制造评分 | ⏳ |
| ⑤ | 库存手工写路径 | ~900 行 | `IInventoryQuery` 只有 `ListAll()`，用户不能自己录入 | ⏳ |
| ⑥ | `schema_migrations.py` | 1,015 行 | 零迁移代码，老 `user.db` 接进来会 `no such column` | ⏳ |

**① 的实测证据**（补之前 vs 补之后）：

```
补之前: fetch_time = 2026-12-01（7 天前）  三钛合金 3.96
补之后: fetch_time = 2026-12-08（当天）    三钛合金 2.97
```

三钛合金一周内 −25%，而界面一直显示旧价 —— 所有基于它的成本/利润/估值全部偏高约 33%。

### 13.4 三项最高性价比小活（估 0.5–1 天/项）

| 项 | 价值 |
| --- | --- |
| `user.db` 备份 | 数据安全，迁移链的前置 |
| 设置页「更新价格」按钮 | ✅ 已做（提交 `0f9f2e4`） |
| 单实例互斥锁 | 防两个进程同时写 user 库 |

### 13.5 验证边界（诚实声明）

- 审计工具**未运行 v2 应用**、未做真实点击；页面层面的结论来自源码静态分析；
- 本节的「已补」项另行做过真机点击验证（见提交 `0f9f2e4` 的验证记录）。

