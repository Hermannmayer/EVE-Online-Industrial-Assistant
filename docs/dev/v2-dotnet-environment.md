# v2 编译与运行环境（C# + Avalonia）

> 2026-12-07 搭建并实测通过。技术栈依据 `C# + Avalonia 架构设计与重构路线`（草案 v2）。
> 本文只负责「能不能编、能不能跑、怎么跑」；领域口径与重构路线见架构文档。

## 1. 一键上手

```powershell
# 编译（Debug）
powershell -ExecutionPolicy Bypass -File .\build.ps1

# 编译 + 跑测试
powershell -ExecutionPolicy Bypass -File .\build.ps1 -Test

# 启动（用已编译产物）
powershell -ExecutionPolicy Bypass -File .\run.ps1

# 发布成 self-contained 目录（用户机器不需要装 .NET）
powershell -ExecutionPolicy Bypass -File .\publish.ps1
# 产物：artifacts\app\EveMerchant.exe，双击即可运行
```

> `run.ps1` 会自动设置 `DOTNET_ROOT` 指向用户级 SDK 目录；框架依赖版 exe 直接双击会因为找不到运行时弹「需要安装 .NET」。要发给别人用，走 `publish.ps1` 的自包含产物。

不想用脚本也可以直接用 SDK：

```powershell
$env:DOTNET = "$env:LOCALAPPDATA\Microsoft\dotnet-eve\dotnet.exe"
& $env:DOTNET build EveMerchant.sln -c Debug
& $env:DOTNET test EveMerchant.sln -c Debug
```

## 2. 已安装的工具链

| 组件 | 版本 | 位置 / 说明 |
| --- | --- | --- |
| .NET SDK | **11.0.100** | `%LOCALAPPDATA%\Microsoft\dotnet-eve`（用户级安装，**不需要管理员**，不改进系统 PATH） |
| .NET 运行时 | 11.0.0 | 随 SDK 同目录（Microsoft.NETCore.App / WindowsDesktop.App / AspNetCore） |
| 系统自带 .NET | 8.0.428（已 EOL） | `C:\Program Files\dotnet`，本项目不用它 |
| Avalonia | **12.2.1** | NuGet：Avalonia / Avalonia.Desktop / Avalonia.Themes.Fluent2 / Avalonia.Headless(.XUnit) |
| MVVM | CommunityToolkit.Mvvm 8.4.2 | 源生成器 + `[ObservableProperty]` partial 属性 |
| 运行时扩展 | Microsoft.Extensions.* 11.0.0 | DI 与 Logging |
| 测试 | xUnit v3 **3.2.2** + xunit.runner.visualstudio 3.1.5 + Microsoft.NET.Test.Sdk 18.12.0 | 三档测试项目 |
| 架构测试 | NetArchTest.Rules 1.3.2 | 依赖方向守卫 |

重装 SDK（如需换机器）：

```powershell
Invoke-WebRequest https://dot.net/v1/dotnet-install.ps1 -OutFile $env:TEMP\dotnet-install.ps1
& $env:TEMP\dotnet-install.ps1 -Channel 11.0 -InstallDir "$env:LOCALAPPDATA\Microsoft\dotnet-eve" -NoPath
```

> 版本全部写在 `Directory.Packages.props`（Central Package Management），SDK 版本写在 `global.json`（`rollForward: latestFeature`）。升级是单独的提交。

## 3. 解决方案结构

```
EveMerchant.sln
Directory.Build.props / Directory.Packages.props / .editorconfig / global.json
src/
  Eve.Kernel          强类型 ID、Isk、IClock（无任何包依赖）
  Eve.Domain          纯函数：舍入策略等（P1 填充公式、BOM、评分……）
  Eve.Application     用例与端口：ChangeTopic / IChangeFeed（P2 填查询）
  Eve.Infrastructure  AppPaths（数据目录）、FileLoggerProvider（滚动文件日志）
  Eve.AI              占位（P7）
  Eve.Presentation    ViewModelBase、NavigationItem、MainWindowViewModel（**不引用 Avalonia**）
  Eve.Desktop         Avalonia 视图、主题 token、DI 组合根、崩溃处理（唯一引用全部项目的地方）
tests/
  Eve.Domain.Tests            19 个用例（Isk 格式化/解析、舍入）
  Eve.Architecture.Tests      3 个用例（Presentation 不引 Avalonia、Domain 不引基础设施、Application 不反向依赖）
```

引用方向（只许向下）：`Desktop → Presentation → Application → Domain → Kernel`；`Infrastructure` 与 `AI` 实现/使用 Application，`Desktop` 作为组合根引用全部。

## 4. 构建策略（已生效）

- **CPM**：所有版本集中在 `Directory.Packages.props`，`.csproj` 里不写版本号。
- **锁文件**：`RestorePackagesWithLockFile=true`，各项目的 `packages.lock.json` 入库；还原结果与锁文件不一致即失败（架构文档 §12 第 1 条）。
- **Nullable 开启**、`LangVersion=latest`（.NET 11 默认 C# 15）。
- **编译器警告 = 错误**：`TreatWarningsAsErrors=true`；分析器（CA 系列）默认只警告：`CodeAnalysisTreatWarningsAsErrors=false`。后续按模块逐条提升为阻断。
- **编译绑定默认开启**：`AvaloniaUseCompiledBindingsByDefault=true`，所有 AXAML 声明 `x:DataType`。
- **测试分档**走目录（`tests/Eve.Domain.Tests`、`Eve.Architecture.Tests`、`Eve.Desktop.HeadlessTests`），不用 `[Trait]` 标记，避免旧版「带标记的文件根本没被收集」的假绿。

## 5. 本次实测结果（2026-12-07）

| 项 | 结果 |
| --- | --- |
| `dotnet build EveMerchant.sln -c Debug` | 成功，10 个项目，0 错误 |
| `dotnet test` | **22 个用例全部通过**（19 领域 + 3 架构） |
| GUI 启动 | 自包含版 `EveMerchant.exe` 启动成功：窗口 1180×760，日志写入 `%LOCALAPPDATA%\EveMerchant\logs\`，数据目录按设计创建 |
| `dotnet publish -r win-x64 --self-contained -p:PublishReadyToRun=true` | 成功，`artifacts/app/EveMerchant.exe` 可直接双击运行 |
| 本机是否需要 MSVC / Windows SDK | **不需要**：Avalonia 走托管代码 + SkiaSharp 预编译原生库 |
| 是否需要管理员权限 | **不需要**（SDK 装在用户目录） |

## 6. 与架构文档的偏差 / 待决

1. **Avalonia 12.2.1** 与文档一致，`Fluent2Theme` 已作为基底；但 `Avalonia.Diagnostics`（F12 开发者工具）目前没有 12.x 版本，**暂未接入**调试工具包。
2. **数据目录**（架构文档 §15 第 5 项，ADR 未定）：当前两种模式都实现——exe 旁存在 `portable.flag` 则便携，否则 `%LOCALAPPDATA%\EveMerchant`；也可用环境变量 `EVE_DATA_DIR` 覆盖。终选需一条 ADR。
3. **崩溃处理**：已挂 AppDomain / TaskScheduler / Dispatcher 三类未处理异常，写 `crashes/crash-*.txt` 并记日志；**可见对话框尚未实现**。
4. **主题**：深色 "EVE 夜航" 语义 token 已建立（Surface0-3 / Border / Text / Accent / Positive / Negative / Warning），浅色同时提供；但界面仍是骨架，未做 §13 的密度、图标、动效、背景特效。
5. **表格 / 图表 / Markdown**（架构文档 §15 第 1-4 项，P0 spike）：**一个都还没选**，DataGrid 等包尚未引入。这是 P0 的主要剩余工作量。
6. **分析器**：暂不阻断构建；`docs/dev/v2-dotnet-environment.md` 记录策略，收紧时按模块改。
7. **CI**：尚未配置（仓库现有 CI 是 v1 的 Python 流程）。
8. **测试口径冲突**：仓库 `AGENTS.md` 第 4 条「测试默认不写」与架构文档 §7（xUnit v3 + Headless + 架构测试 + 三层对拍）冲突。当前按用户裁定：**只保留领域测试与架构测试**（22 例），Avalonia Headless UI 测试项目已删除、`test.ps1` 已删除。v2 是否恢复 UI 测试需单独决定并更新其中一份文档。

## 6.1 表格 spike（P0 进行中）

`--page spike` 可直接打开 spike 页（`run.ps1` 里可加），或点左侧导航「表格 spike」：

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
# 或在 exe 上直接加参数：EveMerchant.exe --page spike
```

已接入：`Avalonia.Controls.DataGrid` 12.1.2，样式用 `avares://Avalonia.Controls.DataGrid/Themes/Fluent.xaml`（Fluent2 主题不含 DataGrid 样式，已实测）。

实测结论（详见 [v2-table-spike.md](v2-table-spike.md)）：20 列 × 5000 行首屏 5.1–6.4 ms，键控刷新 23–27 ms，**刷新前后滚动位置差 0**；表头右键切列可用（单菜单 20 项）；但浅色主题下 DataGrid 表头对比度不足、选中行颜色冲突，且切列会把滚动重置到顶部——这两项是选定基线前必须补的。

## 7. 下一步（P0 收尾建议）

1. 20 列表格 spike：引 `Avalonia.Controls.DataGrid`，跑 5000 行 + 三列行内编辑 + 表头右键切列 + 刷新保滚动（§5.6 门槛）。
2. 主题视觉对比：Fluent2 与 Semi / SukiUI / ShadUI 各出深浅两张截图，按 §13.1 五项打分。
3. 中文输入法候选窗位置、点击穿透 / 不抢焦点（`WS_EX_NOACTIVATE`）在真机验证。
4. 补 `AGENTS.md`（架构文档 §11 的 11 条约束）与 CI 流水线（`build.ps1` 直接复用）。
5. 表格基础设施：`TableViewModel`、`ContextAction`、`KeyedList.Reconcile`（§5.3、§5.4）。
