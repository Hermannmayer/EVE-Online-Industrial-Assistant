# 更新日志

本项目的版本遵循[语义化版本 2.0.0](https://semver.org/lang/zh-CN/)。`feat` 递增 MINOR（0.7.0 → 0.8.0），`fix`/`perf` 递增 PATCH（0.7.0 → 0.7.1），其余提交不触发发版；大版本（1.0.0 及以后）由发布者手动决定。

本文件是唯一更新日志源：发版时由 python-semantic-release 自动在版本列表标记处插入新版本段，无需手动维护。

<!-- version list -->

## v1.1.3 (2027-01-02)

### Bug Fixes

- **数据同步防卡死与实时取消**：重构实时订单簿分页拉取为 8 并发滑动窗口 + 失败早退 + 流级超时保护 + 逐页进度回报；同步为市场日线历史（增加连续失败熔断）、NPC 军团 LP 商店、公开合同 ESI 回退与市场历史补拉接入 `should_stop` 实时取消；前端打开同步菜单时自动对账任务状态并在点击「停止」后即时切换禁用态
- **财务账本与同军团多角色权限修复**：为全部 ESI 异步客户端补齐 `trust_env=True` 代理透传修复工业自产成本批次漏补录问题；修复「全部合并」视角下角色与军团同一笔市场成交、单物品合同及工业作业的双重记账；修复 `local_plan_output` 工业产线归类与纠偏接口主体透传；按军团去重抑制同军团无权限小号的重复军团钱包/合同告警，顶部 `ESI` 胶囊改为共享可选权限绿灯
- **玩家堡垒市场源、统一同步与产线安全边界**：修复玩家堡垒自定义市场源校验 JWT scopes 解包错误与事件循环阻塞；调整统一 ESI 同步顺序先归档钱包交易再校验挂单成交，防止误判撤单退回库存；ESI 工业产线同步改为按成功拉取主体粒度标记 `delivered`；加固 AI 组合提案异常回滚、ESI 发现机库多角色去重与军团资产树缓存失效
- **前端交互与竞态修复**：修复财务仪表盘「查看物品详情」跳转与 60s 轮询、单品批次抽屉竞态与切行草稿残留、同建筑多机库并发保存旧值覆写、工业页与 LP 收藏 `setState` updater 副作用、ESI 导入弹窗隐藏分组误提交、`BpoNpcSellerModal` 错误闪退、机库迁移目标互斥及产线认领提示插值
- **更新供应链、桌面迁移与发版安全加固**：锁定官方 GitHub 资产仓库路径前缀并按独立根域/运营方计镜像共识；官方更新源增加优先窗口且本地缓存命中改为 fail-closed；加固老安装目录迁移的 SQLite 头校验与失败回滚；Inno Setup 升级先优雅关闭并在进程仍存活时中止覆盖；发版打包恢复 `--require-hashes` 与种子包完整性校验

## v1.1.2 (2027-01-02)

### Features

- **LP 兑换空间站弹窗**: 在「市场监测 → LP 查询」行操作、右键菜单与军团筛选栏新增「兑换地点」居中弹窗，支持查询全宇宙开放忠诚点商店的 NPC 空间站、切换五大枢纽起点、关键词过滤、仅看高安与点击复制站名
- **原图（BPO）NPC 卖家分类树采购**: 在「仓库管理」新增「原图 NPC 采购」主标签页（完整 EVE 原生蓝图市场分类树 + 全量 1,772 张离线官售原图 + 当前机库「已有 BPO」对照 + 军团徽章过滤与跳数），并在「蓝图管理」右键与「物品查询 → 详情页」提供快捷联动弹窗

### Bug Fixes

- **全栈审计与安全加固**: 修复财务账本、星系安等与 BOM 决策树领域口径，强化 AI 提案事务确认门控与维护锁，加固桌面端更新供应链安全、原子数据迁移与 IPC 来源校验
- **前端体验与打包态修复**: 修复打包态 CSV 导出、编辑防误操作、IME 输入法防护、18 个独立子窗布局与双语漏网文案
- **跨平台 CI 与 E2E 稳定性**: 修复 Linux CI 下 Windows 安装目录前缀判定、星门路由单测隔离与估价台 E2E 按钮定位

### Docs

- **双语文档与品牌更新**: 默认英文 README、更新双语演示截图、架构迁移说明与审计缺陷台账闭环

## v1.1.1 (2027-01-01)

### Features

- **长期财务账本与经营总览**: 多角色/军团钱包与 PLEX 同步、共享成本池、首屏高密度 UX 与单品盈亏纠偏
- **本地数据与 ESI 深度衔接（P0–P2）**: 统一 ESI 同步编排、角色自动对齐、挂单成交校验与衔接健康诊断向导
- **机库与 ESI 同步树按游戏真实层级重构**: 星系 → 建筑 → 分部三级树、同建筑共享设施配置、从 ESI 一键发现与老机库迁移、全站统一「军团」文案
- **产线对账弹性配额与启动助手双轨衔接**: 总轮数弹性配额与来源软优先匹配、按实开校准、启动助手即开即吸纳、默认隐藏他人产线
- **开源品牌与开发体验**: 状态栏与帮助菜单常驻 GitHub 署名与「关于与支持」弹窗、一次性 Star 轻提示、一键开发启动脚本支持按 `r` 热重启

### Bug Fixes

- **ESI 与测试稳定性**: 修复 ESI 角色权限回显与昵称同步、修复全物品接口单测在无 SDE 库 CI 环境下的表缺失失败

## v1.1.0 (2027-01-01)

### Features

- **战备配船单 EFT 闭环**: 估价页打通 EFT 格式解析、套数倍率计算与一键转为工业计划弹窗及后端接口
- **统一多空间市场源 (`MarketSource`)**: 后端引入注册表、流式同步与单点取价路由；前端接入统一选择器、零门槛管理面板与健康引导条
- **桌面端托盘自动休眠**: 最小化到系统托盘超过宽限期后，自动休眠释放渲染进程与 DuckDB 内存
- **前端双语彻底清零**: 清零前端 UI 硬编码中文，并将 `i18n_zh_baseline.json` 压缩至最小协议集合

### Security & Dependencies

- **全端依赖安全升级（预计消掉 189/220 条 Dependabot 告警，含全部 3 条 Critical）**:
  - Python `uv.lock`（116/116）：升级 `aiohttp 3.14.5`、`certifi 2026.11.20`、`urllib3 2.8.1`、`filelock 4.7.0`、`gitpython 3.2.1`、`virtualenv 21.19.0`、`multidict 6.9.1`
  - 桌面壳 `desktop-electron`：升级 `electron 37.2.0 -> 45.8.3`、`electron-builder 26.0.12 -> 26.18.0`，适配 Electron 45 异步 `clipboard` API（移除老 `extract-zip`）
  - 文档站 `docs`（26/26）：升级 `dompurify 3.5.3`、`mermaid 11.17.2`，通过 `overrides` 升级 `vite 6.4.6`、`esbuild 0.25.12`、`katex 0.18.11`
  - 前端 `web`（1/1）：升级 `echarts 5.6.0 -> 6.1.0`

### Refactor & Cleanup

- **全仓死代码与历史资产清理**: 移除宣传片工程 `promo-video/`、废弃旧跑商组件与 `legacyMer` 整组、6 个零生产调用后端模块（`export_helper`、`hot_reload`、`search_history`、`single_instance`、`research_value`、`price_refresh_service`）及对应孤儿文档/测试，清理冗余 `_legacy_sync_patch` 兼容逻辑与过时 QML 文档残留并全量同步 API 文档
- **热点文件瘦身与架构收口**: 清零架构黄线并拆解 Top 5 高复杂度函数；抽离 `useManufacturableData` 将 `ManufacturableWindow.tsx` 从 695 行瘦身至 338 行

### Tests

- **E2E 与测试拆分**: 补齐 5 条核心业务 Playwright E2E 回归用例，按域拆分超长测试文件并收敛共享 Fixture

## v1.0.7 (2026-12-31)

### Refactor & Architecture

- **全仓架构解耦与零循环依赖**: 清零全部 12 个循环依赖与 `services -> api` 反向依赖，收口全部裸 `urlopen` 出站请求，拆解后端/前端热点模块并压清全部 Python/TS 黄线警告
- **前端视图拆分与分组 Props 重构**: 消除前端循环依赖，`CourierTabPane` 拆出 `useCourierScanner`，8 个重型组件重构为分组 Props 对象并补齐 `contract` 双语键

### Performance

- **解除事件循环阻塞与 Parquet 分区剪枝**: 将跨区跑商与清算同步查询卸载至 `asyncio.to_thread`，为 `history_parquet_store` 增加时间窗口剪枝与最新 `year_month` 分区扫描
- **消除 N+1 与前端表格分包优化**: 优化计划绑定分析与执行查询，补齐 `PRAGMA busy_timeout`，优化虚拟表格 `overscan` 与 Vite 分包

### Bug Fixes

- **账本单一真相源 (`user.db` v31)**: 补齐存量库存期初流水幂等回填与复合索引，全写路径统一入账本并失效缓存
- **蓝图余量计算与市场库测试隔离**: 修复 `get_plan_binding_state` 归位后蓝图余量与 `runs_used` 计算，修复 `getprices_constants.get_market_db_path()` 忽略 monkeypatch 的问题并在 `conftest.py` 增设市场库防写穿隔离守卫
- **CI 与文档站修复**: 统一 `schema_migrations._DB_PATH_MAP` 共享引用、补齐空库跳过守卫并修复文档站 `repositories/` 死链
- **Sidecar 打包修复**: 将顶层 `repositories/` 纳入嵌入式 Python Sidecar 打包目录并写入架构门禁防回归

## v1.0.6 (2026-12-30)

### Features

- **公开跑快递全链路与大货仓聚合拼单**: 默认按总 ISK/跳（含空放去取货）排序，新增「往返起点」闭环与「全部 / 起点发出 / 发往起点」方向筛选；升级多单 TSP 求解上限至 20 单，新增同路线聚合装箱候选池打破前 40 截断，船型预设扩为 4 档并联动推荐抵押，补齐舱容利用率与抵押触顶提示
- **市场监控五标签页重构**: 优化产业链大盘、PLEX/SP、LP 商店、关注物品与宏观风向的数据口径、卡片联动、趋势折线与加载性能
- **军团仓库、商业机库挂单守恒与 `user.db` v29**: 接入军团机库/蓝图读取权限，打通「下产线→商业机库→挂单冻结/扣减→撤单回库/成交利润」守恒闭环，修复买单 `filled` 二次扣减钱包问题
- **工业产线去重、分拆口径与 ESI 人物占用修正**: 仪表盘与左栏 KPI 分拆展示制造 / 科研 / 反应并接入去重后实盘在制；支持军团下单员与本地角色绑定、`self_only`/`solo_corp` 归属档位及「去重对齐」「按 ESI 修正角色」一键操作；新建计划未指定角色时自动按空闲槽位分摊

### Bug Fixes

- **桌面端闪退与托盘退出**: 修复开发版启动闪退及系统托盘右键「退出」无法彻底终止进程的问题
- **归属配置与新路由运行时修复**: 修复 `kv_settings.updated_at NOT NULL` 写入崩溃与 `esi_jobs` 新路由事件总线导入路径错误，补齐路由级回归测试
- **无参考库环境兼容修复**: 跑快递智能派单在有效候选或种子为空时直接早退，避免 CI 干净环境下查询 `solar_system` 表报错

## v1.0.5 (2026-12-29)

### Features

- **关闭最小化到系统托盘**: 主窗口标题栏「×」支持三态设置（每次询问 / 最小化到托盘 / 直接退出）与关闭确认弹窗（含「记住我的选择」），托盘图标支持单击/双击唤起主窗口及首次隐藏 Windows 气泡提示，独立工具窗保持显示，Alt+F4/任务栏关闭/托盘右键「退出」仍直接退出
- **快捷估价窗与解析增强**: 新增全局快捷键置顶估价窗与设置页热键配置，补强估价解析器对 D-Scan、Killmail、小数数量与状态后缀的支持
- **诊断包与可靠性门禁**: 升级脱敏诊断包并接入设置页与 Sidecar 崩溃兜底；新增旧版 `user.db` 迁移回归门禁与 `ErrorBoundary` 诊断复制
- **文档站与宣传片基建**: 上线双语门面与首次访问自动语言跳转，新增演示数据自动截图脚本刷新中英文高清界面图，搭建 Remotion 莱茵生命双语宣传片工程基建

### Performance

- **React Query 缓存覆盖扩展**: 仓储、查询、估值、跑商与站内倒卖全面接入 React Query 分层缓存

### Bug Fixes

- **优雅退出、E2E 与合成库一致性**: 加速 SSE 与 Sidecar 优雅退出、消除 E2E 首启弹窗竞态；补齐缺失图标并收紧 E2E 404 校验；修复合成库缺表与调度器超时回归并实现 DDL 单一来源化

### Refactors & CI

- **架构拆分与发版门禁**: 拆分 `window-state` 及 8 个贴线前后端超长文件（均降至 650 行以内），升级 Electron 壳双层行数门禁；新增 Playwright 全页面巡检、pre-push 全量 CI 门禁、一键验收/切版发版脚本，并解耦前端私有包版本与将 `uv.lock` 纳入统一版本同步校验

## v1.0.4 (2026-12-29)

### Performance

- **冷启动与运行态提速**: 修复 Windows Vite 拆包路径归一化（主入口 `index-*.js` 保持精简、`vendor-echarts` 独立拆包）；`app://` 协议改为 `fs.promises` 全异步文件 I/O 并缓存主题样式读取；Windows Sidecar 支持环回 + Token 保护的 `/api/system/shutdown` 优雅退出（超时 `taskkill` 兜底）；后台预热改为默认延迟 5s、间隔 2.5s、前台活跃让出 GIL
- **切页缓存与全量表格虚拟化**: 渐进接入 `@tanstack/react-query` 分层缓存与写操作精确失效（覆盖工业计划、市场监控、合同扫描及独立窗，含机库/备份还原/数据同步等跨领域联动失效）；累计 16 处高频大表（首批 6 张 + 第二批 10 处共 11 张 `<tbody>`）统一接入 `@tanstack/react-virtual` 与共享 `useTableVirtualizer` Hook（含 jsdom/首帧 50 行安全回退）
- **后端重算力批处理与 SQL 下推**: 快递合同安全路由新增 `compute_safe_routes_batch` 按起点分组批量 Dijkstra（实测 `551.3ms → 152.9ms`）；宏观板块矩阵改为无窗口函数纯 `GROUP BY` 单趟聚合 + 精确主键点查并拆分 `market_macro_sql.py`（实测 `211.7ms → 158.1ms`），附黄金向量数值等价回归测试
- **发版与打包加速**: Release 工作流新增 SDE 与图标种子包缓存（支持 `refresh_seeds` 强制重建），Inno Setup 切换为 `lzma2/fast`，便携版优先使用 7-Zip 多线程压缩

### Bug Fixes

- **空库冷启动与稳定性加固**: 修复空库冷启动 500 并让 `DB_PATH_MAP` 动态响应 `EVE_ASSISTANT_APP_ROOT`；补齐 `services/` 下全部 `sqlite3.connect(..., timeout=30.0)` 与 AST 静态门禁；`window-manager` / `db_maintenance` 改为同目录临时文件原子写盘；新增 `safeStorage` 兜底替换裸 `localStorage` 并为 `AiAssistantWindow` 心跳补齐 `document.hidden` 守卫；消除蓝图绑定循环内 N+1 SQL；瘦身 CI/Docs 工作流

### Refactors

- **跨窗通信收口至 Electron IPC**: 将独立工具窗跨窗心跳与事件协同收口至 Electron 主进程 IPC 广播（`window_bus_emit` / `get_open_tool_windows` / `tool_window_state` 生命周期推送），浏览器开发态平滑降级不报错；Electron 薄壳总行数保持 `983 / 1,000`

## v1.0.3 (2026-12-28)

### Features

- **Inno Setup 6 安装器重构**: Windows 安装器从 NSIS 迁移至 Inno Setup 6，启用 `CloseApplications=force`、`PrepareToInstall` 自动清理主程序与 `{app}` 下残留 `python.exe` 以及旧 NSIS 卸载项自动清理，彻底根治 v1.0.2 覆盖安装时弹「无法关闭」的问题；软件内拉起安装包后自动优雅退出
- **冷启动与窗口复用**: `index.html` 嵌入主题感知首帧骨架，移除独立 360×140 小弹窗，启动即按持久化主题打开唯一主窗口并在 `ready-to-show` 后最大化（消除闪黑闪白）；`migrateLegacyAppData` 改为异步单次 `fs.promises.cp` 彻底根治升级启动「未响应」；默认关闭第二遍全屏启动动画（`splash_enabled: false`）；懒导入 `APIClient` 使后端冷启动 import 耗时降低 23%；常用工具窗（采购/启动器/购物车/可制造/AI 助手）接入关闭隐藏复用池

### Performance

- **前端瘦身与零卡顿切换**: `RhineEChart` 改为 `echarts/core` 按需引入（`vendor-echarts` 1,012.8 KB → 613.9 KB），`en-US` 英文包与全局弹窗改为按需懒加载（`index.js` 821.3 KB → 478.3 KB）；7 个主页面与 4 个主页面二级页签接入 Keep-Alive 与 `useActiveSignal` 门控消除后台 SSE 风暴；`apiGet` 增加无 `signal` 并发去重
- **后端热路径与预热**: 优化 `user_settings` 移除 `os.path.realpath` 并将只读 getter 改为零 `deepcopy`；合同查询循环外提语言解析；新增事件驱动 + `user.db` 签名双失效的计划/甘特热缓存与 Sidecar 启动空闲预热（7 个热点接口）

### Bug Fixes

- **UI 组件、新手引导与 ESI 授权**: 统一 `RhineSelect`/`RhineTabs` 莱茵样式与字号，修复页签切换卡顿半秒与「编辑计划」弹窗下拉菜单向右溢出边界的问题；新手三步引导状态双写后端 `settings.json`（`ui_layout["onboarding.state"]`）解决随机端口重启后反复弹出问题，并增强仪表盘首页卡片视觉强调与进度条；完善 ESI 权限范围与配置引导

### Refactors

- **全仓架构治理清零**: 拆分全部剩余 13 个 >800 行超长源文件（含 `schema_migrations.py`、`inventory_manager.py`、`sde_loader.py`、`update_service.py`、`data_sync_service.py`、`plan_service.py`、`getlpstore.py`、`getcontracts.py`、`plans.py`、`parallel.py`、`chat.py`、`contract_analysis.py`、`ManufacturableWindow.tsx` 及 `market_barometer_service.py`），`_LINE_BUDGET_ALLOWLIST` 彻底清零

## v1.0.2 (2026-12-28)

### Features

- **全物品制造与性能**: 重构「制造全物品」工具栏、树面板计数徽章、TTL/LRU 缓存与按目标时长规划；`RhineEChart` 启用 `lazyUpdate` 与 rAF `ResizeObserver`，`PlanTable` 接入虚拟滚动与 `React.memo` 隔离，多个轮询与倒计时补齐 `document.hidden` 守卫，后端同步查询与计划统计增加 `asyncio.to_thread` 卸载与缓存失效
- **三层新手引导**: 新增引导清单卡片、分步高亮导览与快捷键速查弹窗，接入初始化向导完成联动、AI 示范提问胶囊与表单微提示（中英双语全量覆盖）
- **工程门禁与测试底座**: 建立前后端 800 行单文件门禁与 Electron 薄壳行数门禁，接入双端 Vitest 与 OpenAPI 类型生成；补齐前后端与桌面壳 48 个高价值回归测试（前端 46 文件 / 106 用例、Electron 2 文件 / 5 用例、后端缓存与性能回归）并接入 CI

### Bug Fixes

- **在线升级与角色设置**: 修复 `UpdateBanner` 的 Rules of Hooks 违规与 `useCharSettings` 异步计算竞态丢弃；修复全物品制造单次挂载重复请求、`tiered` N+1 查询与 hub `region_id` 口径

### Refactors

- **架构拆分**: 零破坏拆分 14 个超长前后端上帝文件（前端 F1–F4、后端 B1–B10），保持 Facade 兼容与 monkeypatch 延迟读取安全

## v1.0.1 (2026-12-28)

### Features

- **工业制造**: 工业制造页顶部新增「制造全物品」内嵌视图 Tab（保留一键弹出独立置顶窗），支持 500/2000/全量加载、日利润与 ISK/h 排序以及多选批量加入制造计划并实时刷新计划表
- **更新服务**: 内置 6 条国内加速镜像源 + GitHub 直连自动故障切换，补齐官方 SHA-256 校验与前端实时下载进度/线路展示、一键启动安装
- **极速初始化**: 内置预构建静态种子库（支持本地秒解压与 6 条国内加速镜像兜底），星系 YAML 极简行扫描提速，图标改为可选不阻塞首次进入主界面

### Bug Fixes

- **AI 设置**: 修复模态设置弹窗内选择 AI 服务商下拉点击无效的问题，并完善切换服务商后自动填充 Base URL、默认主模型、快模型、协议与视觉支持状态
- **安装与升级**: 裁剪嵌入式 Python 调试符号与无用组件大幅提速安装；修复旧版 1.0.0 升级时关闭主程序连带关闭升级包的问题

## v1.0.0 (2026-12-28)

### Features

- 首个正式版 `v1.0.0`：完善合同套利/快递、蹲站做市、跨区跑商、滞销清仓、统一同步中心、AI 助手、估价台、驾驶舱与仓库军团 ESI 同步

### Bug Fixes

- **security**: 自动更新接口契约统一与 HTTPS/白名单/DNS+IP 强校验、SHA-256 与扩展名校验并生成发布 `update.json`；AI 撤销快照 SQL 列名白名单与 `composite` 高危拦截/确认门控；Token 明文回退告警与 `start_dev.py` 安全杀进程
- **esi**: 仓库 ESI 导入事务化与蓝图按 `item_id` 去重、`full` 模式清理；分页 401 正确触发 `auth_revoked`；交易技能按 `character_id` 隔离；同步时间戳显式按 UTC 解析
- **commerce**: 合同缺少 `price_history` 不再被误杀、关键字查询分块防 SQLite 999 参数上限、BPC 真实扣除交易税与中介费；蹲站/跑商修复 30× 成交量虚高、超预算强推 `qty=1`、不可达路线与 `min_volume` 校验；快递修复 `0` 跳淘汰、Dijkstra 避让过境漏洞、玩家建筑高安过滤与不完整同步防误删；清仓改为移动加权平均成本核算并区分净现金流
- **web**: 修复 AI 新会话首条回复丢失与加载态卡死、军团工业作业字段对齐、实时中介费声望参数对齐、“我的合同”角色切换与方向列、ESI 刷新解包、`AbortSignal` 与多页面竞态守卫

## v0.29.0 (2026-12-27)

### Bug Fixes

- 合并 v14 热修补丁 [skip ci]
  ([`a755e3a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a755e3a3c6a1a9e76ad2a73bb59bc5620fc51e44))

- 合并 v15 热修补丁 [skip ci]
  ([`f187ce8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f187ce824bf07a0f15f6b5279b96228cce4e0a7b))

- 合并 v16 热修补丁 [skip ci]
  ([`8e6c1fe`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8e6c1fe671ce0a765dc2c438916fd2a5d827a3fb))

- 合并 v20 AI 聊天无响应修复 [skip ci]
  ([`8ae1fd6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8ae1fd62c266746a89ff6e8b1bd2fef41f88a18e))

- 清理业务代码 mypy 类型错误并修复两项测试失败及多处运行时隐患 [skip ci]
  ([`d5474c4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d5474c46d9e24e51f5fa4f30f5da4392a4e68b57))

- **api**: Preserve explicit zero discount and validate estimate bounds
  ([`3b17155`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3b17155231241e8383b5eecfe6787d111ba29b27))

- **api**: Validate request payloads and query bounds to prevent unhandled 500s
  ([`1417400`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1417400535795585c8c38c4b903cb225fac441ce))

- **api,web**: Fix backup export token auth in Electron and wallet import route mismatch
  ([`41915f5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/41915f58b84bff84fed8129bff3aae0fe1e5c291))

- **ci**: Isolate icon cache in web tests and refresh stale API doc links [skip release]
  ([`144a804`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/144a8047d6b2b11913cb3befe091d933f8d797d2))

- **concurrency,security**: Prevent ESI lock leak, AI session mixup, MCP SSRF and shutdown race
  ([`b70eb13`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b70eb13fe7e2fa647de3e16c09bf27f2657d539c))

- **contract**: Exclude is_included=0 items and stop valuing BPCs at BPO market price
  ([`93b9de9`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/93b9de911ece21293832f9c93cc33d79f88ef234))

- **contract**: Value BPCs by recipe without requiring blueprint market price
  ([`64a23f4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/64a23f47a38e9be71b1bead06ef5bd365531c09c))

- **desktop**: Enable frameless titlebar drag region and remove dead resize overlays
  ([`74811c2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/74811c2543f34dd50808fd83b6818511f21592d4))

- **desktop**: Enable sandbox, guard will-navigate, harden path reveal and tree-kill sidecar
  ([`0a11151`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0a11151280996b2e225ce99085a0c2592a2d1dfa))

- **desktop**: Separate pageUrl and apiBaseUrl so dev mode targets active sidecar
  ([`9fb9557`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9fb9557b3147595007ae530884ea032763b61cea))

- **domain,industry**: Fix EVE ceiling rounding, refining float drift and edge-case guards
  ([`e0635f1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e0635f1004d6bce2f032169deb60d3e48487270e))

- **i18n**: Add tooltips to truncated English labels and localize document title
  ([`cda0e03`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/cda0e036fe77166701cf0e78d55bcc84acce79ba))

- **i18n**: Align English EVE terminology and unify plural/quote style
  ([`d1f63c2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d1f63c274aac98f9483570c85af5b1fb4bb786f5))

- **i18n**: Complete tooltips for truncated plan cells, order columns and search inputs
  ([`6498d83`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6498d832dc9a7dbd2a1f418e002d1ee4846fef45))

- **importers**: Fix EVE Ref archive URL 404 and UTC/empty-parse handling
  ([`69294a0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/69294a07e01bf9da0ed73e575ae95b526148acde))

- **industry**: Align BOM EIV with ESI adjusted price
  ([`2d170ba`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2d170ba227eb4e15fa0ae882199ca1b702068c1e))

- **industry**: Fix additive job fee, 4% SCC surcharge, 0% tax and ME0 EIV in BOM engines
  ([`de9d69c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/de9d69cbdb06eb777f18076aab3a810fe050d80a))

- **industry**: Fix reaction job_cost, research TE level conversion and missing-column 500
  ([`f4b428e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f4b428eb2be8a821d34e8c20f689d4d52eb6b6ef))

- **industry**: Fix rig security multiplier, tiered unit cost, save_amount and BOM cycle guard
  ([`87b9b92`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/87b9b92dfb702b61443e87ae5094feb1f61c410b))

- **industry**: Guard missing max_production_limit in research cost paths
  ([`24e4b8d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/24e4b8dff0be9bc8db08deafe6809de1299d369e))

- **market**: 拆分五条产业链并对齐前后端字段与K线/徽章展示 [skip ci]
  ([`c067cc0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c067cc0087e05f172e28f66fde9b5d27876741b8))

- **perf**: 修复前端搜索框死循环、DuckDB并发限额与SQLite线程连接泄漏
  ([`d8c0e2d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d8c0e2d774d4db934c3e7db32f2d844b8193f185))

- **security**: Block path traversal in spa_fallback and restrict CORS to loopback
  ([`c17cade`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c17cade4a41f5d53c9fd136846c6500ef6081eb8))

- **security**: Isolate keyring accounts per secret and decode keyring ESI tokens
  ([`34511dd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/34511dd923d8aeb2531586a5f9069483685040a3))

- **security**: Recheck resolved hosts on same-origin redirects
  ([`bbc04c4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bbc04c4aec8f714c9eb65531cd01996e3ed307a0))

- **sidecar**: Emit ready signal after socket bind and verify health before window load
  ([`6a075da`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6a075dac0e83af0adb4190712a51fac14fcde67d))

- **storage**: Release DuckDB handles before replace, escape SQL paths and fix buy valuation
  ([`599b5f1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/599b5f11e4e0a7ba1e233caa91594bcd20aabafb))

- **web**: Add ErrorBoundary, guard async races and fix tool-pin rollback and sidebar overflow
  ([`b0c9b9f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b0c9b9f50c5849deadc37240d53c4f064b223e99))

- **web**: Delay backup blob URL cleanup and surface folder errors
  ([`10933a4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/10933a448f1e2087e0784491d791ef2e5e0c3731))

- **web**: Guard query clear and all-items switches against stale responses
  ([`28aa0dd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/28aa0dd23095455af9a3b6dcc7f5b1a8c22b16ea))

- **web**: 对齐QML残余样式、ESI角色同步、市场监测Tab与交互细节
  ([`96fb59e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/96fb59eb0205aea388336ad8d8f8c28c25121b49))

- **web**: 阶段1止血全部P0契约缺陷并升级通用组件与Web专属测试基建
  ([`3e02a79`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3e02a7942f8543314b38ba2a8e62e8042b45c198))

### Build System

- Switch packaging to Electron + embedded Python Sidecar and drop pywebview/PyInstaller
  ([`d71ba8c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d71ba8c4def1825ccfded8e421e120536413c80a))

- **sidecar**: Pin python-build-standalone release tag and support GITHUB_TOKEN
  ([`eda1192`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/eda119246359596098d53e7f15f04c2ea25af4ba))

### Chores

- Drop legacy ui_qml stack and PySide6 dependency
  ([`e32c2d4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e32c2d49f73847686840c99f75c165d59e0106b2))

- Relax minimum Python version requirement for broader contributor compatibility
  ([`cb51c35`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/cb51c359a165001eadc27f02c0c67664d55dff0f))

- **cleanup,i18n**: Remove dead modules/pywebview remnants and polish frontend i18n
  ([`8696535`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/86965355b90277329766f0baf1377469219ac9f4))

- **desktop,web**: Localize contract count and remove obsolete drag/resize IPC
  ([`d21fb11`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d21fb11fd8c04ae493648b7a65bf090358865aea))

- **dev,release**: 清理dsh工作树配置、新增一键启动脚本并优化发版流水线 [skip release]
  ([`917c775`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/917c775ca93d5a63a156d5b0492139c658d3d913))

- **docs,web**: Sync web version and remove deleted-module references
  ([`0d917e5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0d917e5741b75388204d045c272a3af41677f442))

- **release**: Fix desktop packaging version and embedded sidecar asset matching
  ([`ed41af6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ed41af67f9d59b1e0ccbff7d2af7b7df074ffab6))

- **release**: Sync docs, add SECURITY.md and bump version to 0.28.4 [skip release]
  ([`1fd440a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1fd440a3f1b535d291fba19a73898a3c3c092c00))

### Continuous Integration

- Add Electron typecheck gate and clear ruff/OpenAPI warnings
  ([`629fedc`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/629fedc71c2b256c4054f2bb2900dd50c3e5f54f))

- Remove Qt offscreen workarounds and add frontend typecheck/build gate
  ([`b40d60e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b40d60e6ed72eb3cef93887c4dd9c8a436465fac))

### Documentation

- Refresh README for v1.0 architecture and add OSS governance templates
  ([`030e662`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/030e66225892ef6e0f3723e902bf461de4ccfe40))

### Features

- 合并 QML 对齐全量补丁并修复两处路由调用错误 [skip release]
  ([`b633951`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b633951cd95fcb7680fab55dbcd047e2f48dc780))

- 完善合同快递、统一同步中心、AI助手重构、估价台、驾驶舱、仓库军团ESI与更新检测
  ([`65b8d24`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/65b8d2493ad0e4b079c6f4af502bfb1b9a418408))

- 完成架构瘦身、DuckDB Parquet 历史引擎及 React 19 + WebView2 桌面端迁移 [skip ci]
  ([`327ff6b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/327ff6be413452744eb3da3591044a3dc9678c27))

- **api**: Add dynamic port handshake, X-App-Token auth and parent-pid watchdog for Sidecar
  ([`86f1802`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/86f180297c2abea6c08c17de40ea10c03511607d))

- **desktop**: Scaffold zero-business Electron shell with Sidecar and multi-window manager
  ([`d3287b2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d3287b24b52d586528c1cf2dfd604d673a541970))

- **desktop,ai,monitor**: 迁移10个OS级独立窗、打通AI全链路提案与撤销栈、修复产业链大盘与Win32缩放拖动 [skip release]
  ([`0766d39`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0766d39df558f574e53e68d18c7dd259b426bea1))

- **i18n**: Bootstrap react-i18next and localize shell chrome
  ([`e4e99d2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e4e99d260539430dec2720102ee680481cdada69))

- **i18n**: Localize common UI controls, data table, AI chat and shell leftovers
  ([`2f87450`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2f874504073fd65ea313188945ae62a8ec391522))

- **i18n**: Localize Contract page domain with zh-CN and en-US resources
  ([`2320176`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2320176a1531f64c32fd4addc611c61f2a52e8d4))

- **i18n**: Localize Estimate page domain with zh-CN and en-US resources
  ([`908b59a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/908b59a39f3bf2c71645a8e78d3677532946985f))

- **i18n**: Localize Industry page domain with zh-CN and en-US resources
  ([`ab7aa65`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ab7aa656189418e2927c87033b4396a0b5d70339))

- **i18n**: Localize Market Monitor page domain with zh-CN and en-US resources
  ([`ed3f9cd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ed3f9cd645fd5b608343ff4cb5110badb400fb6e))

- **i18n**: Localize Query page domain including dashboard, details and all-items
  ([`d99c6e7`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d99c6e7bd7ec667928c6d9084fcd7d8f844aef63))

- **i18n**: Localize remaining backend dynamic text and move text helper into services
  ([`ff9db20`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ff9db208ad6c335fb96582b36d33b1b94a847061))

- **i18n**: Localize shared dialog components with zh-CN and en-US resources
  ([`e2acca8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e2acca891003b6240bee213fd37dbe34c0ab8cb2))

- **i18n**: Localize splash, task events and shared pin controls
  ([`49efe50`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/49efe504eeaef49454f21fc5bc8f331103ad7a22))

- **i18n**: Localize standalone tool windows with zh-CN and en-US resources
  ([`d823ea8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d823ea8bf53a0dd5237a19014e936f87d31d6710))

- **i18n**: Localize Storage page domain including inventory and blueprint panels
  ([`f27d1a0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f27d1a09c0bd88c11509777cad117df8dc51a058))

- **i18n**: Localize Trade page domain with zh-CN and en-US resources
  ([`897b244`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/897b244eded5a29c0094653538de4ca8227b2a33))

- **i18n**: Return language-aware dynamic labels and messages from backend routes
  ([`a4345bc`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a4345bc105f81646cc284ad48f06c876654e64b3))

- **i18n**: Split locale resources per domain and localize remaining shell defaults
  ([`6456b82`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6456b8249b4c2688c52a95a2f94f759924ed3a25))

- **i18n**: Sync SDE item display names with the persisted language setting
  ([`b98cecc`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b98cecc065f6cda56dbd783cc1f78d4f10817def))

- **industry,web**: 新增单计划决策工作台、BOM决策树与蓝图齐套检查，优化分级定价与排线复用 [skip release]
  ([`5503bff`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5503bff58232af173a25f94e9eca539d52b396a1))

- **market**: 全面重构市场监控大盘、LP商店、宏观矩阵与AI投研工作台 (v4) [skip ci]
  ([`8e5e138`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8e5e13828035ba97b200431334c80bc6a259b794))

- **market**: 合并市场大盘 v11（AI 投研面板、图表与异动榜增强）[skip ci]
  ([`4114def`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4114def5ff6c51350200eb9cc237588b35148a4a))

- **market**: 合并市场大盘 v9+v10（BOM 成本引擎、LP/宏观矩阵与 AI 投研升级）[skip ci]
  ([`3fb4ccb`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3fb4ccb1047b96e4efa6adee0f7210d5ebf9aaba))

- **market**: 市场大盘 v7（统一数据同步服务、LP/宏观矩阵与 AI 投研增强）[skip ci]
  ([`b6c7857`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b6c7857d39df032a0c6abf52df0faa09ef6306fd))

- **market**: 市场大盘 v8 迭代并修复两处运行时 NameError [skip ci]
  ([`68654e3`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/68654e31d18667d23a28e1af9f0a3f2fca7fbc98))

- **market**: 市场大盘交互与图表细节打磨 (v3) [skip ci]
  ([`d91fba3`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d91fba3e6bb1a841d0e5a687eb41d8537677dfd6))

- **market**: 市场大盘升级股票级图表与盘口联动 [skip ci]
  ([`cf1ebf5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/cf1ebf573d9d56b7f1ab0954c328db22e3337bcd))

- **market**: 市场监控 v5 迭代（EVE Ref 历史导入、AI 投研与 LP/关注清单联动）[skip ci]
  ([`63b7011`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/63b7011b66b9d8b9993684d28e09a0d47133105f))

- **market**: 市场监控 v6 重构（计划成本影响、高流动性异动与关注清单增强）[skip ci]
  ([`1505843`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/15058438e83f933c81cd17dad022c4a0f6efb029))

- **market**: 重构市场大盘为动态产业链剪刀差、升级无Canvas图表并打通AI联动 [skip ci]
  ([`8a24f9a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8a24f9aaf85e24bd84cf451236579f0e526c822c))

- **trade,courier**: 完成0.29.x蹲站做市、跨区跑商、公开快递与滞销清仓重构 [skip release]
  ([`fb8c2b7`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/fb8c2b7c167219a0c442bc7716717bca0a472cc7))

- **web**: Make desktop bridge and drag regions compatible with Electron
  ([`84c5f87`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/84c5f87da3470c80f867d5d335e45387bc8ce57a))

- **web**: 部分启动弹窗人物改为下拉并增加线数快捷选择与预览 [skip release]
  ([`cf62c77`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/cf62c77b8d89ae78c3ba6cfbfbed822a8dc0bf5e))

- **web**: 阶段2对齐壳层/设置/人物机库/初始化向导与AI助手全闭环
  ([`9e2ba61`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9e2ba61e098b37046b87cb6588bdd65a12de9583))

- **web**: 阶段3完成工业生产页与仓储管理页1:1像素级复刻及测试
  ([`fd673da`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/fd673dad4d0b7716a39c78a6eb7bf68ab3733028))

- **web**: 阶段4完成估价/查询/贸易/合同页1:1像素级复刻及测试
  ([`9f3795b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9f3795bd9a79dabcf839c4ff421a62d7e1913aa1))

- **web**: 阶段5完成市场监测与脉搏9子面板1:1像素级复刻及测试
  ([`78ef2ba`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/78ef2bac6aeb80964b015421a5cbaa7a0768ffcb))

### Performance Improvements

- **backend**: Cache load_settings by file stat and batch blueprint item name lookups
  ([`02019c6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/02019c680e2f4a962cac2135d7b64471a34e13ca))

- **ui**: 合并 v12 性能优化与设置对话框/主题系统重构 [skip ci]
  ([`c4f144b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c4f144b0b9243fc01914331bf5cc3e521d89e80a))

### Refactoring

- 合并 v13 重构补丁 [skip ci]
  ([`a20f6b6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a20f6b6cc44b00cb063921b49e0b3c2d3e6b930f))

- 合并 v18 重构补丁 [skip ci]
  ([`fbfc723`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/fbfc7234e62caf7bb1c93f94221f1a81a5e0503f))

- 合并 v19 模块化与并发重构 [skip ci]
  ([`ab9a152`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ab9a1523b42e110b3cb6f866c3efde80dd3d765e))

- **api**: Split 4824-line industry route into domain sub-routers
  ([`1a5284c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1a5284cf6d4c634d9524eb2732ed8449b1eef27e))

- **api**: Split oversized route modules into modular packages
  ([`71b6358`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/71b635899f3ed2a01f9f90676e2ed8c532d00247))

- **core**: Remove remaining PySide6 and QML references from backend modules
  ([`8d8a9b8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8d8a9b84996f8ee384a724c2516631c2dd0a0d23))

- **services**: Group AI services into services/ai subpackage
  ([`3c20b9d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3c20b9d7cd7e1235e70840aab08111bba0459aba))

- **services**: Group asset, blueprint and inventory services into services/storage
  ([`1e70394`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1e70394fbea2261736d867fa308974f93ad04f91))

- **services**: Group ESI OAuth, character and sync services into services/esi
  ([`4c90faa`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4c90faa3ef623a3353259a3f65606a800c3d321a))

- **services**: Group industry and planning services into services/industry
  ([`4934b7c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4934b7c7b21d733aa40b7a31c25449208a62da76))

- **services**: Group market, pulse, contract and trade services into services/market
  ([`98bb7b2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/98bb7b2317adcc24481a5bf20308c8b86358bd0b))

- **services**: Modularize top 5 oversized service modules
  ([`19c27fc`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/19c27fcbc461b1db21d7e6666c56e723cfc13535))

- **services**: Move remaining infra services to services/infra and enforce subpackage layout
  ([`2144fb2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2144fb29dddf5642bfe6fc6bef4c36f8415d231f))

- **web**: Split monolithic dialog and tool-window files into one-component-per-file
  ([`397ac23`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/397ac23bf2ac01660d6074e98d8c18d8b3694b92))

- **web**: Split oversized page components into hooks and sub-components
  ([`34de056`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/34de056cf6a26329ba330d20523ad767c0ae980b))

### Testing

- Align three outdated assertions with current contracts
  ([`2feccf6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2feccf6ff5733e806109ad6aa1bd233ca74a97de))

- Remove legacy QML UI tests and decouple test fixtures from PySide6
  ([`14851e2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/14851e2a9d84520e4a85148adc14fabbde43ea8d))

- **security**: Narrow redirect regression exception type for mypy
  ([`8b5471a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8b5471a247c702ded1cf5252426e4086028d8c99))


## v0.28.4 (2026-12-27)

### Bug Fixes

- **release**: 发布加固：桌面壳与 Sidecar 安全边界、工业公式与排产修复、合同与存储稳定性、前端错误边界、CI 门禁、文档去旧与本地安全模型说明

## v0.28.3 (2026-12-19)

### Bug Fixes

- 合并稳定性、性能与体验优化补丁
  ([`c37af1b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c37af1b3e690203d96fc9343b3a5afe94bcf691e))

- **ci**: 清零 ruff/mypy 报错、修复 VitePress 构建与 4 处运行时 bug [skip release]
  ([`11a13fe`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/11a13fe9a33a77cdd7b3bfb2bba82762614fdc61))

- **db**: 连接数据库前自动创建父目录，修复 Linux CI 无 database/ 目录失败 [skip release]
  ([`556cf5a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/556cf5ac21cf7f30894fc4f1ab1f4f25eecf0a4c))

### Continuous Integration

- **release**: 缓存 SDE 模板数据库避免每次发版重复下载解析 [skip release]
  ([`4354657`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/43546573f54909d3c30639c766750e9015fa8460))

### Refactoring

- **ui**: 合并 UI 重构（M1/M2）与布局不变量 CI 护栏 [skip ci]
  ([`821f642`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/821f64298bf0ce9587edd239d4db83b94952677c))

- **ui**: 合并 UI 重构（M3/M4）列宽拖拽、搜索栏与交互测试 [skip ci]
  ([`c627ece`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c627eceb1cac496599fd4fc561ee291491aa7d64))


## v0.28.2 (2026-12-19)

### Bug Fixes

- **ci**: Resolve release tag 步骤补充 PYTHONUTF8=1 修复 Windows 编码崩溃
  ([`a99c651`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a99c651e57e0f47e096c56b8458f82ffb86abb0a))


## v0.28.1 (2026-12-19)

### Bug Fixes

- **theme**: 合并莱茵主题审计修复补丁
  ([`7a8d5ee`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7a8d5eeb0c81cac6b9ade4f09547a03b30d68040))


## v0.28.0 (2026-12-19)

### Bug Fixes

- 合并审计修复补丁并修正 client 限流方法名 [skip release]
  ([`1c228be`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1c228beab464692d2a5bd46cc5bd8db6a57c2055))

- **ai**: 修好「点 AI 变成 ✕ 但浮层不出现」
  ([`7eae236`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7eae23668a1a22788e2cc3683c3234cea5a05ba9))

- **ai**: 六项交互反馈修复（按钮位置 / 轮数上限 / 输入清空 / 粘贴附图 / 窄屏 / 报错）
  ([`ee7f5a0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ee7f5a0b529a4a844db3efa07b6680383361e94d))

- **ai**: 合并 AI 界面与桥接层缺陷修复补丁 [skip ci]
  ([`dbf04b2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/dbf04b298abe72bca5a156baf2158cafbae3f34c))

- **ai**: 合并第二批 AI 缺陷修复补丁 [skip release]
  ([`5354e76`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5354e7614d3daaf9c967125d5a332f10d9257b9c))

- **ai**: 在系统设置里保存 AI 配置后，面板仍提示「还没配置」
  ([`e6ffb59`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e6ffb5950364a052ccc8681429794f5eb9632250))

- **ai**: 补齐会话内存上限、worker 回收、库存行重复查询
  ([`807d010`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/807d010e2a46b1306ee551b9b8d6055ccda11c36))

- **phase0**: 清零全仓 6 路切片 P0 缺陷并补齐最小回归测试
  ([`454c00e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/454c00eac21401bc695932e8c50cfc33c98d6834))

- **ui**: 可开工清单补成品名，切页重算 AI 页内面板
  ([`ac6d65c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ac6d65cd0ab65a4b06c088445f4e91e59d91e296))

- **ui**: 合并 QML 界面审计修复补丁 [skip release]
  ([`a758e6e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a758e6ede9bbb2011073475d739f3a9897d499ff))

- **图标**: 下载器只处理缺失组，进度按缺失文件数（不再「看起来全部重下」）
  ([`6081c92`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6081c9256370e8fa6273014ee2369de7ae10c6b3))

- **图表**: 修 FLineChart 滚轮缩放反复报 Cannot read property 'x' of undefined
  ([`4de81d2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4de81d2ac0214de95f4b0dc598ddf770c14e2bc6))

- **大盘**: 钉住位置随粒度重置 + 明细条可点选指数
  ([`46a6fcf`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/46a6fcf5f056a34235e45dda2e8504308d3a4877))

- **测试**: Qt 档并行的 worker 数默认锁到 3（auto=12 会卡死）
  ([`562fe24`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/562fe24222398ff1ba8c51e0a347f3bff94480a2))

- **测试**: 修好 sde_cache 的两个陈旧用例，并写下并行跑测的硬规矩
  ([`5b68abf`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5b68abff53daeb41d24f425ea24b5c30e77f2875))

- **测试**: 屏蔽并发下的 Qt 剪贴板噪音，避免无关用例被误判
  ([`12d1ec6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/12d1ec6655997e46f0a7fa77f4f1298f72d421d9))

### Chores

- **规约**: 删除 CLAUDE.md 指针（AGENTS.md 已验证被加载）
  ([`5df6ba9`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5df6ba9ab65450cca8f4dc5918a4cd5229ce011e))

- **规约**: 拆分 CLAUDE.md —— 规则进 AGENTS.md，项目知识进 docs/dev/task-nav.md
  ([`9b41c19`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9b41c192609ca38df517b4e255848e067d9cade5))

### Continuous Integration

- **release**: Release 说明改按「资产是否存在」判定，修空正文
  ([`6bbc849`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6bbc849ca1b57f67852c799ce1c7b1788409d1e0))

- **release**: 发版默认自动，支持 [skip release] 显式跳过
  ([`81b7b2c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/81b7b2cd44db3af94c8d3afb168a4cd1be24fc9e))

### Documentation

- AGENTS.md 增加第 8 节「并行（强制）」
  ([`ecb17c1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ecb17c10d720cde3c54936f25cf7d27aa76fa531))

- AGENTS.md 增加第 9 节「迁移前先读原实现（强制）」
  ([`4078c93`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4078c93cef4315200ad706731be22ba5f6c1d3d9))

- **ai**: README 补 AI 助手说明与两张界面截图
  ([`d21a41c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d21a41c97cba9b942f398e8046a6e6597b4d2d6e))

- **backlog**: BL-043 已关闭（5c66f37），记录修法与复验口径
  ([`450a36b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/450a36b1044dd9b952ccc7e3f5d255f78e5e5d94))

- **backlog**: BL-045 已关闭（e5b949e），记下无本地库的复现结论与修法
  ([`79741a5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/79741a56484ab2a7eb1c88574b2f6e292591da12))

- **backlog**: 登记 BL-042（发版空正文，已关闭 6bbc849）与 BL-043（CI mypy 长期红）
  ([`0f73dd6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0f73dd6608427f2ce529eb6d8a52c4b5efc2c055))

- **backlog**: 登记 BL-044（行情时间炸弹，已关闭 e13c553）与 BL-045（CI Qt 噪声偶发）
  ([`7e4408b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7e4408b032259c2cb8327720c6f583a766813b7b))

- **qml**: 三个组件的超长块注释迁入 docs/dev/qml-notes.md
  ([`e01e31f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e01e31f6a69c7d44f73c05b95f9507d3a6ece119))

- **ui-blueprint**: 补大盘与关注页的图表交互（缩放/区间/放大）
  ([`9560961`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9560961a3ba84028b15270e54ac0e6bc177d1775))

- **大盘指数**: 把 79 行模块规格迁进文档站，代码只留指针
  ([`47c87df`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/47c87df679572b76eb235c648338ad435ca05926))

- **实现说明**: 4 个超长模块文档串迁入文档站，代码留指针
  ([`6a30285`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6a302853c50d1868ad797511695b44d4b8a66f81))

- **模块说明**: 26 个函数级文档串迁入附录，代码留指针
  ([`22cbe4f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/22cbe4f48aa67b818cdbebf9d876060817367f7b))

- **模块说明**: 32 个模块级文档串迁入 docs/dev/module-notes.md
  ([`2b675fd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2b675fde1e537d38d8da7af60179032330653b16))

### Features

- **ai**: AI 悬浮钮可拖动，默认仍在内容区右下角
  ([`7c6adf8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7c6adf86820f421baf00e8153300177a44b6e37b))

- **ai**: AI 配置并入系统设置，删除独立配置对话框
  ([`7b42086`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7b42086c5be13a1771c4df908d770d65da9aa96a))

- **ai**: 右键菜单跟随主题 + AI 感知当前页面 + 输出预算修复
  ([`985bcc4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/985bcc414bc014a40c84b97de7da135557bb820f))

- **ai**: 合并 AI 能力升级补丁（多协议、MCP、流式模型与会话存储） [skip ci]
  ([`0554aab`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0554aabb949b67fb9bf07d4ab0f9d53d6cb9cf83))

- **ai**: 图片问答（附图 -> 压缩 -> 多模态消息）
  ([`5f44a28`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5f44a283cbc08a0525a4aef5c9f810a80d21671c))

- **ai**: 对话改为右侧停靠边栏，不再用浮层
  ([`f659c48`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f659c48da03c557662ab53af362f1407ea0b60df))

- **ai**: 市场分析工具 market.analyze（趋势/波动/流动性/竞争度）
  ([`42425b3`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/42425b3542e6d4a074ca01b3c0aa71ad7ed00a7b))

- **ai**: 思考过程可折叠查看 + 运行中实时进度 + 输出上限交给用户配
  ([`9d0dbd3`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9d0dbd3f0cbe12f96f0ee63697b05053d270c0d9))

- **ai**: 落地 AI 工业决策助手（只读工具层 + 四页内面板 + 对话悬浮钮）
  ([`2d3f08e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2d3f08e932bc1bc92ce88aaa2f7fd9cdab8cc796))

- **ai**: 计划提案（AI 只能提议，用户点应用才落库）
  ([`53a7560`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/53a75608d1c315d28b06722b493793fdac345374))

- **ai**: 配置支持供应商预设、获取模型、模型能力字段
  ([`a86279f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a86279f2c0af6fb442042a928471b71a5bc92d8c))

- **ai**: 采购清单提案 + 修设置页 AI 栅格错位
  ([`e818056`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e818056be4b774241b6d55a6ee028e98bdc20014))

- **phase3**: 完成 AI 副驾驶流式与工具链升级、高 ROI 业务能力与 CI 护栏锁死 [skip release]
  ([`d078151`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d078151a1491adcdaf48ecc704ad0dc1d677ffca))

- **theme**: 合并莱茵主题补丁（背景、转场、提示与启动页升级）
  ([`f125871`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f125871e9a70a2d1a2de65fda5ab2b200d0e7114))

- **关注页**: 三张折线图升级为可拖高 + 可放大
  ([`bcae866`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bcae866b28cf77b46eade677bb19eaaf101c06cd))

- **大盘**: 主图可拖高 + 点图钉住看明细 + 点物品看走势
  ([`c2ee94a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c2ee94afe10480bafa9c95407ee2dbd9dd1a5495))

- **大盘**: 图表可缩放/平移/拖选看区间统计
  ([`a9ec331`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a9ec331a085b91ef211d73f0c6617d7ab93961f4))

### Performance Improvements

- **测试**: 非 Qt 档接入 pytest-xdist 并行，1805 个用例 40s
  ([`4686f81`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4686f81765e63bfdb80e8dbef3dc0a1fd973e451))

### Refactoring

- **ai**: 按新注释规范回改本次新增的 AI 模块
  ([`f0be1e4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f0be1e4ff0de5fbfd461a37514eeb29da7d226a2))

- **ai**: 补完注释回改，并修掉指向已删除 CLAUDE.md 的死引用
  ([`943c057`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/943c057d30d7177aa8ebf7eb2c6e0bfdcac90d85))

- **phase1**: 收口持久层并发、数据公式与全局事件总线三大中台
  ([`96b1b58`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/96b1b58b0e31696c3d03e23118037645a8c53160))

- **phase2a**: 拆解三大业务巨石并将 Bridge 层 SQL 全部下沉至 services
  ([`f25ce26`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f25ce2671752f097be8eb005753351519f535f92))

- **phase2b**: 全主线程异步化、共享 QML 引擎与大页面拆解
  ([`50120a4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/50120a4f71d4671d2bbbd934ba591ca380fdb74b))

- **注释**: 删除纯历史叙述段落（只删行，不重建文档串）
  ([`85276c7`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/85276c7c73736f065e39af81af7eca10592eb81b))

### Testing

- 合并 all-fixes 补丁中的测试整理与隔离修复 [skip release]
  ([`1ede05f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1ede05ffd3d8ab93e76906b5ae6a1ca344a9c3a3))

- 清理冗余 UI 与重 Mock 测试并合并碎片测试文件
  ([`a6453bd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a6453bdeb6ea4738b6b8c2a1400e4af05b8a25ad))

- **qt噪声**: 建 QML 外壳前替掉 hangars/region 数据源，修 CI 无库时的 CALL ERROR
  ([`e5b949e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e5b949edb7788863e344b3ecb2f113fc9bab7072))

- **并行**: 给 16 个真碰剪贴板的用例加 xdist_group，并记下两种分发的实测差异
  ([`6845b4e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6845b4ee88b66ae471830d1dd6a096624744e26f))

- **查询盘**: 行情时间改相对 now，修两条「三天后必红」的时间炸弹
  ([`e13c553`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e13c553f246c4f0a4ce7ec5edf8804c42595d543))

- **跑测环境**: 修 CI mypy 报错 —— QCoreApplication 没有 topLevelWidgets
  ([`5c66f37`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5c66f377137bd507bfc54beb7e3aa6773ced7d22))


## v0.27.1 (2026-11-12)

### Bug Fixes

- **启动**: 单实例锁按进程创建时刻区分 PID 复用，残留锁不再静默阻断启动
  ([`0786e91`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0786e91b0dff48a5da417e640353d15fc586c61f))

- **收尾**: 合同页滚动保持 + 剩余静默失败收尾 + fast 档切纯计算
  ([`4359514`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4359514a78f382a48260029ed681cd7e4a29d6f2))

- **计划/规则/sde/测试**: 无料造物拒绝启动 + 结构改件成本 + 静默失败收尾 + 测试清理
  ([`7a29337`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7a293372a6f66cac4f3608a5ec8b51749101d363))

- **用户报障**: 订单首位改全市场判定 + SDE region_id 回填 + 官方 MER 指数篮子
  ([`ac8d668`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ac8d668e61279500d272af6cd496cbde58eb70f8))

- **用户报障**: 计划材料逐线取整 + 子项成本快照 + T2 蓝图成本全链路
  ([`c014d0b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c014d0bb0bd19e636bbbb04b4f9aa55dee18f1e1))

- **路线c**: 审计缺陷全量修复第一批（状态机/数值/契约/工具）
  ([`2db26ff`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2db26ff4af90f33702892e461f68ca2f35056fb7))

- **工业/市场/台账**: 重放撤销的修复（D1）并恢复 20 条台账（D2）
  ([`3489034`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/34890347719ff1542289c1e011042f07ae21c775))

### Documentation

- **backlog**: 登记 BL-041（单实例锁 PID 复用）并结案 `0786e91`
  ([`df7b037`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/df7b03764cd822f33b85e49b995ecde6d6ee7599))

- 收尾文档同步（fast 选档 / testing 现状 / backlog 状态）
  ([`bae2786`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bae2786660509604ba68081771689f602313d5c0))

- 再生成 API 文档并同步用户/开发文档与台账（路线 C 第二批 D）
  ([`d143e36`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d143e36282448d5e1884f5a79220ed8fd6bdb3e0))

### Features

- **大盘**: 指数历史点位不重算 + 只增量补今天 + 持久化缓存（路线 C 第二批 C）
  ([`d534d68`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d534d6886c50ed60264e2e00aa359a99c694d6c5))

### Refactor

- **ui**: 清理死链功能链并修复界面状态（路线 C 第二批 A）
  ([`8698a2f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8698a2fb660287d8bfb28d58339fe176b1d46a55))


## v0.27.0 (2026-10-17)

### Bug Fixes

- **industry**: 修启动小助手刷新列表后滚动位置跳回顶部
  ([`ed2780f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ed2780f6de4f13d255de43f05f627672f2a371ea))

- **industry**: 发明结果回填框的「每张 0 流程」——缺 breakdown 时回 SDE 取权威值
  ([`470a966`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/470a966351decdb1e5c7967200d7424f1ca3aa5c))

- **industry**: 科研作业时长补 3388 减免，去掉误用的蓝图 TE
  ([`5f502eb`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5f502ebd0be7283cbced18ea2c0d68702d885759))

- **market**: PLEX 历史改走官方全域市场 region 19000001，历史拉取加前置过滤
  ([`ad9ef4e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ad9ef4e5a9f73d9c10c1c01aab0c5b055b836199))

### Chores

- 钉住 *.sh 为 LF，修 WSL/Linux 下 scripts/*.sh 跑不了
  ([`aa4a9c8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/aa4a9c8d1d16e1f48163b56e9f68354cd35fc0a3))

- **revert**: 撤销误推送的 0.27.0 发版与本轮工业/市场修复
  ([`4ca4d46`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4ca4d464de37bcc356224e3d1ffb50e7d8819b05))

- **版本**: Uv.lock 的虚拟包版本同步到 0.26.2
  ([`cda3b7c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/cda3b7c5088f642543abe6bd135cdc5315e90df2))

- **版本**: 版本号回退 0.27.0 -> 0.26.2，移除 0.27.0 的 CHANGELOG 段
  ([`a42a01e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a42a01e98c172adf3f49db5e8cbba5a6dcc17eea))

### Documentation

- 台账结案 + 知识库补科研时长公式契约与首级近似说明
  ([`79bf12d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/79bf12d339abc2de5b9fd8eb6fb8d73fe2d1e53b))

- **backlog**: 登记 BL-019（发明回填「每张 0 流程」+ 尝试次数漏乘 parallels），状态已关闭
  ([`8a36ad9`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8a36ad9cef93a8df454041ddf4e7e2198105b2a3))

- **backlog**: 登记 BL-020（小助手刷新后滚动位置跳回顶部）并结案 ed2780f
  ([`5dd2743`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5dd2743eceab5935153aaa5f86de35ac3dc9aaa2))

- **工程化**: 补决策因果链归档与缺陷台账，全量文档索引下沉到 CLAUDE.md
  ([`af6b81d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/af6b81d194581e4098897c3bfe7b44557c622ca3))

### Features

- **industry**: 发明结果回填改列表式批量填写；修正尝试次数漏乘 parallels
  ([`0a6cdf7`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0a6cdf73768a3793ac9a22b92c8568f0f2cb2909))

- **industry**: 生产计划右键加「立即完成」，不等倒计时走完
  ([`faa13b4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/faa13b4484ca95a96363a4bce11533db1c9ee7c2))


## v0.26.2 (2026-10-10)

### Bug Fixes

- **库存估值**: 最低卖单价被离群挂单带飞 —— 加可信度判据并剔出资产总额
  ([`e0e6b64`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e0e6b6499cfa999bddadf617e96de3687031b830))

- **文档+隐私**: README 重写为面向用户的宣传文档；测试夹具脱敏
  ([`16d1843`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/16d18430ca58b049087c977e1c46593b13b085e2))

- **核算/筛选**: 修测试蓝图取错配方、自制成本口径、查看核算矛盾与筛选重判
  ([`397cffb`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/397cffbfa1bd50128084afb36174acb50aae1502))

- **计划表**: 成本/利润改个人口径、价格更新后自动重算、类别筛选改下拉
  ([`ea4b943`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ea4b9437c0cd5fe2b6a0a1fdadaf7a099f33e220))

### Code Style

- **设计语言)+chore(注释**: 同种语义的界面形态统一；注释去陈旧与复述
  ([`bf3fdfa`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bf3fdfa58de193da74418a3c95abb67c461cb055))

### Continuous Integration

- **release**: 回退发版路径补上 CHANGELOG 说明（不再拿提交正文当 Release 说明）
  ([`c479ffc`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c479ffcc6de2c8055b4002542ddc226461806f36))


## v0.26.1 (2026-10-06)

### Features

- **自制成本**: 查看核算 / 采购小助手 / 生产计划大表三处加「自己造一件要多少钱」列，用来判断一件料
  自己造还是买（口径：料钱 + 作业费 ÷ 单轮产出，制造与反应产物都算，无配方显示 `—`）
  ([`9ac3a1c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9ac3a1cc5faa9573d6abea9e57352ef6de789c6b))

- **工业规划**: 改材料机库时问一句「绑定的蓝图要不要一起挪过去」，点「是」才动库存
  ([`59b3e65`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/59b3e65a8d77b98a90c73db6653da5297d25014e))

### Bug Fixes

- **工业规划**: 蓝图不在材料机库也算启动短板 —— 小助手/启动闸门显示「缺蓝图」并说清蓝图现在在哪个机库
  ([`b385df1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b385df1a7e8e72c57b97d27ba40de5146ecb252a))

- **科研**: 产线小助手/计划表显示物品图标；双击复制的蓝图名给输入 T1 而不是产物 T2
  ([`bc22752`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bc2275263d728016a761bf4e84995432de733b80))

- **库存**: 新建机库后仓库管理与采购入库立刻可选；入库机库选择收敛成一份
  ([`bac2388`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bac238817856525a1b01905b3a37e2c7bf5b1363))

- **工业规划**: 「填料总表」列出科研材料（数据核心 + 解码器）
  ([`b1afced`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b1afced88d113d24eda4f5d23b06289910901600))

- **工业规划**: 科研材料进待采购 + 蓝图绑定按活动解析输入蓝图（发明要绑 T1、拷贝绑被拷的 BPO）
  ([`bcc87ca`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bcc87cafb3c279a6063e5cfcecd9a64a1b515a21))

## v0.26.0 (2026-10-05)

### Features

- **异动榜**: 只留有参考价值的条目 —— 流动性/稳定性门槛、抗污染窗口价、`极端` 标记
  ([`e6f5bc4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e6f5bc46678e6deea177e6174cf72ef45da942d9))

- **市场监控)+fix(工业规划**: 大盘与关注页重构、异动榜可用化、性能与分类口径修正
  ([`3c051e9`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3c051e91ea02667b2c295f1424e9f9af52f5f03f))


## v0.25.5 (2026-10-03)

### Bug Fixes

- **备料**: 子线已覆盖的自制件缺口不再报「材料不足」，改显示「等待子项」
  ([`670ae64`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/670ae64ef246075e9f278488b7c0f6f4376ffbed))

- **库存**: 同名多堆必须累加后入库，否则只写最后一堆
  ([`b1539e0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b1539e03964b490b7282f1d746fb3668c991c972))

### Chores

- **release**: Uv.lock 同步到 0.25.4
  ([`d9b1160`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d9b1160b92678dc7f46e7f9a13d5f4ba7d130bc1))

### Continuous Integration

- 去掉永远失败的 Codecov 上传与无人消费的 --cov，日志不再刷 Token required
  ([`994833a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/994833ac5295e23c8304ea2a794feb07b9267e0d))

### Testing

- **CI**: 修掉无库环境下的进程 abort 与容器单例污染，非 UI 档 0 failed
  ([`34850d5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/34850d53b9ebf2a1824cdef74afcc5f11e908907))

- **标记**: 11 个加载 Qt 的测试文件补上 ui 标记，让「非 UI 档」headless 安全
  ([`19393f1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/19393f12244457ab5523cdff116c620835084a5f))


## v0.25.4 (2026-10-01)

### Bug Fixes

- **ESI**: Token 端点 5xx 退避重试，文案不再误报「授权失效」
  ([`c563181`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c563181e43d1fd3f1cc7beb878e0c1d5b77056b4))

- **查询**: 资产折线图本月档位、x 轴日期，订单列表条数与取数
  ([`51294c2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/51294c2b9dc2f1403ccba13f63af71b771661ae8))

- **计划**: 递归拆解只作用于本次母项，不再全库重放
  ([`b0c66e4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b0c66e47a8738f8d3eeeebf28dba4d6e22463ba8))

### Chores

- **release**: Uv.lock 同步到 0.25.3
  ([`14d7e32`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/14d7e326b1ea0538465c7dbffa11b9eed016a9a1))

### Continuous Integration

- 只跑非 UI 档并补 -s，修掉 offscreen 下的批量 ERROR 与 62% 段错误
  ([`790e12a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/790e12a2358aec2a5832a5f761a3eb23c6799702))

### Documentation

- **api**: 重生成 API 文档
  ([`97f867a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/97f867af14343a2908135d3c0189b246dc02337c))

- **发版**: 补「本地一步发版」—— PYTHONUTF8 + GH_TOKEN 一条命令走完
  ([`2f8e451`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2f8e451018615bb4c8525d6b42b823d5c6ad0c71))

### Features

- **仓库/蓝图**: 一批用户报障与新列，价格来源可选
  ([`353f9ec`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/353f9ecb2c1df89ea64ec6d770747330426420b1))

### Performance Improvements

- **订单**: 复用 APIClient/session，取数稳态快约 2.9×
  ([`a2b0ec8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a2b0ec8ba155e26904bd50c9084345954bc59357))


## v0.25.3 (2026-10-01)

### Bug Fixes

- **工业/查询/设置**: 用户清单七项缺陷 + 数据备份/还原 + 三处自查真问题
  ([`5f9a6d1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5f9a6d162114d2082a10a9488addd30b9d03e0c7))

- **查询**: 「全物品」与搜索框不再互相顶替 —— 修回不到查询详情
  ([`1ddc483`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1ddc4837f694170b72a7e7386b3e8dc6a9e7f78f))

- **查询**: 首页的「全物品」面板去掉制造/贸易评分按钮
  ([`3c55ba6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3c55ba605ce2db3df60b4340356b6d34fa1dcb47))

- **窗口/查询**: 无边框窗口吸附与边缘缩放 + 全物品区域/性能/卡顿
  ([`8157650`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/815765022e702eee3d539d107bdc734535c44768))


## v0.25.2 (2026-09-27)

### Bug Fixes

- **产线/工业**: 子项行不能部分启动 + 行内动作在 QML 信号处理器里弹框导致闪退
  ([`89b6723`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/89b6723ab06fc24ae655bd29d3033a3f17a32523))

- **工业/蓝图绑定**: 绑定弹窗多选后一次性写库、滚动位置不再回顶、列宽贴合内容
  ([`dd10834`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/dd108342d415c247f3fe4d513f2c334685ca1984))

- **工业/蓝图绑定**: 绑定弹窗补上 Shift 连选，口径与计划表一致
  ([`a673c9b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a673c9ba466fe6d587d2cd83e1c957f2e52c2c1f))

- **工具**: 快照/测试的临时工作目录不再泄漏 —— 跑完自清 + 启动时清历史残留
  ([`c62695f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c62695f804c77a926f679ff72f6ff240f8bbdeb1))

- **界面**: 五处「勾选即重建整个行模型」清掉 —— 导入预览/机库清单/机库设置不再整表重建
  ([`380b55b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/380b55bf1299431394883f29ee199375da288d17))

- **窗口**: 置顶不再持久化 —— 所有窗口一律以不置顶启动，点了置顶按钮才置顶
  ([`0501ad9`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0501ad93d1ce4df4e41a2bb26b6b5bd24e4be32f))


## v0.25.1 (2026-09-26)

### Bug Fixes

- 版本一致性静默失效 + 单实例探活会杀进程 + P2-2 索引改判 + 三页收尾修复
  ([`d57935e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d57935eba5840124ab2e425e9451ed5a38e8df69))

- **外壳/估价/贸易**: 主窗口越界回正、估价页按钮分组、贸易页改读本地价并提速
  ([`b704207`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b704207a4be670d4e9bfb46d28db802eb61a1eb2))

- **贸易/工业/合同**: 三页审计问题修复 —— 线程生命周期、异常复位、重算补算、详情串号
  ([`69dd036`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/69dd0362a1ee548342bf005a8b0fd2be1eb53c6e))

- **退出期**: 运行中线程被连带析构导致 Qt abort + QML 表头空指针
  ([`851c554`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/851c55487716a039f2562b42932f676c15cfced0))

### Chores

- **文档**: 删除两份已过期的历史存档审计文档
  ([`b4e3338`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b4e3338db5671977d572322d8d4a1450455df12b))

- **工具**: 新增 dsh-worktree.json，声明 worktree 项目约定
  ([`1a5c80c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1a5c80cfcb2470d90ecc487263529dc387848473))

### Features

- **界面**: 汇总表双击复制 + 「人物占用」改用仪表盘面板并按已规划统计
  ([`6d885e0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6d885e07524f767006fca367e2e246f798a271d5))

- **工业/贸易/查询**: 六项改动 —— 科研容量、逐条下线机库、行内启动、占用面板、图表竖线
  ([`b626a9e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b626a9eb8b2afe8ebcadeb96f84b3cd7fb7a4883))


## v0.25.0 (2026-09-20)

### Bug Fixes

- **ESI**: 军团钱包 scope 拿不到 —— 重新授权不带上它，功能不可达
  ([`f3eb341`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f3eb341c1c7aef3d456d0582baa89274b605ba38))

- **价格**: 消除价格更新 worker 的 import 死锁
  ([`4195308`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/419530892f9c153b965d16a4c48eb6223d367bf3))

- **工具**: Worktree 删不净 —— 补回被冲掉的 purge_tree
  ([`10b1427`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/10b142763c1a42fc790286399e1462e88ca46124))

- **挂单): ESI 同步清掉无归属的历史行；feat(ESI**: 可选把军团钱包计入余额
  ([`6b57b8e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6b57b8e2e8131513f0fd9e64958442bb70c0801e))

- **挂单): 旧导出不许覆盖 ESI 数据；feat(ESI**: 两次同步之间也算卖出/买到
  ([`41e4fef`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/41e4fef02c5ba6da64954f161f0436ce00313a7c))

- **采购小助手**: 买卖差价按数量算成金额 —— 原来给的是单价差
  ([`b90b25e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b90b25eba34cf7ec0a8568abc637e14fcc4611da))

### Chores

- **deps**: Uv.lock 对齐 pyproject 版本 0.24.2
  ([`d78e645`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d78e645d1ea385fefc8fa7f1d0c78539f1f8a4de))

- **文档**: 对齐 gen_api_docs 漏生成/漏更新的 6 页
  ([`4a192b2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4a192b242cb1c95c53ce3af76d6c8aa8ad51332f))

- **格式**: Ruff format 收尾 —— order_export 与对应用例
  ([`00391c6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/00391c6883a19ca77f17bbe5a900135d64a79a23))

### Features

- **ESI**: 从 EVE SSO 拉取角色技能/队列/植入体，与手工填写并存
  ([`50202a5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/50202a5df68b0713da2907c3ec0949de378deaed))

- **ESI**: 拉取角色钱包余额与未结挂单 —— 挂单变动按角色分组比较
  ([`34c7b51`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/34c7b516b534258a37752acb7c7d2c845aad2690))

- **合同**: 拆成拍卖/物品交换/运输三个子页，修好拉取链路
  ([`d2bc9e8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d2bc9e82df522f5abaa13c5df03647409ff1285a))

- **合同**: 页签改分段控件、按发布者反查、图标与价差自动补齐，两张表可排序
  ([`abc2132`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/abc21320a8081434fc2af651578dab87aa87dda3))

- **导入**: 交易记录剪贴板导入；三个窗口的宽度与重叠修复
  ([`a9b1a6b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a9b1a6b1efe3541f3439534fc91b5ba009b3dce7))

- **贸易**: 市场贸易页改成 A→B 全品类价差排行，新增购物车窗口
  ([`9b8b863`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9b8b863fe6d1743060439dc4b4abf7c74f00982f))

### Testing

- **取价**: 缺真实 database/ 时整模块跳过 —— 不再让 CI 的测试 job 因缺库变红
  ([`07cc4a8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/07cc4a8395e7d63807c801f79a04dd77ff7fb614))


## v0.24.2 (2026-09-20)

### Features

- **工业制造**: 编辑计划加发明预期面板、对话框按可见行数自适应；生产计划表删掉「成功率%」「解码器」两列
  ([`8020026`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/802002633cfc934fe5e1ad59c9c645fd597c93e2))

- **估价页**: 价格取自可改贸易中心 + 精炼价值入表 + 人物读真实技能 + 按钮重排
  ([`e540d2f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e540d2f1afcc01a9fb0363f9b874837ed56dbafb))

### Bug Fixes

- **科研链路**: 研究完成提升绑定蓝图原本的 ME/TE（不再写成物品的幻影库存）、发明材料按尝试次数计并含解码器、复用计划清实际产出回填；蓝图类型门（拷贝/研究只收 BPO、发明只收 BPC）与未绑定拒绝启动
  ([`d4be179`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d4be179bdb0385829629286ffdbd2a21937dfa12))

- **绑定**: 改流程 / 并行后按新参数重新对齐蓝图绑定；覆盖条数按份数（容量）算，并行发明不再只绑一张
  ([`68b32a1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/68b32a1d45898d30efcdd7b0f0bc9adc1304d157))

- **常量**: Hek 的星系 id 写成了 Uriok → 系统成本指数一直在取别的星系
  ([`e602c33`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e602c334a8da5b228d68cd2275139e54933fb5fd))

- **机库设置**: 大括号错位 —— 「默认机库」页被塞进 Tab1、删除确认条顶替成第二页
  ([`6dd0d08`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6dd0d08e95795c770b6dd6f0d452efa52caa5155))

- **仪表盘**: 产线条分母取最大值 + 涨跌基准按档位 + 卖单置顶
  ([`6946360`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/69463602f60c192dfe2ad74e89bae9c763d609c9))

- **工具**: 新开 worktree 报错 —— 恢复被并发会话冲掉的 WorktreeCreate/Remove 钩子实现
  ([`527c4e1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/527c4e101d4c351746bc61299700d74ee8e93227))


## v0.24.1 (2026-09-19)

### Bug Fixes

- 修发行版两处崩溃 —— 幽灵 import 与 SQL 缺 AS
  ([`c73222e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c73222ecfb02ef8037ba2e83c3bb80585a5bf1f0))

- **机库设置**: 右侧编辑面板被 Repeater 包住 → 不被 Layout 布局，压住左侧机库列表
  ([`34c2d52`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/34c2d52d00efd1bc81580e7ecaddff7b79baf075))


## v0.24.0 (2026-09-19)

### Bug Fixes

- **查询页**: 候选不再截断，并排除无用类别（清掉候选里重复的 ♦ 条目）
  ([`56d5580`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/56d558093f27eb2b84acbff2d0cb7658d53503e6))

- **查询页**: 空搜索框反复点击都要弹历史，候选弹窗开关改由桥的显式信号驱动
  ([`fcc2f31`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/fcc2f31f77fc58cde3c359a90c5859c5a1dfd079))

- **查询页/工业页**: 修闪退与两块空面板；查看类窗口独立化；搜索收紧为前缀
  ([`910349a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/910349afae7190e5ced9c9497d778cbd1883acae))

- **窗口**: 标题栏拖动失效 —— scenePosition 在本机 Qt 取不到；同一次按下只起拖一次
  ([`e8b9be5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e8b9be51917aa94d58d0616e0b467162ce54a160))

### Chores

- **deps**: Uv.lock 中本项目版本对齐 pyproject（0.15.4 → 0.23.2）
  ([`6bc3dcf`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6bc3dcf992b8b1c878a087c539b9eeabd7a4687e))

- **测试规范**: 加测试判定表与体检工具，修 target 档误匹配
  ([`3eacaa0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3eacaa03b6939492c061832df2676da71cd94cf2))

### Documentation

- **测试规范**: 修掉与判定表矛盾的旧耗时数字与「提交前跑 full」
  ([`a4635f3`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a4635f3d86d8d5397980a5abd91164160bca9bd6))

- **测试规范**: 判定表 mock 行细分「替身契约」与「实现细节代理」
  ([`f5ec120`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f5ec12006cbc7ef27a3e82050cd6f3e5dce34d64))

### Features

- **查询页**: 候选带图标并按名字去重；精炼接上矿石专精；工具栏去掉两个按钮
  ([`5dfad47`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5dfad47f7c775c9d48ba7b48cc53bddff3e258a4))

- **查询页**: 去掉结果表格，候选弹窗即匹配清单；候选不截断且排除无用类别
  ([`a05d127`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a05d127a0f3f9ce623b9d4e58c137e9e6139143e))

- **查询页**: 精炼面板按所选人物的技能算产率，并支持数量与站点
  ([`5718da7`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5718da77b6fc3d5ea063809b0409d999a418377d))

- **科研/工业页**: 修发明三处口径（SDE quantity / 技能成功率 / 流程×并行）并改造科研对话框
  ([`ac6e2ed`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ac6e2ed387545695431177a829d1a72d74e574f1))

### Testing

- **清理**: 按测试判定表删纯样式用例与零信息断言
  ([`7e00ab1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7e00ab18c90982cadb18c23a242aad7e04afdfcc))


## v0.23.3 (2026-09-18)

### Bug Fixes

- **SDE缓存**: 复用本地已存在的 sde.zip，不再重下 112MB
  ([`e72c5b2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e72c5b29b9aa62b2ed4644cbd8081d739637b09c))

- **SDE缓存**: 提取改原子写+完成标记；下载补 429/503 退避重试
  ([`481e997`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/481e997bd2674df648e92464248a4bd01c380500))

- **发行包**: 打包前对模板库做 WAL checkpoint
  ([`caab9bd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/caab9bdce2412ae25c9b952713eae8938907ad02))

- **发行包**: 打包前无头生成模板库；产物改白名单，缺文件即失败
  ([`80977c2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/80977c2ba4d446d2538bbdd95739678e6cada637))

- **数据库**: User 库备份失败阻断迁移；迁移缺失不再静默推版本号
  ([`bf40064`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bf40064f7828499f9ac41a3726b05215634bcb44))

- **材料计算**: 单件材料豁免下沉到底层函数，修 BOM/计划路径少要一个料
  ([`b588775`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b5887754b0100519863e83731ec9f41b94e25f18))

- **计算**: 技能系数按客户端 SDE 文案校正；制造补蓝图所需技能 1%/级
  ([`dca925a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/dca925a8dee1456010c7f5062afa3115f44c3cfc))

### Chores

- **工具**: 新增 scripts/new_worktree.py，建 worktree 时自动带上本地运行数据
  ([`a11b8d1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a11b8d103b6f44ef057d8f647bc7236e50cd5a5e))

### Performance Improvements

- **图标**: 分批提交下载任务，首启堆峰值 87.1MB → 20.1MB
  ([`a92d233`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a92d2333e8776930c6d63fc1c8948d4bff421a77))

- **蓝图**: 补蓝图表查找索引，逐件研究成本 784ms → 56ms（200 件不同物品）
  ([`7bcc37e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7bcc37eec178d60f2f400c495c2c8e661da19ea0))

- **评分**: 批量重算 30.0s → 1.81s（材料价/EIV 批量预取 + 研究成本整批一次算）
  ([`44d6187`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/44d6187f2841f809c12f3a8bc8c228b2fcfa667b))

### Testing

- 消除未 await 协程警告；把恒真断言换成真行为断言
  ([`4326ac0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4326ac068d5d1836c7408e7ca1efcaaa8b2c2c7c))


## v0.23.2 (2026-09-18)

### Bug Fixes

- **生产规划页**: 工具栏控件统一尺寸；列宽贴合内容
  ([`ad56e2c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ad56e2c98e6f9400dd304b92f58d44f5bb9ebbd6))

- **仓库导入 / 窗口**: 剪贴板导入提速；最大化拖动先还原再跟手、对话框补属主窗口
  ([`38a074a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/38a074aba537dd810d9881a6d279f785d6c0086b))

### Features

- **查询页**: 仪表盘六项按反馈重排；订单变动弹窗联动钱包
  ([`2834346`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2834346431f9e50765aae4aa65aa88d02f94cf2e))

## v0.23.1 (2026-09-17)

### Bug Fixes

- **数据**: 回填 item.category_id，恢复失效的术语一致性校验
  ([`6de157c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6de157c163197a5504a9dbd8219c8fe0c5f90328))

### Chores

- **流程**: 修 7 处失效护栏、收紧 plan-auditor、两份 CLAUDE.md 重组
  ([`d96651e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d96651e2760cd5b94b1579ce8fc36409d8169e00))

### Refactoring

- 消除四组逐字复制、删死代码与兼容 shim、测试 2526 → 2281
  ([`d9e278e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d9e278e7f7065d80c492b2dd7aca41c568944d9c))

- **取价**: 合并两处等价 SQL，消除「改价需两边同步」的分裂点
  ([`11860e9`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/11860e921b65db8c80a1fe00a6dfb63af6fcbd0e))

- **工业页**: 删掉恒为真的历史开关 headless_host
  ([`4866092`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4866092b755b311d1a9e39bcd5eeb1308eed19db))

### Testing

- 修 UI 套件 flaky 根因、恢复分层护栏、同步文档实测耗时
  ([`b1d2cb0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b1d2cb0c99b1d9e9544a762e2abe46eace632360))

- 删掉脆弱的源码字符串/几何/signature 断言（判据：改实现就该允许过）
  ([`5468ce2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5468ce2ef3454fa040ce55f7629de6973c29cbc2))

- 推广剪贴板有界等待，消除 4 个文件的竞态 flaky
  ([`b200def`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b200deff1a83f1ea2dbda6f82e0fa0535c66f6a6))

- 改强 52 条弱断言、修 1 处空转 mock（D 批次）
  ([`02841e2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/02841e20711568782e927a780247fb78e0b81e76))


## v0.23.0 (2026-09-16)

### Bug Fixes

- **工业/采购**: 自制件按全量计划排除；启动小助手选中与占用条几何；采购表列重排
  ([`79acec0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/79acec0b8c6b31724687b28b03b2ece43dd4b134))

- **材料**: 需求改按整批取整，修「材料够了却报不足」；计划表新增「材料不足」状态
  ([`56dbb6d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/56dbb6d2df338596dab5fe150dc85c508a658175))

- **查询页**: 修「选中一行后进程退出崩」；挂单导入对齐真实导出格式
  ([`2089c50`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2089c508c8dbefd3d996c1faeaa3c89b8560107f))

- **查询页**: 修两处用户实测缺陷；补挂单导入确认框与文档
  ([`d8d1fd6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d8d1fd6ab8c7080fb0e2ae61917c1e98694c5fb1))

- **退出**: 关机时拆掉工具窗的 QML 场景，修 528 条 null 绑定告警
  ([`0d428ef`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0d428ef7b4d47158a4f25a06dbd6764d49b7f340))

### Build System

- 裁剪未使用的 Qt 模块，发行包 190MB → 80MB
  ([`3bd12a6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3bd12a681221692f36bd62e83a4e96265fc8464d))

### Features

- **查询页**: 仪表盘按反馈重排；修下拉框白底白字；产线占用改按类型分行
  ([`b17fb52`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b17fb525025252968608fa66e4fd88ed48b23d94))

- **查询页**: 空闲态仪表盘 + 有结果态详情面板
  ([`3b1f3d4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3b1f3d43c0d9b7b41914b1fc08af87062391bef5))


## v0.22.0 (2026-09-16)

### Bug Fixes

- 卡片阴影完全没画出来（MultiEffect.shadowBlur 是归一化值，不是像素）
  ([`95272d2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/95272d2870944359712d9a45d81e4b00a30b73d1))

- **docs**: README 测试清单守卫只校验每行第一个文件 + 清理指向已删文件的文档
  ([`b4e65be`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b4e65be844390ea67b124e6fec5e13b1b64f7e15))

- **QML**: 对话框没铺底色（真窗口整块纯黑）+ 标签截断 + ui 全量档段错误根因
  ([`92ad6fd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/92ad6fd8dc05167dceb8c46647f41fcffc703f74))

- **QML 外壳**: 图标整片消失 —— 语义键被当成文件名拼进了 image:// URL
  ([`f26a446`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f26a446c6fdf7ca3dc47da16841eadac8b417515))

- **QML 宿主**: 加载失败要看得见，不能只写日志
  ([`91f7b66`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/91f7b66a654a3ded9016ae5701b71e37e60507e8))

- **QML 对话框**: 父窗口不是 QWidget 时收敛成 None（为批次 7.4 铺路）
  ([`7085135`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7085135c2737088049a1313ca2cd48f5a778b71c))

- **仓库管理**: 点击命中固定在按下那一刻 + 去掉每格一次跨边界调用
  ([`33930d4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/33930d4e4b40cbd3780aa007bf5411b9d8aede51))

- **仓库管理**: 选中高亮根本没送到画面上 + 补回排序 + 收紧上半区；全项目统一点击机制
  ([`0359ee0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0359ee033460bc4a3331d7d508bf32557c89a86a))

- **右键菜单**: 二级菜单闪一下又收 —— 弹出改为延迟一拍
  ([`da4b24a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/da4b24a950aaca7feb190f8e3b5ccc9814fcc9ab))

- **收尾**: 已销毁窗口的主题监听器自收敛 + 测试的剪贴板竞态 + 重写测试文档
  ([`dd44c83`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/dd44c837760732a4828a596f7d886d63baeb90f6))

- **测试脚本**: 调虚拟环境解释器，别退回裸 python（会误报绿灯）
  ([`38a77eb`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/38a77eb35aea395c36954776bb70f7d52712decc))

- **生产规划右键**: 二级菜单闪一下又收 —— 根因是 `visible` 绑定在 Popup 上
  ([`ac42d78`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ac42d7877465c1d15f91087c371a50b84236c528))

- **界面**: 物品查询 / 工业制造 / 合同市场 补上内容区外框
  ([`45eb45e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/45eb45ec47a0a577248fa8ae12cf86c09db95224))

- **表行点击**: ListView 里的命中少了 contentY，滚过就点错行 + 母项拆解/移库迁 QML
  ([`faf2a04`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/faf2a04e4dad0e2afc0f73351689187c40d863cd))

- **计划表**: 点击命中固定在按下那一刻，双击语义改为可靠可达
  ([`5b3068f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5b3068f26fb9158551550c0eea93bbb0e22ec296))

- **退出**: 先拆 QML 场景再让引擎析构 + 关闭延迟一拍
  ([`1fb5378`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1fb53782653635671b40c12b0ca5f66fa257184c))

- **退出**: 点关闭后 FluentWinUI3 成片刷屏 —— 只丢退出期的 Qt 内建 QML 告警
  ([`6783682`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/67836825b5924b24b6c1462d09c06b071da9e2b5))

### Chores

- Pre-commit 正装进 .venv 并重装 git 钩子
  ([`92de6f5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/92de6f55a86e2a984dd7bdf29ca35f4e95b0fa47))

- 清掉四处已确认零调用者的死代码
  ([`1cd2e6f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1cd2e6f961b9733d97050d9bf0ca21e8c799ce7f))

- **QML 迁移**: 拆掉 conftest 的第一道墙 + 文档改指 QML（批次 6.2 前半）
  ([`0dd20ff`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0dd20ff0519fca1048d096bce7757edc7997d59a))

- **快照**: 给本批 7 个新对话框登记快照工厂
  ([`77722e1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/77722e17e94efb03195236f88c5167f57716a110))

### Code Style

- Pre-commit 钩子升到最新版并全量格式化
  ([`5f81a47`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5f81a47a78676ba990fecc1a8ac07aee2281f36d))

### Features

- 三个工业对话框迁移到 QML（Fluent Design 阶段 4-2）
  ([`9d4ca26`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9d4ca26eaffd5f694279d406b85fd95809e66e36))

- 三个汇总类对话框迁移到 QML（Fluent Design 阶段 4-3）
  ([`1f162a4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1f162a4ce04ae03b7801d68550e93a00993d5bda))

- 主题收敛为 Fluent 双主题 + QML 控件主题化 + 修复启动死锁
  ([`2b191f2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2b191f21fb5ab237677238f375ae3e87329b6c1c))

- 仓库管理页迁移到 QML（Fluent Design 阶段 3-5，阶段 3 完成）
  ([`97d34d0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/97d34d0170ccd9eff30a0f3378cd999554b8820e))

- 价格监控页迁移到 QML（Fluent Design 阶段 3-3）
  ([`cb971b5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/cb971b5043d0da8fc863f634a632d53d8b894260))

- 估价页迁移到 QML（Fluent Design 阶段 1 试点）
  ([`1e94885`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1e94885200ffa116aad46b1ed828e0afd501a335))

- 原图权威化 + 剪贴板导入加固 + 部分启动 + 甘特图排期
  ([`06d0e15`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/06d0e15adf24baf32a71ca60e57b482555cdbf0c))

- 取值对话框 / 物品搜索 / 材料覆盖迁移到 QML（Fluent Design 阶段 4b-1）
  ([`ca0c91d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ca0c91d6897eba90d38a8abc4697df39a2cb60e9))

- 合同市场页迁移到 QML（Fluent Design 阶段 3-4）
  ([`d7f9c45`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d7f9c45d0d212a8aed66c4bc80d5fae292f26651))

- 合同详情 / NPC 卖家 / 星系搜索迁移到 QML（Fluent Design 阶段 4c 部分）
  ([`bf1dde0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bf1dde021dad330296a24466a168c2181f76ff8d))

- 子项并行配置 / 子项大规模产线并行迁移到 QML（Fluent Design 阶段 4-5）
  ([`3728104`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/372810421d782d37b22b9fd5f99faaf0258b8ed3))

- 导入审查 / 蓝图导入迁 QML（阶段 4b 完成）+ 拆掉桥对宿主窗口的悬空引用
  ([`7866b0d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7866b0dba4e06b9585709d5373621e1ed1b989ff))

- 工业链路迁移到 QML（Fluent Design 阶段 2）
  ([`7ad9fa4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7ad9fa468de3c0bd678ee4307947a789d00be8ab))

- 工业页外壳迁 QML —— industry 成为整页 QML（Fluent Design 批次 5 完成）
  ([`1bb75e0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1bb75e0fae6c42aad86ef5332dc3c56ff9a55120))

- 引入 QML UI 层基座（Fluent Design，QQuickWidget 渐进嵌入）
  ([`b90b74b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b90b74be8a04d1b10757096af8e161e7ec1a0549))

- 数据初始化向导迁 QML（阶段 4c）+ 接上设置/人物设置/向导三处调用点
  ([`2243520`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/224352019e044d66851dfe960b52a85552cffe90))

- 机库三对话框（改数量/批量成本价/加物品）迁移到 QML（Fluent Design 阶段 4b-2）
  ([`84e3137`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/84e313794abec667d96a418fb5036a073b88b93b))

- 查看核算（成本明细）迁移到 QML（Fluent Design 阶段 4-7）
  ([`88a6a1f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/88a6a1f718c008b41ca00490eeba6ad19e839b78))

- 查询链路/工业收尾/设置家族等 20 个对话框迁 QML（阶段 4b+4c+4a 收尾）
  ([`227b1d3`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/227b1d316a4db1e69a402b15c24811d48be090f4))

- 母项下线时清理已完成的子项产线行
  ([`e86f5d0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e86f5d033e0c481521ef52d3f5db09f21360e8ee))

- 物品查询页迁移到 QML（Fluent Design 阶段 3-1）
  ([`bb4754e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bb4754ed0247a9999884ddb66d4bc08e1a733696))

- 研究分析 / 所需蓝图清单迁移到 QML（Fluent Design 阶段 4-4）
  ([`3baa4b1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3baa4b1b9cf0a96ae694da0ef8292b3057521b1e))

- 程序图标（多尺寸 .ico）+ Windows 任务栏身份
  ([`35840d1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/35840d1391c9302f5918b1a3225873d33ddb5329))

- 绑定库存蓝图迁移到 QML（Fluent Design 阶段 4-6）
  ([`ea00d08`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ea00d081705aaf8699b7916e9de6fac55791ce06))

- 编辑生产计划对话框迁移到 QML（Fluent Design 阶段 4-1，含对话框宿主）
  ([`edf1d1a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/edf1d1a0025ba62e588875939d4471e9f910792f))

- 贸易页迁移到 QML（Fluent Design 阶段 3-2）
  ([`4bd358b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4bd358b24fb3c79b12ac0eed7fa42904bd2f9f86))

- **QML 外壳**: 主窗口换成 QQuickWindow —— 页面宿主改为 Item（Fluent Design 批次 6.1）
  ([`1fea4ed`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1fea4edf24d1173ec4fbcf40939ff2f441e73248))

- **QML 迁移**: 原生弹窗收敛 + 启动画面迁 QML（批次 7.1 / 7.2 / 7.3）
  ([`207b425`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/207b4257b7551a5226f28151e728fa4eda9d9dd0))

### Refactoring

- 对比度工具上移 domain/（纯 hex，去 Qt 依赖）+ 补层次不变量
  ([`1f7437c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1f7437c8af44b33431a062bde6645d742dd0f449))

- **QML**: 共享层搬出 ui_pyside6 —— ui_qml 不再反向依赖（批次 6.0）
  ([`dc87813`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/dc87813de6558b5c4c0a0980901a5b17662d7ab6))

- **QML 迁移**: 删掉人物设置页的 Widgets 实现（批次 7.4b）
  ([`312f38c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/312f38c066c66fbdd95a4ac3ed8bfaf35a89629c))

- **QML 迁移**: 删掉整个 ui_pyside6/ + registry 里的 QSS（批次 7.5，迁移收尾）
  ([`eed8b00`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/eed8b00fd5e1f2a492b902f6a99cc28f758add70))

- **QML 迁移**: 删掉死掉的 Widgets 代码 —— 51 个模块收到 17 个（批次 6.2）
  ([`1a8240c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1a8240c4ef46c55958d24786e8dd8f70ce32afa9))

- **QML 迁移**: 控制器去 Widgets 化 + 工业工具窗窗口化 + 退役回退脚手架（批次 7.4）
  ([`758ac1e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/758ac1eb333c6c810e9610d00fd657fd22b32ba8))

- **QML 迁移**: 转发器下线 + worker 搬迁 + 陈旧条目清理（批次 7.0）
  ([`6403ce5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6403ce5229248d3be6d0533f3021ae2fa8198a59))


## v0.21.0 (2026-09-10)

### Bug Fixes

- 待采购主题跟随 + 三处表格排序保持 + 复制提示/按列复制 + 删除行会话内生效
  ([`690a790`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/690a790f113a5420bff184f750d0830a7209661a))

### Features

- 发明/拷贝/研究并入生产计划（解码器 + 完成回填）
  ([`5f2e691`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5f2e691b3250ce8a57271dfa83fefde214b396b4))

- 生产生命周期闭环 + 并行产线逐线计算 + 启动小助手筛选/强制启动
  ([`65ac543`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/65ac543a89ce73e52e874ad7f8a85dc8dabdc98a))


## v0.20.0 (2026-09-08)

### Bug Fixes

- 深度价取价 + 采购小助手独立置顶 + 母项拆解越界 + 默认机库设置丢失
  ([`a853b34`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a853b3486d47a7ae81977e81075c8f8dbe0bc6f6))

- 界面截断与字号自适应整改 + 界面感知工具
  ([`c45d276`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c45d276e3246e440cc99beb6bbad985dedf2685d))

### Features

- 待采购对话框双击复制物品名 + 需采购/已备足分栏 + 表头排序
  ([`d30e32e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d30e32ea726c48c2c42e1b6ff2734f046c99b774))

- 日志体系完善 — INFO 落盘 + 崩溃记录补全 + 14 天自动清理
  ([`d247b1c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d247b1c85b8348b864c091cd0313c8df3053d3de))


## v0.19.0 (2026-08-26)

### Bug Fixes

- 待采购按计划材料机库扣库存 + 复用聚合函数收敛重复实现
  ([`172d64e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/172d64e46cd88f6d92a618e0cfbdc709a3adc9a3))

- 生产计划机库重设保持子项并行/流程 + 绑定丢失修复与自动绑定恢复
  ([`5394ab5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5394ab54a06dcd09b3921c0b3fd87e7feaee387c))

### Features

- 产线小助手复制蓝图名 + 采购/仓库增量粘贴入库
  ([`f4893b9`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f4893b9ea84820735e6a7292d649555988040d5c))

- 计划自审机制 — CLAUDE.md 自检四问 + plan-auditor 第二意见代理
  ([`dda589e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/dda589e53fb83aeb6161e116657d7a29a7e76240))

- **docs**: 功能/函数速查基础设施
  ([`a0403aa`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a0403aa5751a1107718f5eb8c01435906fd7e14f))


## v0.18.1 (2026-08-18)

### Bug Fixes

- 发行版初始化修复 + 初始化向导交互重设计 + 就绪阈值统一
  ([`f6c73d5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f6c73d5c73b3ac1634a7fa8d1d12a4ac3d74fab2))

- 无边框窗口拖动标题栏概率性抽搐抖动
  ([`306b848`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/306b848ebabfd868079054dedf31fcbd6057038d))


## v0.18.0 (2026-08-17)

### Features

- 生产规划蓝图绑定/子项联动/共享合并改造 + 修复
  ([`d512b2e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d512b2e86647b85dc8cf2dcd163e56803626576a))


## v0.17.1 (2026-08-17)

### Bug Fixes

- 修复发行版打包遗漏 bootstrap/domain 包 + terminology 路径错误
  ([`d8095e6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d8095e6ee5dfaaf1ba0b5f400434aa4d8498d575))

- 蓝图绑定交互修复 + 主表格折叠功能 + 子项机库继承
  ([`cdc0ad0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/cdc0ad0761e1e20d96814543c7ff31df0aab7f64))


## v0.17.0 (2026-08-16)


## v0.16.1 (2026-08-16)

### Bug Fixes

- Clear pre-commit debt left by refactor (format, mypy, docs)
  ([`3819680`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/38196803a9f8f4e13d7d98c8837a0550f5b14fee))


## v0.16.0 (2026-08-16)

### Bug Fixes

- Repair 16 tests and cancel semantics broken by recent refactor
  ([`1b95a62`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1b95a628db179248b13aa037437125dec1585302))

### Chores

- Remove compat shims query_view/compare_dialog/inventory_view and update test imports
  ([`a29a57b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a29a57b9ec75380712e9a086776b8e348fd23255))

### Features

- Auto-backup user data before schema migration and version settings.json
  ([`5ef6e2b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5ef6e2b67cef634760cbdef6be637c057f5e4bf1))

### Refactoring

- Add APIClient.post and route remaining ESI calls through shared client
  ([`e9a7836`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e9a783607402020a6326939737721d9e8ede7c7a))

- Converge all UI direct SQL into services/repositories and sync uv.lock version
  ([`8bb9f5f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8bb9f5f68753427b909192b78f3e3bb65670f7a1))

- Extract all-items market browser queries to services/market_browser_service.py
  ([`d3ce6d8`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d3ce6d8a759da7ddeac94058e14af253848eecaa))

- Extract contract database queries to services/contract_service.py
  ([`8b69ca2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8b69ca2c47093c4e25b6e7eaa46be7536590d9c6))

- Extract implant data loading to services/implant_loader.py
  ([`17cb358`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/17cb358999f813e0d7aedac6f40aef6a32a0b380))

- Extract industry page workers to ui_pyside6/workers/industry_page_workers.py
  ([`ac50ec6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ac50ec68aa960371ef003fd761a2c034ab646d4c))

- Extract inventory clipboard parsing and market price batch to services
  ([`f4863bd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f4863bded4e4a9e57b9588ce2b58881737e1ca33))

- Extract main window navigation/page registration into MainWindowNavMixin
  ([`0f7c575`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0f7c5754cd0811bc2659ac7f3003e4503e65894a))

- Extract main window price workers to ui_pyside6/workers/main_window_workers.py
  ([`8409324`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/840932473a8bc1871283a764e6344336421b6178))

- Extract procurement calculation to services/procurement_service.py
  ([`5f5f26c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5f5f26c25e792e87c19c8d733accaba1bbada936))

- Fix data integrity, concurrency, layering and tech debt from audit
  ([`812fade`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/812fade2cbd5085bd65c3109554a8dd5a2d7a48b))

- Further audit fixes for caches, packaging, hot reload, research cost, icons
  ([`2823b7e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2823b7ed312023b2c9727f446f6435b97ef5edf3))

- Improve QThread parent/strong references and use requestInterruption instead of quit
  ([`36ef5fb`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/36ef5fb0dc7cd71dd9252784766c93feb1b1b96b))

- Make core.container services imports lazy to reduce import-time coupling
  ([`ea0f5b5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ea0f5b5fe1962f3261c98312fc7856c687bc02b6))

- Migrate contract fetcher to shared APIClient with global rate limiting
  ([`b81626c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b81626ca6d6935770e57c91626bed594a355186e))

- Move DI container to bootstrap/ and keep core/container as compatibility shim
  ([`323925e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/323925ea5a4c3750839e14bebf53f332e8d8b047))

- Move industry refresh type-id collection into plan_service
  ([`9ba1ee1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9ba1ee160c3fc0abb0c86c714e1eab2f73e3bad8))

- Move plan category colors from services to UI theme layer
  ([`f5b2c8a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f5b2c8a2c95bbab382ca6cf0add2f554cdac7caa))

- Move procurement loading and price snapshot saving into plan_service
  ([`f1eb530`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f1eb530b196462201f87de593d8f1ef97e342f09))

- Move production plan loading into plan_service.load_plans
  ([`435bb7d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/435bb7d2113cf1846c96f4cf96653aaaf28c07e7))

- Move refinable filtering into RefiningService
  ([`c8d1499`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c8d1499ef4cf7ec3de6072224d6dc3e587420d95))

- Move scoring facade to services and eliminate services->application dependency
  ([`afd7a9b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/afd7a9b94cb72cfd368fa1c46d42baef852252a2))

- Move system name lookup to name_resolver service for hangar settings
  ([`34a7247`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/34a7247f2e910493af885aa552a1b8c959b7fc00))

- Move targeted price refresh cache/save into services/price_refresh_service.py
  ([`6e0eca4`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6e0eca4bfc4506f1d3282b3d95763a63dbc065e3))

- Point internal imports to new UI subpackages, reducing compat shim usage
  ([`140d5db`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/140d5db94ff0471ce7ddd7cb96685fca422f648d))

- Register price_snapshots DDL in schema_migrations user v10→v11 and remove UI DDL
  ([`5f07486`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5f0748699a0d3d567804a1fb5daa8cb5546cd264))

- Remove dead application layer and align architecture docs
  ([`51618cf`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/51618cf68d825d5e1e749c6f1a310fa875895a58))

- Replace hardcoded UI colors with theme constants
  ([`56a79f7`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/56a79f7828278a9abe008af0a00bd77dbfed3c13))

- Replace industry page item search/blueprint check with repositories
  ([`0119f47`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0119f47a4c3f7fd77671233f38b5c11255f9c7ce))

- Route child parallel and parent decompose updates through PlanRepository
  ([`288967c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/288967c4723ce268b653d96b2ee213889a728e02))

- Split CharSettingsDialog pages/formulas into char_settings_common and char_settings_pages
  ([`fc8e1a3`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/fc8e1a332b1271c5318089cf26795d680c5ecd2c))

- Split PlanTable delegate and column constants into separate modules
  ([`fdb422b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/fdb422b137f898316edb92119f81a601488a8250))

- Unify remaining production plan insert paths and add ESI limiter to contract/name calls
  ([`2c041d1`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2c041d1135b1a24bab36e5dc79d547709145800e))

- Use blueprint repository in query search add-to-plan path
  ([`2e6a5e7`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2e6a5e7739a08a2e564089f486385d86be6e898f))

- Use item repository for market tree queries in blueprint tab
  ([`683f8db`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/683f8db102ae22c4cf463e24577245c2eca3fdd2))

- Use item repository for score dialog titles
  ([`ce3036e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ce3036e883accc9e9e29d4174d45b2fe7c49d703))

- Use item repository in compare chart search/name helpers
  ([`6b3ac24`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6b3ac249112a704364329f7376ec0241176b250e))

- Use item repository in inventory item search dialog
  ([`24f3592`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/24f359275e6e5ce6f417ca1485e0ae324b262911))

- Use item repository in watchlist suggestion worker
  ([`3b42486`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3b424865a8f685f100f560c9d32439898056fd2d))

- Use market repository batch price query in blueprint tab
  ([`a3198e6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a3198e6fdf5fe585d56ded9cd7cbd1c411552cbd))

- Use market repository for main window price age query
  ([`92a8d3d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/92a8d3da748a85d6fc9ea2e4f8d20fb51d2aae58))

- Use market repository in inventory review dialog price operations
  ([`560ecf2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/560ecf275b37d0d0456783f75f4027bfd9f1128b))

- Use name resolver service in inventory page system name lookup
  ([`08fe92c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/08fe92c40c5a5a8ac5230ddf6d658d52405225cd))

- Use repositories in batch price dialog queries
  ([`bf2b192`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bf2b192e51fd74f8969ce487b40d82ef35995a36))

- Use repositories in hangar paste import dialog
  ([`a2b4243`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a2b4243d681af0fbb04b32c4af87520549f4e0b1))


## v0.15.4 (2026-08-15)

### Performance Improvements

- 初始化全面提速 + 单实例锁健壮化 + dev.py 全新开箱模式
  ([`813b513`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/813b5133b351ebda80c1aaf5b8ef71f95c4a3c2e))


## v0.15.3 (2026-08-13)

### Bug Fixes

- Watchlist_manager _db 函数内 import get_container，避免 mock 污染测试
  ([`45450c5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/45450c5f13df66da92dae5c28943f68d9dbc785d))

### Documentation

- 架构重构遗留项清单（4 项高风险/纯风格工作）
  ([`1f7a763`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1f7a7638559a67ccc78ebfdace46851dc29e87f1))

### Refactoring

- 4a 拆 estimate_view + all_items_view — model/worker 抽到独立模块
  ([`9e69032`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/9e690323a6dd855aef4f3b3a6f4941396e2605f9))

- 4a 拆 hangar_tab — 4 个 dialog + 搜索 model 抽到 dialogs/hangar_dialogs
  ([`d282c4e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d282c4e746c82266a356b300ab5c0a5f125050ad))

- 4a 收尾 contract_view — workers + dialog 抽到独立模块
  ([`749cca6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/749cca6abed334ecf847e4fa618cf249ab431189))

- 4a 第一步 — contract_view 的 3 个 model 抽到 contract_models
  ([`da516dd`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/da516dd2e9bfd6dae8beb6f283bbdb2831fc1798))

- 4b 下载器统一到 services/importers
  ([`5ccfbf9`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/5ccfbf9b788f6c5d28f64be39d15b97c2a959987))

- 4c 收尾 — 删除 4 个死代码 model（Rank/Material/Procurement/Production）
  ([`14e31ec`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/14e31ec330983c61390ca82f173ba3436d19ef3e))

- BOM 展开收敛 — 删死代码 + 抽 domain/bom.py walk_bom
  ([`a108851`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a108851891a022764d0a25c83b172b16e2caffe3))

- Bom_expander/logistics DI 收敛到容器，修复 TransportWorker 坏调用
  ([`8b6b1ca`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8b6b1ca15a05c8704b125086c5366fbb97cb3c77))

- 初始化提速与图标修复 + 文档站更新
  ([`fe0c2d6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/fe0c2d66c815d7f02d74e7d0adc173cf6b5c9826))

- 架构审计修复与分层收敛
  ([`fc1eaa5`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/fc1eaa5bb2a36c3df59ac8236858ed2ddab74d3b))

- 模型/delegate 分层 — PlanTableModel 展示职责抽到 PlanTableDelegate（4c 第一步）
  ([`0ef9e4e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0ef9e4e9f0a45d06608ddc4863406d48c24467f8))

- 评分算法纯度化 — calc_manufacturing_score 抽到 domain/application 层
  ([`dc4d014`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/dc4d014a642a7a8022a9ee5402c9f766e6290b79))

- 评分算法纯度化 — 抽 calc_trade_score / calc_reaction_score 到 domain/application
  ([`1ab5f15`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1ab5f156376818a42b52e48c18d01dc2b116264f))

### Testing

- 修复 ProductionWizard 测试访问真实库（worktree/CI 无 schema）
  ([`d9d0c4e`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d9d0c4e7817a422db7f4db999b38101acb77c095))

- 精简测试 — 合并重复/删低价值构造测试 + fixture 优化省时
  ([`85e60ad`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/85e60ad8f17e2d40406974e359adb196f86b7a59))


## v0.15.2 (2026-08-06)

### Bug Fixes

- 生产计划 int 列排序崩溃（.lower() on int）
  ([`bba5ccb`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bba5ccb55c23640ad75f55efa39f7b58f21c5eac))


## v0.15.1 (2026-08-05)

### Bug Fixes

- 批量重算 worker 单条计划计算失败容错，不再崩线程
  ([`01a814f`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/01a814fe636531d0e3068a7a5577232c20fdb679))

- 生产规划设施/输出列显示机库名 + SCI 过期自动刷新
  ([`8278cc7`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/8278cc7030c4dbe70d581e54ce7f9c88df283b57))

### Testing

- 阻止 UI 测试真实价格下载 + 自动清理 MainWindow 残留
  ([`f1b2047`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/f1b2047f7e89089a0d34eef98e4c75bfe4422321))


## v0.15.0 (2026-08-05)

### Bug Fixes

- Dev.py 热重载防连环重启 + 蓝图表连接修正 + schema 检查容错
  ([`6d7b3ea`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/6d7b3ea90e9acb5f6cd905ebcce6eea56194115a))

- 图标下载 — 400/404 确定性失败写 noicon，移除限流恢复 100 并发
  ([`ba2daa3`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/ba2daa3a9de054b1b3f50750fab309f80cecd614))

- 拆解母项子项按制造价计入成本 + 市场/个人利润率口径分离
  ([`1e2a413`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/1e2a413bb118bb529d1dc7318bf52842b4214a36))

- 母项拆解重跑整体刷新 runs/parallels + 预览加需求列
  ([`b5d6f95`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b5d6f95be27d75ad96ec2da63a7feca3d245b327))

### Features

- 新增 setup_worktree.sh 快速初始化 worktree
  ([`af8c85b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/af8c85b82d993f31e35cf16e635c0d2930ad8cd0))

### Performance Improvements

- 数据初始化下载加速 — 步骤并行调度 + reference.db 并发写锁 + 下载器优化
  ([`a190c2d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a190c2dae5a5c61bd52dfd3e1ea4964648d0121b))


## v0.14.2 (2026-08-04)

### Bug Fixes

- Dev.py 热重载链路修复 + 单实例锁防多开
  ([#6](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/pull/6),
  [`430673b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/430673bb2a390890d28ef8d688d1b0011ef125e6))


## v0.14.1 (2026-08-04)

### Bug Fixes

- 修复 production_plans 缺 v2 扩展列 — 倒计时补算/建计划/完成入库 no such column
  ([`415398d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/415398d10a2eaeda6155886af7e015136e8a790c))


## v0.14.0 (2026-08-03)

### Features

- 生产规划增强 — 智能调整多行、统计行新统计、流程列改序、自动勾选备料、删除级联子项并释放蓝图、待采购排除子项自制件、母项成本按子项制造价计个人利润、子项并行流程自动生成
  ([`b72c11c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/b72c11c1d13b5422e0c2b44b89210232ab752030))


## v0.13.1 (2026-08-03)

### Bug Fixes

- 制造成本 SCI 按材料机库星系核算，修复空星系回退吉他
  ([`decba62`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/decba62c59568df3b69c86564b6722aa900992b6))


## v0.13.0 (2026-08-02)

### Features

- 蓝图批量加入制造规划 + 生产追踪增强 + 库存导入重构
  ([`3658494`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/3658494d7ea7b6a60487b109797c9f4c73682e2e))


## v0.11.0 (2026-08-01)

### Chores

- **docs**: 同步 API 文档 + README 测试数
  ([`273719c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/273719c71c580bef35f8dfc3ae067c1475ac1e52))

### Features

- 生产计划执行服务层 — schema v3→v4、材料校验/扣减/返还、蓝图占用/消耗、启动/完成/撤销
  ([`af7f607`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/af7f6078ebc3a37160310053d2aedf9cc859a94e))

- 生产追踪 UI — 材料机库设置、倒计时、蓝图绑定弹窗、完成入库收敛、撤销启动、编辑机库去重
  ([`a344bc0`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a344bc02526e9458cdd391045485984adef1dfe8))

### Testing

- 生产追踪测试 — 执行/倒计时/迁移/蓝图占用用例
  ([`d629aa6`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d629aa6465033a1ec9fb3b5ca128735e405e9892))


## v0.10.0 (2026-08-01)

### Bug Fixes

- Schema 迁移加固 — 缺失表守卫跳过 + v0 库显式落盘版本号
  ([`df8d538`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/df8d538b8b990288ad2fa31efe63719566e7969c))

- UI 稳定性 — 主题 lambda 监听器强引用、非模态对话框 GC 引用、showEvent 异常兜底、子对话框传 parent
  ([`866c122`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/866c122e6adf5419308ba7852e9054c629a23531))

- 初始化流程优化 — check_all 单次轮询、网络检查缓存、inspect 签名检测 progress_cb、结束释放 YAML 缓存、schema 检查跳过不存在库
  ([`94fac59`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/94fac59348d43939c302b25a6d7ed0aef63a2fe6))

### Chores

- **docs**: 同步 API 文档 + README 测试数（663）
  ([`2c02420`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2c02420b964478bbe34a4809f826f96ce4d86dbf))

### Features

- 下载器重构 — 植入体 dogma 改走 ESI 并发拉取、复用共享 SDE zip、ESI 名称并发补拉、进度回调上报
  ([`7cd5b17`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7cd5b1727e5330ed9debe8414aeca0aad6f67619))

### Performance Improvements

- SDE 解析并行化 + YAML 进程内缓存 — universe to_thread 多线程解析、load_yaml 二次解析缓存、clear_yaml_cache 释放大文件内存
  ([`38af496`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/38af496d1684da2d98baf3071ccc65a087358b1c))


## v0.9.0 (2026-07-31)

### Features

- 顶栏/状态栏精简重构 — 价格年龄定时刷新、更新按钮拆分+区域持久化、去重状态栏、分档测试脚本
  ([`7c24921`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/7c249214657770fe9dd1231b262dfb1e1274dcad))


## v0.8.0 (2026-07-31)

### Bug Fixes

- 审计 P0 — 精炼查错表、迁移原子性、char_config 反依赖下沉
  ([`79e9128`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/79e9128c546580351d8c4c83702c9b6b5ae16505))

- 审计 P1 — 评分缓存接线、ESI 限流、费用差额计费、busy_timeout 等 10 项
  ([`71006bf`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/71006bf6d7c9b0d2b0df4f3b4a7b41ff84fe1565))

- 审计 P1 尾 — theme 监听器弱引用、fetch_time 索引、schema 迁移收敛、删 scheduler
  ([`79b93d2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/79b93d254206dec892d7223cebc2f8220f2d8ed3))

### Chores

- Ruff 格式化存量文件（21 个历史未格式化文件清零）
  ([`2452e0a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/2452e0a98731173845f249de5b6986d5daa210f3))

- 清理过期文档与残留文件（-1022 行）+ 修正引用
  ([`bb4909d`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/bb4909d7b81f1cd035b33382acce28605eff2246))

### Documentation

- 新增 2026-07-31 审计报告 — 4 P0 + 20 P1 问题清单与修复状态
  ([`49f7a1c`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/49f7a1c92059591d3011ce04c29b677e290dc6d3))

- 澄清材料浪费公式误报 + 防错机制落地（字段契约 + 金标准测试）
  ([`d410f58`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d410f58220539d4b07c1a8f8f0b8c236965b087d))

### Features

- 文档联动机制 — 提交时自动生成 API 文档 + README/链接校验 + 变更提醒
  ([`e3015db`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/e3015dbf04e51f414a769df5fd7f99989599dd14))


## v0.7.0 (2026-07-31)

### Bug Fixes

- 补 blueprint_tab 蓝图函数 patch，修复 CI 主题监听测试
  ([`4cd4f7b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4cd4f7be9a1a2fb971140f3b3bebd3c5f527ca60))


## v0.6.0 (2026-07-31)

### Bug Fixes

- 补 hangar_tab 模块 patch，修复 CI 上 inventory 主题监听测试
  ([`452d74b`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/452d74b313a72d29b35489fddff8224b77962f1c))


## v0.5.0 (2026-07-31)

### Bug Fixes

- 修复 UI 测试依赖真实数据库目录导致 CI(Linux) 失败（patch blueprint_tab get_container）
  ([`d5e76f2`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d5e76f210e4c4280743ce61683429e57f27dac92))


## v0.4.0 (2026-07-31)

### Bug Fixes

- 修复 test_init_check 依赖真实数据库路径导致 CI(Linux) 失败
  ([`4ad8c53`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/4ad8c53cace2241303dfc55e347253898252f1f0))

### Chores

- 修复 CHANGELOG 头部被 semantic-release 拆断的结构
  ([`a375571`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/a37557106c58c43ee95c58f8ad9c5efef9a052db))

### Continuous Integration

- 添加 libEGL/libGL 系统库解决 Linux 上 PySide6 导入失败
  ([`0655c94`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/0655c946e648914bc70b4e6d25f07921a18521f5))


## v0.3.0 (2026-07-31)

### Bug Fixes

- CI mypy 平台配置 + PyInstaller 依赖（解决 Linux CI 上 windll 报错与 release 打包缺依赖）
  ([`d61349a`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/d61349aab6eb61008f0f33b9384d240ad3d57bba))

### Chores

- 触发文档站部署（GitHub Pages 已启用）
  ([`c84a9eb`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/commit/c84a9eb46727943b30eeb34d564126c09240b230))

## v0.2.0 (2026-07-31)

### Added

- 语义化版本管理：新增 `core/version.py` 单一版本源；接入 python-semantic-release，push main 自动发版（解析 Conventional Commits → bump 版本 → 更新 CHANGELOG → 打 tag → 建 GitHub Release → 打包上传安装包）
- CI 版本一致性校验（`scripts/check_version.py`）：`core/version.py` / CHANGELOG 最新版本段 / git tag 三者不一致即阻断合并
- VitePress 中文文档站（`docs/`），函数级 API 参考自动生成（`scripts/gen_api_docs.py`），GitHub Actions 自动部署到 GitHub Pages

### Changed

- 依赖管理统一迁移到 uv：`uv sync --dev` 安装依赖；移除 `requirements.txt` 与全部 pip 安装路径
- `build_release.py` 版本号改为从 `core/version.py` 读取，不再硬编码
- 历史 1.x 版本段降级为归档记录（见下文「历史遗留」）

### Removed

- 移除 `build_release.py` 中已废弃的 pyperclip hidden-import（代码已改用 Qt `QApplication.clipboard()`）

## 历史遗留（v0.2.0 之前）

> 产品现处于 0.x 开发阶段。以下 1.x 版本段仅作归档，不代表当前版本状态。

### v1.4.0 (2026-07-27)

#### 架构重构

- IOC 容器化：`AppContainer` 统一管理 15+ 服务生命周期，消除模块级全局 DB 单例
- 新增 `core/cache.py`：`TtlLRUCache` 线程安全 LRU+TTL 缓存，替代旧 `ScoringCache`
- 新增 `services/repositories/`：4 个数据仓库（Item/Market/Blueprint/PlanRepository），封装跨库查询
- 新增 `services/pricing_service.py`：`PricingService` 统一定价 + 成交量 + 系统成本指数查询
- 新增 `services/char_config_resolver.py`：角色配置四源合并解析器
- 新增 `services/refining_service.py`：精炼价值计算独立服务
- 新增 `services/bom_expander.py BomExpander` / `services/logistics.py LogisticsService` 等 6 个可注入服务类
- `services/scoring_service.py` 瘦身：972 行 → 536 行，移除 437 行死代码（ScoringCache、模块级缓存函数、resolve_char_config、get_price 等迁移到新模块）

#### 安装费修复

- 安装费改为读取 ESI **adjusted_price**（7 日均价）计算 EIV，而非市场实时卖出价
- 系统成本指数（SCI）降级：`system_id=None` 时自动从 `sell_hub` 名称（Jita/Amarr等）查找对应太阳系 ID，使用真实 SCI 值
- 安装费 breakdown 按游戏类目拆分：`system_cost` / `facility_tax` / `scc_surcharge` / `installation_fee`

#### 材料损耗公式修正

- **关键修复**：SDE `blueprint_materials.quantity` 存储的是 **ME 0 实际用量**（已含基础浪费），旧代码当作「真实基础量」又加了一层浪费
- 新公式：`actual = ceil(db_qty × (1 + wf/100/(1+ME)) / (1 + wf/100) × 结构减免)`
- ME 0 时用量与游戏完全一致，ME 上升时逐步减少

#### 消费者迁移

- 4 个 UI Worker → 通过容器注入服务，不再模块级引用
- 8 个 UI View → 改用容器 + `TtlLRUCache`
- 2 个 Service 文件 → `PricingService` 替代模块级 `get_price`
- 6 个测试文件 → 更新 mock 路径与断言

#### 测试

- 653 测试全部通过，0 失败 0 错误
- 测试基础设施改进：`conftest.py` 修复 18 个 UI 测试 RuntimeError

#### 新功能

- 生产计划管理：计划表编辑、甘特图视图、多计划切换（Phase 3）
- 精炼计算：矿物精炼产出与效率计算（Phase 3）
- 设置对话框：应用设置集中管理界面（Phase 3）
- Universe 数据缓存：SDE 星系/空间站数据缓存加速（Phase 3）
- 甘特图主题：生产进度可视化与双主题适配（Phase 3）

#### Bug 修复

- 修复工业界面 5 个问题：SpinBox 重叠、ComboBox 主题/Hub 中文名、蓝图等级参与计算、角色技能读取、制造时长未生效
- 修复待采购弹窗图标/矿物名/窄高尺寸/InputDialog 关键字
- BSD YAML 列表格式 station 数据写入
- 状态栏显示具体哪项数据未初始化便于诊断
- 移除 universe 检查避免每次提示初始化
- SDE zip 文件名映射 + universe 路径解析 + operationServices 不存在修复

#### 性能优化

- SDE zip 共享缓存加速多 Worker 并行导入
- 全量 SDE 数据集成（三人团队并行实施）

#### 代码质量

- mypy 类型警告修复、测试基础设施改进
- 过滤 Qt 字体大小警告

### v1.2.0 (2026-07-01)

#### 新功能

- 价格走势图：订单弹窗→走势图按钮，历史价格趋势可视化（Wave 2）
- 批量导出 CSV/Excel：查询页、全物品浏览页均支持导出（Wave 0-1）
- 代采购管理：IndustryPage 新增第4Tab，管理代采购订单与供应商（Wave 3-4）
- 价格变化自动检测：关注列表 60s 定时器，自动检测价格变动并通知（Wave 3-4）
- 合同视图：查看和管理游戏内合同（Wave 6-7）
- 物流距离计算：自动计算并补全物流距离数据（Wave 6）
- 系统通知：集成系统桌面通知（Wave 7）

#### Bug 修复

- 修复启动时忽略自动更新设置的 bug
- 修复主题架构 — 从 `from import VAR` 改为 `import theme as module`
- 修复多项 UI 颜色与样式问题
- 数据库初始化流程修复

#### 代码质量

- 安全修复 + 依赖注入 + 测试基础设施重构（第一阶段）
- UI 拆分 + 依赖注入消除 + DB 清理（第二、三阶段）
- 配色规范化，双主题支持全面强化
- 项目结构清理：移除废弃文档、.vscode/、.github/、缓存文件
- 引入 ruff 作为统一 lint/format 工具（pyproject.toml 配置）
- 所有视图添加 `add_theme_listener` + `_on_theme_changed` 模式
- AGENTS.md 替代废弃的 PROMPT.md
- 设计文档精简为 4 篇核心文档

#### 测试

- 测试总数从约 50 增加到 204 个
- 新增测试文件：
  - `test_contract_view.py` — 492 行，合同视图功能测试
  - `test_logistics.py` — 537 行，物流距离计算测试
  - `test_watchlist_manager.py` — 285 行，关注列表与价格变化检测测试
  - `test_procurement.py` — 182 行，代采购管理测试
  - `test_price_history.py` — 180 行，价格走势图数据测试
  - `test_export_helper.py` — 104 行，批量导出测试
  - `test_scoring_core.py` — 评分核心逻辑测试
  - `test_theme_listeners.py` — 主题监听模式测试
  - `test_database_manager.py` — 数据库连接管理器测试
  - `test_paths.py` — 路径管理测试
- 新增 `conftest.py` 共享测试 fixtures
