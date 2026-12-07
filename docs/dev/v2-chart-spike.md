# v2 图表库选型 spike（P0 / 折线 + 主题）

> 状态：**调研完成，未实机验证**。2026-12-07 在 worktree 内做纯联网查证（NuGet v3 registration / flatcontainer nuspec、GitHub REST API、各库官方文档），**未执行 dotnet build、未加任何 NuGet 包、未改任何代码**。本文所有版本号、发布日期、依赖关系均为当场拉取的原始数据；性能与观感结论一律留到 §5 真机验证。
> 依据：`docs/dev/v2-migration-plan.md:312`（任务 0.5「图表库 spike（ScottPlot 5 vs LiveCharts2）」，验收=折线 + 均线 + 粒度切换；深浅主题）、`:524`（折线 + 7 日均线 + 粒度切换，**只重画已加载点**）、`:474`（资产折线 5 条）。
> 当前基线：`Directory.Packages.props:9` Avalonia **12.2.1**、`Directory.Build.props:4` `net11.0`、CPM + `RestorePackagesWithLockFile`（`:9-10`）、`TreatWarningsAsErrors=true`（`:13`）。
> 撰写时间：2026-12-07 12:5x（Asia/Shanghai）。**版本数据有保质期**，落地前须按 §6 复验。

## 1. 需求清单

### 1.1 四类图表（量化）

| # | 场景 | 数据规模 | 必做交互 | 出处 |
|---|---|---|---|---|
| C1 | 资产折线（首屏仪表盘） | **5 条线**：总资产 / 挂单金额 / 库存材料 / 运行中产线价值 / 钱包余额；数百点量级（v1 演示库 120 天，见 `demo-data.md:179`） | 图例逐条开关；**四档时间跨度**；7 日均线开关；手动刷新 | `feature-inventory.md:66`、`implementation-notes.md:74-79` |
| C2 | 市场指数折线（大盘） | **5 个指数**（MPI/PPPI/SPPI/CPI/PLEX），**基期 = 100**，逐日点位（v1 物化表每条 200 天，见 `demo-data.md:231`；任务描述给到 1300+ 天） | 粒度切换（7/30/90/180 天）；**只重画已加载点，不重读数据**；7 日均线；滚轮缩放 / 拖拽平移 / Shift 拖选区间统计 | `feature-inventory.md:171`、`module-notes.md:677-679`、`v2-migration-plan.md:524`、`ui-blueprint.md:64` |
| C3 | 价格历史折线（详情面板） | 单物品单区域成交均价，**最长 404 天**（v1 库实测单 `(type,region)` 最多 410 行，见 `backlog.md:503`） | 时间粒度切尾（默认 180）；与成交量副图联动 | `module-notes.md:674-679` |
| C4 | 后续候选 | 柱状图（日成交量）、K 线 | 未排期 | 任务描述；`v2-migration-plan.md:501`（甘特图另属工业页） |

### 1.2 硬性要求（不满足即淘汰）

| # | 要求 | 判定方式 | 出处 / 理由 |
|---|---|---|---|
| H1 | **深浅主题可切换，颜色来自 ThemeRegistry，不得硬编码** | 库必须允许逐条线、坐标轴、网格、图例、背景分别指定颜色，且能在运行时改 | F13（16 键语义色板 + 14 条对比度契约）；`implementation-notes.md:78-79` 明确「颜色在 Python 侧算好下发，QML 不准自己读 Theme」——v2 同样要求消费方只传 token 解析后的色值 |
| H2 | **必须能在 Avalonia 12.2.1 上运行** | 包声明的 Avalonia 依赖能解析到 12.2.1，且不与 `Avalonia.Skia` 的 SkiaSharp 3.x 冲突 | `Directory.Packages.props:9` |
| H3 | **许可允许免费商用**（MIT/Apache 优先；Accelerate 类需 ADR 批准） | `license` 字段 + 无授权运行时依赖 | 任务约束 |
| H4 | **1300 点折线滚动/缩放不卡** | 真机实测 | 任务约束 |

> 补充可见的隐性约束：仓库 `TreatWarningsAsErrors=true`（`Directory.Build.props:13`），**任何在编译期报 CS0619（obsolete-as-error）的第三方 API 用法都无法通过构建**；`RestorePackagesWithLockFile=true`（`:10`）意味着加包会改动 lock 文件，需提交。

## 2. 候选对比表

> 数据采集时间 **2026-12-07**，来源为 NuGet v3 `registration5-semver1`（版本 / 发布日期）与 `flatcontainer/*.nuspec`（依赖 / 许可），以及 GitHub REST API（仓库状态 / 最近提交）。**下载量来自 NuGet 搜索 API 的 `totalDownloads` 累计值**，仅作活跃度旁证。

| 库 | 最新稳定版 | 发布日期 | 目标框架 | 声明的 Avalonia 依赖 | SkiaSharp 依赖 | 许可 | 维护状态（最近提交） | 主题定制方式 | 主要风险 |
|---|---|---|---|---|---|---|---|---|---|
| **ScottPlot.Avalonia** | **5.1.59** | **2026-06-22** | net10.0 / net8.0 | **12.0.0** | 经 ScottPlot 5.1.59 → SkiaSharp **3.119.0** | **MIT** | 仓库活跃，pushed_at 2026-08-15；5.1.59 才加入 Avalonia 12 支持 | 全属性直设：FigureBackground.Color、Axes.Color()、Grid.MajorLineColor、逐 plottable .Color、Palette | 图例**不可交互**（无内置点击开关）；net10/net8 无 net11 专用 TFM（向下兼容）；5.0→5.1 有破坏性升级 |
| **LiveChartsCore.SkiaSharpView.Avalonia** | **2.2.0** | **2026-11-19** | net6.0 / net8.0 / netstandard2.0 | **11.0.0**（官方说明「针对 Avalonia 11 构建，同时跑在 11 和 12」） | **SkiaSharp 2.88.9** | **MIT** | 仓库很活跃，pushed_at 2026-12-03，2.2.0 刚发 | 主题管道完整：AddDarkTheme()/AddLightTheme() 跟随 ActualThemeVariant，AddDefaultTheme(...) 追加自定义规则覆盖调色板 | **SkiaSharp 2.x vs Avalonia 12 的 3.119.4 大版本错配**（§3.2 详述），是最高优先级风险 |
| **Oxyplot.Avalonia** | **2.2.0** | **2026-10-25** | **仅 net10.0** | **12.0.2** | **无**（用 Avalonia Canvas + Path 形状渲染） | **MIT** | 仓库活跃度中等；Avalonia 12 支持 PR #74 于 2026-10-25 合入 | PlotModel 上逐对象设色（TextColor/PlotAreaBorderColor/LineSeries.Color/Legend.*），需自行把 token 映射成 OxyColor | 无 GPU/Skia 路径，**大点量性能是最大疑点**；仓库 issue #17「falling behind OxyPlot.Core」长期开着 |
| **Avalonia 内置绘制（Control.Render + DrawingContext）** | 随 Avalonia **12.2.1**（2026-12-01） | 2026-12-01 | 同主框架 | 无（框架本体） | 经 Avalonia.Skia **3.119.4** | **MIT** | 跟主框架同步 | **完全自由**：颜色由调用方从 ThemePalette 取出后传 Pen/Brush | 全部自己实现：轴刻度、命中测试、缩放、图例交互、性能优化，工作量最大 |
| **Avalonia.Controls.Charts**（官方新库） | 12.3.1 | 2026-10-16 | net9.0 | 12.0.0 | 3.119.3-preview.1.1 | **商业授权（Avalonia Pro）** | — | 集成 Avalonia 主题系统 | **不满足 H3**：需 AvaloniaUILicenseKey，依赖 AvaloniaUI.Licensing；直接淘汰 |
| **MatPlotLibNet.Avalonia** | 1.32.0 | 2026-12-03 | net10.0 | **12.2.1** | **3.119.4** | **MIT** | 仓库很新（2026-04 创建），21 stars，pushed_at 2026-12-03 | 未查到细节 | 生态极新、用户基数小，长期维护性未知；不列入正式候选 |

**淘汰说明**：Avalonia.Controls.Charts 官方文档明示「Charts are available with Avalonia Pro」并要求在 csproj 写 AvaloniaUILicenseKey（https://docs.avaloniaui.net/controls/data-display/charts/ ），与 H3「免费商用」直接冲突，**不进入后续评估**。MatPlotLibNet.Avalonia 版本号与 Avalonia 12.2.1 / SkiaSharp 3.119.4 精确对齐、许可 MIT，但社区规模太小（21 stars、2026-04 才建仓），**列为观察项，不参与结论**。

## 3. 逐个评估（含证据链接）

### 3.1 ScottPlot 5（ScottPlot.Avalonia 5.1.59）

**版本与兼容性（已查证）**
- 最新稳定版 **5.1.59**，发布 **2026-06-22**（NuGet registration v3，包 id `scottplot.avalonia`）。
- nuspec 依赖：`ScottPlot 5.1.59` + `Avalonia 12.0.0` + `Avalonia.Skia 12.0.0`，TFM 为 `net10.0` / `net8.0`。本项目 `net11.0` 可消费 net10.0 资产。
- **这不是一直如此**：`5.1.57` 依赖 Avalonia `11.3.4`、`5.1.58` 依赖 `11.3.4`；**只有 5.1.59 才切到 Avalonia 12**。所以「ScottPlot 支持 Avalonia 12」这句话必须绑定到 **≥ 5.1.59**。
- 对应 PR：ScottPlot #5233「Support Avalonia 12」（2026-05-05 合入，https://github.com/ScottPlot/ScottPlot/pull/5233 ）；5.1.59 release notes 首行即 `Avalonia: Add support for Avalonia 12 (#5233)`（https://github.com/ScottPlot/ScottPlot/releases/tag/5.1.59 ）。
- 曾有一段空窗：issue #5228「Blank display on Avalonia 12」2026-04-09 开（https://github.com/ScottPlot/ScottPlot/issues/5228 ），记录 Avalonia 12 下**白屏**，社区给出的修复路径正是升 SkiaSharp 到 3.119、Avalonia 升到 12、并把 `OnLostFocus(RoutedEventArgs)` 改成 `FocusChangedEventArgs`。**该 issue 至今仍是 open 状态**（虽然修复已随 5.1.59 发布，issue 未被显式关闭）。

**SkiaSharp 对齐（关键优势）**：ScottPlot 5.1.57 的 release notes 明写「Upgrading our SkiaSharp from `2.88` to `3.119`」（https://github.com/ScottPlot/ScottPlot/releases/tag/5.1.57 ）。`ScottPlot 5.1.59` nuspec 依赖 `SkiaSharp 3.119.0`，与 `Avalonia.Skia 12.2.1` 要求的 `SkiaSharp 3.119.4` **同属 3.119 线**，NuGet 取高版本 3.119.4，**不存在跨大版本冲突**。
> 精确表述：这不是「零风险」。ScottPlot 编译期针对的是 3.119.0，运行期跑在 3.119.4 上，属于同一 minor 线内的补丁差异，风险远低于 2.x→3.x 的跨大版本，但**仍需真机确认**（§5.1）。

**能力**：
- 多线图：`myPlot.Add.Scatter(dates, ys)` 加多条，`LegendText` 决定图例项（https://ScottPlot.NET/cookbook/5/AxisAndTicks/DateTimeAxisQuickstart/ ）。
- 时间轴：`myPlot.Axes.DateTimeTicksBottom()`（同上）。
- 7 日均线：官方有 `SimpleMovingAverage`，cookbook 直接演示 SMA 叠加（https://ScottPlot.NET/cookbook/5/Finance/FinanceSma/ ）。
- 柱状图 / K 线：`Add.Bar`、`Add.Candlestick(prices)`（https://ScottPlot.NET/cookbook/5/Finance/Candlestick/ ）——C4 两项都有现成支持。
- 大点量：官方 Signal 图宣称「interactively display millions of data points in real time」（https://ScottPlot.NET/cookbook/5/ScottPlotQuickstart/SignalPerformance/ ），但**这是 Signal 专用类型**；C1–C3 走的是 Scatter 折线，两者渲染路径不同，**该数字不能直接外推到本场景**。

**主题定制**：全部是公开属性。`FigureBackground.Color`、`DataBackground.Color`、`Grid.MajorLineColor`、`Axes.Color(...)`，逐 plottable `.Color`，调色板 `myPlot.Palette`（https://scottplot.net/cookbook/5.0/Styling/ ）。映射到 ThemeRegistry 的 16 个 token 就是一组属性赋值，**不引入第二套主题系统**，不覆盖 Fluent2，也不与 F13 的对比度契约冲突。

**风险 / 限制**：
1. **图例不可交互**。官方 cookbook 的 Legend 分类只有快速开始、RTL、手动项、样式、Marker 覆盖、方向、换行、多图例、外部图例等（https://scottplot.net/cookbook/5.0/Legend/ 、https://ScottPlot.NET/cookbook/5/Legend/LegendOutside/ ），**没有任何「点击图例切换某条线可见」的条目**——图例是画出来的图元，不是控件。C1「图例可开关」需自己在图例区域做命中测试，或干脆在图外用 Avalonia 复选框实现显隐（`IPlottable.IsVisible`，ScottPlot 5.1.59 的 `IPlottable` 接口属性，见 https://github.com/ScottPlot/ScottPlot/blob/5.1.59/src/ScottPlot5/ScottPlot5/Interfaces/IPlottable.cs ）。
2. **发布节奏偏慢**：最新稳定版 5.1.59 发布于 2026-06-22，距本文写作（2026-12-07）约 5.5 个月未发新版；仓库 main 分支最近一次提交为 2026-08-15（约 4 个月前）。属于「稳定但慢」，不是「废弃」，但升级响应速度需纳入考量。
3. net10.0 / net8.0 无 net11 专用资产（一般无碍，属未验证项）。
4. 5.0 → 5.1 是破坏性升级（`SKPaint` → `ScottPlot.Paint`，见 5.1.57 release notes）；`TreatWarningsAsErrors=true` 下需留意后续版本的 obsolete 告警。

### 3.2 LiveCharts2（LiveChartsCore.SkiaSharpView.Avalonia 2.2.0）

**版本与兼容性（已查证）**
- 最新稳定版 **2.2.0**，发布 **2026-11-19**（NuGet registration v3，包 id `livechartscore.skiasharpview.avalonia`）。
- nuspec 依赖：`LiveChartsCore.SkiaSharpView 2.2.0` + **`Avalonia 11.0.0`** + `Avalonia.Skia 11.0.0`；TFM `net6.0` / `net8.0` / `netstandard2.0`。
- 2.2.0 release notes 原文：「**Avalonia: one package for Avalonia 11 and 12.** The package is still built against Avalonia 11.0.0 and runs on 11 and 12.」（https://github.com/Live-Charts/LiveCharts2/releases/tag/2.2.0 ）——**这是运行时兼容声明，不是编译期依赖对齐**。
- 这条路走得并不轻松：issue #2117（2026-03-17 开，2026-11-19 关，https://github.com/Live-Charts/LiveCharts2/issues/2117 ）记录 Avalonia 12 下启动即崩 `System.MissingFieldException: Field not found: 'Avalonia.Input.Gestures.PinchEvent'`。中间约 8 个月只能靠 `2.1.0-dev-*` 预发布版过渡；维护者 2026-05-05 要求改用 `2.1.x` 预发布版，并在 2026-06-19 确认 `2.0.5` 仍有该问题；直到 **2.2.0（2026-11-19）才稳定**。
- **SkiaSharp 冲突是本候选的核心风险**：`LiveChartsCore.SkiaSharpView 2.2.0` nuspec 依赖 **`SkiaSharp 2.88.9`**，而 `Avalonia.Skia 12.2.1` 依赖 **`SkiaSharp 3.119.4`**。两包都只写下界（无上界），按 NuGet 的「lowest applicable version」+「direct-dependency-wins」规则，最终解析为**单个 `SkiaSharp 3.119.4`**（https://learn.microsoft.com/en-us/nuget/concepts/dependency-resolution ）。也就是说：**LiveCharts 会被迫跑在它没有声明支持的 SkiaSharp 3 上**。
- 该风险并非纯理论：issue #2117 中用户 @BlakGhost 用 `2.1.0-dev-798` + Avalonia 12 时崩在 `SkiaSharp.HarfBuzz.SKShaper.Shape` 的 `MethodAccessException`；维护者回复这「通常意味着 SkiaSharp 与 SkiaSharp.HarfBuzz 版本不匹配」（同 issue 评论）。
- 我核对了 SkiaSharp 主干源码：`SKShaper.Shape(string, SKPaint)` 在 v3 中已被标注 **`[Obsolete("Use Shape(string text, SKFont font) instead.", error: true)]`**，即**编译期报错**（https://github.com/mono/SkiaSharp/blob/main/source/SkiaSharp.HarfBuzz/SkiaSharp.HarfBuzz/SKShaper.cs ）。LiveCharts 现版本仍走 `using SkiaSharp.HarfBuzz;`（其 `DrawingTextExtensions.cs`，https://github.com/Live-Charts/LiveCharts2/blob/master/src/skiasharp/LiveChartsCore.SkiaSharp/Drawing/DrawingTextExtensions.cs ）。**LiveCharts 的预编译产物在 SkiaSharp 3 下能否正常运行，本次无法仅凭静态资料判定**——必须真机 build + 运行验证（§5.1）。
- 另注：LiveCharts 仓库 master 的 `Directory.Build.props` 已声明 `MinSkiaSharpVersion=2.88.9` / `LatestSkiaSharpVersion=3.119.2`（https://github.com/Live-Charts/LiveCharts2/blob/master/Directory.Build.props ），说明上游**已意识到** SkiaSharp 3 并在其他视图包使用 3.119.2，但 **Avalonia 视图包这一路仍锁 2.88.9**。

**能力（相对占优）**：
- C1「图例可开关」有原生支点：`IsVisible` 控制显隐、`IsVisibleAtLegend` 控制是否留在图例（https://livecharts.dev/docs/avalonia/2.2.0/samples.general.visibility ）；官方还有自定义图例 `SKDefaultLegend` / `GetLayout()` 的样例（https://livecharts.dev/docs/avalonia/2.2.0/samples.general.templatedLegends ）。
- 时间轴：`DateTimeAxis(TimeSpan.FromDays(1), date => date.ToString(...))`，配合 `DateTimePoint`（https://livecharts.dev/docs/avalonia/2.2.0/samples.axes.dateTimeScaled ）。
- 主题：`AddDarkTheme()` / `AddLightTheme()`，Avalonia 下跟随 `ActualThemeVariant` 自动切换；`AddDefaultTheme(customRules)` 的自定义规则**后于**默认规则执行以覆盖调色板（https://livecharts.dev/docs/avalonia/2.2.0/Overview.Themes ）。

**风险 / 限制**：
1. **SkiaSharp 大版本错配（P0 风险，见上）**——直接威胁 H2，是四个候选里唯一「依赖树不自洽」的一个。
2. 只提供 net6.0 / net8.0 / netstandard2.0 资产，无 net10/net11 资产。
3. 内置动画默认开启，大数据量下动画本身可能成为卡顿源（需实测，§5.2）。
4. issue #486「High performance series」自 2022-05-21 开至今仍 open（https://github.com/Live-Charts/LiveCharts2/issues/486 ），高性能系列长期依赖社区付费版；1300 点虽不大，但 C2 若日后扩到数万点会碰到这条天花板。

### 3.3 OxyPlot（Oxyplot.Avalonia 2.2.0）

**版本与兼容性（已查证）**
- 最新稳定版 **2.2.0**，发布 **2026-10-25**；nuspec **只提供 `net10.0`** 一个 TFM，依赖 `Avalonia 12.0.2` + `OxyPlot.Core 2.2.0`，**不带任何 SkiaSharp 依赖**。
- Avalonia 12 支持来自 PR #74「added support for avalonia 12」，2026-10-25 合入（https://github.com/oxyplot/oxyplot-avalonia/pull/74 ）。PR 说明提到 Avalonia 12 的破坏性变更（compiled bindings、内部属性、新的 diagnostics 基础设施），并要求使用方 **net8.0+**。
- 版本历史很稀疏：`Oxyplot.Avalonia` 在 NuGet 上总共只有 **6 个版本**，2.1.0（2022-12-14）之后直到 2.2.0（2026-10-25）才再发稳定版，**中间近 4 年空窗**。

**渲染路径（决定性差异）**：OxyPlot.Avalonia 的 `PlotBase` 走 `CanvasRenderContext`，用 Avalonia 的 `Canvas` + `Path` 等**形状（Shape）**绘制，而不是 Skia 画布（https://github.com/oxyplot/oxyplot-avalonia/blob/master/Source/OxyPlot.Avalonia/CanvasRenderContext.cs ）。好处是**彻底绕开 SkiaSharp 版本问题**，H2 天然满足；代价是每个图元都成为可视树节点，大点量下开销显著。仓库 #71「[wip] implement SkiaSharp PlotViews」自 2024-08-07 起一直是 open（https://github.com/oxyplot/oxyplot-avalonia/pull/71 ），说明 Skia 路径**至今未落地**。
- 另有一条公开性能 issue：`LineSeries has bad performance with large amount of data due to aliased=false`（#1286，2019-02-20 开、2025-11-17 仍有更新，https://github.com/oxyplot/oxyplot/issues/1286 ），指出 `aliased=false` 被硬编码，需写派生类绕开。

**能力**：多线图、`DateTimeAxis`、`Legend` 都是成熟 API；`PlotModel` 上逐对象设色，可完整映射 16 个 token。

**风险 / 限制**：
1. **性能是最大不确定项**——形状渲染 + `aliased=false` 硬编码，1300 点 × 5 条的缩放流畅度**必须实测**（§5.2），这直接决定 H4 是否成立。
2. 长期维护落后：issue #17「OxyPlot-Avalonia is falling behind OxyPlot.Core」（2020-05-26 开、至今 open，https://github.com/oxyplot/oxyplot-avalonia/issues/17 ）。
3. 只有 net10.0 单 TFM（本项目 net11.0 可用，但升级路径没有回退空间）。
4. 近 4 年才发一个稳定版，与 Avalonia 主线脱节的风险高。

### 3.4 Avalonia 内置绘制（Control.Render + DrawingContext）——兜底

**能力（官方文档已查证）**：任何 Control 都可重写 `Render(DrawingContext)`，DrawingContext 提供 `DrawRectangle`、`DrawEllipse`、`DrawLine`、`DrawGeometry`、`DrawText`、`DrawImage`、`DrawGlyphRun`，配 `PushClip` / `PushOpacity` / `PushTransform` 管理状态，数据变化时调 `InvalidateVisual()` 请求重绘（https://docs.avaloniaui.net/docs/graphics-animation/custom-rendering ）。
- 折线只需构造 `StreamGeometry` 后一次 `DrawGeometry(null, pen, geometry)`；颜色直接取自 `ThemePalette["PRIMARY"]` 等 token，**H1 天然满足**（零抽象层，结构上没有硬编码的机会）。
- 无第三方依赖 → 无 SkiaSharp 版本冲突 → **H2 必然满足**；MIT → **H3 满足**。
- 性能上界最高且完全可控（可自行点抽稀），1300 点对一次路径绘制微不足道。

**风险 / 限制**：
1. **工作量最大**：轴刻度算法、nice_range、时间轴格式化、图例渲染 + 命中测试、滚轮缩放 / 拖拽平移 / 区间选择、tooltip 全部自研。v1 已有可复用的纯函数（docs/dev/implementation-notes.md:75-77 提到的 nice_range / axis_values / map_values / pick_indices），可显著降低 C1–C3 的实现成本——但这是**移植工作量**，不是零成本。
2. 命中测试、无障碍、DPI 缩放都要自己处理（§5.4）。
3. 无现成的 K 线组件（C4 需自绘；柱状图自绘成本低）。

### 3.5 已淘汰 / 观察候选

- **Avalonia.Controls.Charts 12.3.1**：nuspec 依赖 `AvaloniaUI.Licensing 3.0.7`，官方文档要求 `AvaloniaUILicenseKey` 且明示「Charts are available with Avalonia Pro」（https://docs.avaloniaui.net/controls/data-display/charts/ ）。**违反 H3，直接淘汰**。
- **MatPlotLibNet.Avalonia 1.32.0**：MIT、依赖 `Avalonia 12.2.1` + `SkiaSharp 3.119.4`（版本对齐最漂亮），但仓库 2026-04-04 才建、21 stars、仅 net10.0——**观察项**，若首选与备选都翻车可回头评估。

## 4. 结论与建议

### 4.1 推荐

- **首选：ScottPlot.Avalonia 5.1.59 + 自建图例控件**
- **备选：Avalonia 内置绘制（Control.Render + DrawingContext），移植 v1 几何纯函数**
- **暂不推荐：LiveCharts2 2.2.0**（在 SkiaSharp 3 冲突被真机排除之前）
- **不推荐：OxyPlot 2.2.0**（性能未证 + 维护节奏脱节）、**Avalonia.Controls.Charts**（商业授权，硬性违规）

### 4.2 理由（每条落到证据）

1. **H2 是现在就能判定的硬门槛，ScottPlot 是四条候选里唯一「依赖树自洽」的**：`ScottPlot.Avalonia 5.1.59` → `Avalonia 12.0.0` + `Avalonia.Skia 12.0.0`，且 `ScottPlot 5.1.59` → `SkiaSharp 3.119.0`，与 `Avalonia.Skia 12.2.1` 的 `SkiaSharp 3.119.4` 同属 3.119 线，NuGet 取 3.119.4 即可，**不依赖任何跨大版本假设**。LiveCharts 则要求「把 SkiaSharp 2.88.9 编译出的二进制跑在 3.119.4 上」，属**未声明支持的组合**（§3.2）。
2. **H1 满足且最省事**：ScottPlot 的主题就是一组公开属性赋值，16 个 token 可一一映射，不引入第二套主题系统，不覆盖 Fluent2，不与 F13 的对比度契约冲突。
3. **能力覆盖 C1–C4**：多线（多条 Add.Scatter）、时间轴（DateTimeTicksBottom）、7 日均线（Finance.SimpleMovingAverage）、柱状图（Add.Bar）、K 线（Add.Candlestick）都有官方 cookbook 条目。
4. **H3 满足**：MIT。
5. **兜底路线确定可走**：内置绘制无版本风险、无许可风险，且有 v1 几何纯函数可移植；唯一代价是工作量，而这部分工作量**在 C1–C3 阶段无论如何都要付**（图例交互、区间统计、tooltip 等展示层逻辑没有哪个库能直接复用）。

### 4.3 为什么不是 LiveCharts（必须说清）

单看功能，LiveCharts 对 C1 的「图例开关」支持**明显优于 ScottPlot**（`IsVisible` + `IsVisibleAtLegend` 是原生语义，ScottPlot 必须自建）。但：
- 它直到 **2026-11-19** 才补齐 Avalonia 12 的运行时兼容（此前约 8 个月只能靠 dev 预发布版），
- 且 Avalonia 视图包**至今仍锁 SkiaSharp 2.88.9**，
- 而 SkiaSharp 3 已把 LiveCharts 依赖的 `SKShaper.Shape(string, SKPaint)` 标为**编译期错误**，「直接可用」的确定性明显低于 ScottPlot。

> 措辞边界：这是**风险排序**，不是「LiveCharts 一定跑不起来」。它完全可能在真机上正常工作（上游声称 2.2.0 + Avalonia 12 测试通过）。**若 §5.1 实测显示 LiveCharts 在 SkiaSharp 3.119.4 下功能与性能均正常，其图例交互优势应被重新计入，首选可以翻转。**

### 4.4 为什么不是 OxyPlot

OxyPlot 的诱人之处是**完全没有 SkiaSharp 依赖**（形状渲染），H2 无风险。但代价正好落在最难提前回答的两个要求上：
- **H4 性能未知**：形状渲染 + `aliased=false` 硬编码（#1286），1300 点 × 5 条的缩放表现**没有任何公开数据支持**。
- **维护节奏**：近 4 年才发一个稳定版（2.1.0 → 2.2.0），且「落后于 Core」的 issue 挂了 5 年多（#17）。

如果 §5.2 实测发现 ScottPlot 的 Scatter 折线在 1300 点 × 5 条下不达标，而 OxyPlot 反而达标，**备选顺序应改为 OxyPlot**——本文据现有证据无法排除这种情况，故列为待验证。

### 4.5 证据不足之处（不掩饰）

1. **没有任何性能数字是本机实测的**。上文引用的「millions of data points」「100k points 变慢」都是**他人 / 官方声明**，不构成本项目的性能结论。
2. **两个非主流候选（`Avalonia.Controls.Charts`、`MatPlotLibNet.Avalonia`）只核了版本与发布日期**，未逐条阅读其文档与源码，故未给出更细的能力评估（它们分别因商业授权与生态规模被淘汰 / 列为观察项，不影响结论）。
3. **LiveCharts 在 SkiaSharp 3 下的运行时行为未验证**——静态可见的只有 `[Obsolete(error:true)]` 这一编译期事实，运行时能否正常工作无法从文档推断。
4. **OxyPlot 在 1300 点规模下的帧率未验证**。
5. 各库**中文渲染 / 字体回退**未验证（v2 界面是中文，坐标轴与图例都含中文）。
6. **结论依赖版本快照**：本文所有判断以 2026-12-07 的版本为准（见 §6 复验清单）。

## 5. 待验证项（必须真机跑，本次一项都没跑）

> 前提：本 spike **不允许加 NuGet 包、不允许 build**，以下全部是**留给下一阶段**的验证清单，**不是已完成的工作**。

### 5.1 依赖能否解析并运行（阻塞级，先做）

1. 在**独立试验分支**（不改主线 CPM、不改 Directory.Packages.props）新建最小 Avalonia 12.2.1 项目，分别引用 ScottPlot.Avalonia 5.1.59 / LiveChartsCore.SkiaSharpView.Avalonia 2.2.0 / Oxyplot.Avalonia 2.2.0。
2. 对每个项目跑 `dotnet list package --include-transitive`，**记录 SkiaSharp 与 SkiaSharp.HarfBuzz 的最终解析版本**（这是本文最关键的待验事实）。
3. **重点验 LiveCharts**：能否在 SkiaSharp 3.119.4 下启动不抛 `MethodAccessException` / `MissingFieldException`，以及含中文的文字是否正常渲染。
4. **验 ScottPlot**：Avalonia 12.2.1 下不出现 issue #5228 的白屏；`net11.0` 消费 `net10.0` 资产正常。
5. 注意仓库 `TreatWarningsAsErrors=true`（Directory.Build.props:13）：任何第三方 obsolete API 触发的告警都会中断构建，需确认各库无此问题。
6. 记录 lock 文件（`RestorePackagesWithLockFile=true`）的变更内容。

### 5.2 渲染性能（H4）

7. 1300 点 × 5 条线，测：首次渲染耗时、**连续滚轮缩放 60 次**的平均帧时间、拖拽平移的帧率、7 日均线开关的重绘耗时。
8. C2「粒度切换只重画已加载点」验证：切粒度时**不得重读数据库**（用计数器或日志断言），且切换后首帧在一帧预算内。
9. 放大到 5000 点 × 5 条线做余量测试（防止 C2 的 1300+ 天以后变长）。
10. 对照 F9 的表格基线口径（首屏 5.1–6.4 ms、键控刷新 23–27 ms）建立可比的图表基线数字。

### 5.3 主题切换（H1）

11. `eve-night` ↔ `eve-daylight` 运行时切换：背景、网格线、坐标轴文字、图例文字、5 条线全部随动，**切换后无残留旧色**。
12. 逐项对照 F13 的 14 条对比度契约，确认图表**内部元素**（尤其浅色主题下的网格线与次要刻度）也达标——现有 ContrastContract 只覆盖 token 对，**未覆盖图表内部派生色**，这是契约本身的缺口。
13. 确认实现里**没有硬编码十六进制色**（对齐 v2-migration-plan.md:314 计划的「AXAML 十六进制色扫描」护栏）。

### 5.4 DPI 缩放与其他

14. 125% / 150% / 200% 缩放下线条粗细、文字清晰度、命中精度（ScottPlot 的 `DisplayScale` 走 `DetectDisplayScale()`，需实测）。
15. 窗口从 1180×760 拖到最大化 / 最小化再恢复，图表是否正确重绘。
16. 图例开关若自建：验证点击命中区域、键盘可达性与无障碍名称。
17. 关窗时图表对象是否正确释放（LiveCharts 2.2.0 release notes 提到 #2417「卸载时渲染线程仍绘制导致访问冲突」的历史修复，见 https://github.com/Live-Charts/LiveCharts2/releases/tag/2.2.0 ）。

## 6. 复验清单（版本会变）

落地前重新确认以下事实，任一变化都可能推翻 §4：

- [ ] `ScottPlot.Avalonia` 是否已发新版本；其 nuspec 的 `Avalonia` 与 `SkiaSharp` 依赖是否仍分别不低于 12.0.0 / 3.119.x
- [ ] `LiveChartsCore.SkiaSharpView.Avalonia` 是否已把 `SkiaSharp` 依赖升到 3.x（**若升了，§4.3 的风险排序需重估，首选可能翻转**）
- [ ] `Avalonia` 是否已发 12.2.x 之后的新版；其 `Avalonia.Skia` 的 SkiaSharp 依赖是否变化
- [ ] `Oxyplot.Avalonia` #71（SkiaSharp PlotViews）是否合入
- [ ] ScottPlot #5228（Avalonia 12 白屏）是否已关闭
- [ ] 本仓库 `Directory.Packages.props` 中 Avalonia 版本是否仍为 12.2.1

## 附录：证据索引

| 事实 | 来源 |
|---|---|
| ScottPlot.Avalonia 5.1.59 / 2026-06-22 | `https://api.nuget.org/v3/registration5-semver1/scottplot.avalonia/index.json` |
| ScottPlot.Avalonia 5.1.59 依赖 Avalonia 12.0.0、TFM net10/net8 | `https://api.nuget.org/v3-flatcontainer/scottplot.avalonia/5.1.59/scottplot.avalonia.nuspec` |
| ScottPlot.Avalonia 5.1.57 / 5.1.58 依赖 Avalonia 11.3.4 | 对应版本 nuspec |
| ScottPlot 5.1.59 release notes（含 #5233 Avalonia 12） | https://github.com/ScottPlot/ScottPlot/releases/tag/5.1.59 |
| ScottPlot 5.1.57 release notes（SkiaSharp 2.88→3.119） | https://github.com/ScottPlot/ScottPlot/releases/tag/5.1.57 |
| ScottPlot #5233 支持 Avalonia 12 | https://github.com/ScottPlot/ScottPlot/pull/5233 |
| ScottPlot #5228 Avalonia 12 白屏（open） | https://github.com/ScottPlot/ScottPlot/issues/5228 |
| LiveCharts 2.2.0 / 2026-11-19 | `https://api.nuget.org/v3/registration5-semver1/livechartscore.skiasharpview.avalonia/index.json` |
| LiveCharts Avalonia 包依赖 Avalonia 11.0.0 | `https://api.nuget.org/v3-flatcontainer/livechartscore.skiasharpview.avalonia/2.2.0/livechartscore.skiasharpview.avalonia.2.2.0.nuspec` |
| LiveCharts 核心依赖 SkiaSharp 2.88.9 | `https://api.nuget.org/v3-flatcontainer/livechartscore.skiasharpview/2.2.0/livechartscore.skiasharpview.2.2.0.nuspec` |
| LiveCharts 2.2.0 release notes（针对 Avalonia 11 构建、兼容 12） | https://github.com/Live-Charts/LiveCharts2/releases/tag/2.2.0 |
| LiveCharts #2117 Avalonia 12 兼容过程 | https://github.com/Live-Charts/LiveCharts2/issues/2117 |
| LiveCharts #486 高性能系列（open） | https://github.com/Live-Charts/LiveCharts2/issues/486 |
| LiveCharts 显隐与图例 | https://livecharts.dev/docs/avalonia/2.2.0/samples.general.visibility |
| LiveCharts 自定义图例 | https://livecharts.dev/docs/avalonia/2.2.0/samples.general.templatedLegends |
| LiveCharts 日期轴 | https://livecharts.dev/docs/avalonia/2.2.0/samples.axes.dateTimeScaled |
| LiveCharts 主题 | https://livecharts.dev/docs/avalonia/2.2.0/Overview.Themes |
| LiveCharts MinSkiaSharpVersion=2.88.9 | https://github.com/Live-Charts/LiveCharts2/blob/master/Directory.Build.props |
| LiveCharts 使用 SkiaSharp.HarfBuzz | https://github.com/Live-Charts/LiveCharts2/blob/master/src/skiasharp/LiveChartsCore.SkiaSharp/Drawing/DrawingTextExtensions.cs |
| Oxyplot.Avalonia 2.2.0 / 2026-10-25，仅 net10.0，依赖 Avalonia 12.0.2 | `https://api.nuget.org/v3-flatcontainer/oxyplot.avalonia/2.2.0/oxyplot.avalonia.nuspec` |
| OxyPlot Avalonia 12 PR #74 | https://github.com/oxyplot/oxyplot-avalonia/pull/74 |
| OxyPlot 用 Canvas/Path 形状渲染 | https://github.com/oxyplot/oxyplot-avalonia/blob/master/Source/OxyPlot.Avalonia/CanvasRenderContext.cs |
| OxyPlot #71 SkiaSharp PlotView（未合入） | https://github.com/oxyplot/oxyplot-avalonia/pull/71 |
| OxyPlot #17 落后于 Core（open） | https://github.com/oxyplot/oxyplot-avalonia/issues/17 |
| OxyPlot #1286 LineSeries 大数据性能 | https://github.com/oxyplot/oxyplot/issues/1286 |
| Avalonia 12.2.1 / 2026-12-01 | `https://api.nuget.org/v3/registration5-semver1/avalonia/index.json` |
| Avalonia.Skia 12.2.1 依赖 SkiaSharp 3.119.4 | `https://api.nuget.org/v3-flatcontainer/avalonia.skia/12.2.1/avalonia.skia.nuspec` |
| Avalonia 12 破坏性变更 | https://docs.avaloniaui.net/docs/avalonia12-breaking-changes |
| Avalonia DrawingContext 自定义渲染 | https://docs.avaloniaui.net/docs/graphics-animation/custom-rendering |
| SkiaSharp 3 中 SKShaper.Shape(string, SKPaint) 为 error:true | https://github.com/mono/SkiaSharp/blob/main/source/SkiaSharp.HarfBuzz/SkiaSharp.HarfBuzz/SKShaper.cs |
| NuGet 依赖解析规则 | https://learn.microsoft.com/en-us/nuget/concepts/dependency-resolution |
| Avalonia.Controls.Charts 12.3.1 / 2026-10-16（首个版本 12.0.0 / 2026-05-12） | `https://api.nuget.org/v3/registration5-gz-semver2/avalonia.controls.charts/index.json` |
| MatPlotLibNet.Avalonia 1.32.0 / 2026-12-03 | `https://api.nuget.org/v3/registration5-semver1/matplotlibnet.avalonia/index.json` |
| Avalonia.Controls.Charts 需 Avalonia Pro 授权 | https://docs.avaloniaui.net/controls/data-display/charts/ |
| ScottPlot 主题/调色板 | https://scottplot.net/cookbook/5.0/Styling/ |
| ScottPlot 图例（无交互切换） | https://scottplot.net/cookbook/5.0/Legend/ |
| ScottPlot 日期轴 | https://ScottPlot.NET/cookbook/5/AxisAndTicks/DateTimeAxisQuickstart/ |
| ScottPlot SMA | https://ScottPlot.NET/cookbook/5/Finance/FinanceSma/ |
| ScottPlot K 线 | https://ScottPlot.NET/cookbook/5/Finance/Candlestick/ |
| ScottPlot Signal 性能声明 | https://ScottPlot.NET/cookbook/5/ScottPlotQuickstart/SignalPerformance/ |
| 仓库内需求出处 | docs/dev/feature-inventory.md:66 / :171、module-notes.md:677-679、implementation-notes.md:74-79、v2-migration-plan.md:312 / :474 / :524 |

---

**本次未做**：未执行 `dotnet build`、未添加任何 NuGet 包、未修改任何代码文件、未做真机性能与主题实测。本文只新增 `docs/dev/v2-chart-spike.md` 一个文件。
