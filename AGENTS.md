# 项目约定（AI 与人类共用）

**只约束新增和本次改动的代码，不追溯历史。**
技术栈：Python FastAPI + SQLite/DuckDB + React 19 (TypeScript) + 极薄 Electron 壳（`desktop-electron/src/` 单文件 ≤ 350 行、总行数 ≤ 1,500 行）。
项目结构、任务入口、常用命令见 `docs/dev/task-nav.md`；架构决策「为什么」记在 `docs/dev/decisions.md`。

## 1. 先复用，再实现

仓库内 → 已依赖库 → 标准库 → 成熟开源 → 改造组合。都不满足才从零写，且需明确批准。

下列都算「实现」，动手前必须在回复里给出三行证据（查了什么 / 找到什么 / 为什么选它）：

- 新增功能、模块、接口、页面、算法、集成
- 新增超过 30 行的逻辑
- 小修但引入新算法、新协议、新依赖、新概念

新增依赖同样需要审批。

## 2. 注释与证据

**允许的注释**：
- 文件头：一句话说明本文件负责什么（新建代码文件必须写）
- 函数 / 方法头：功能、参数、返回值与副作用（含三态含义、折算口径、单位约定）

**禁止的注释**：解释代码「在做什么」、踩坑日记、`TODO` / `FIXME`、注释掉的代码。

**注释不是证据**：任何结论必须由代码位置或运行证据支撑；注释与代码冲突时，以代码为准。

## 3. 测试纪律与质量铁律（前后端 + Electron 全端）

- **反水测试 5 条铁律**：
  1. **禁止“镜像 Mock”测试**：只断言 `expect(mockFetch).toHaveBeenCalled()` 而不验证真实状态变化、请求载荷契约、竞态丢弃或错误恢复的测试一律禁止。
  2. **禁止测样式与易碎实现细节**：不测 Tailwind class 名、不测静态 ECharts 线宽/颜色字面量、不写“仅渲染 `<Component />` 不报错”的空壳烟雾测试。
  3. **测试分层优先**：纯算法/格式/缓存/状态机单测 > Hook 竞态/SSE/错误恢复测试 > 关键业务流与安全边界测试。
  4. **强制补测试的四类场景**：① 修 bug 必补至少 1 条最小复现回归用例；② 新增/修改核心计算、缓存、Store、Hook 必补 Vitest；③ 改 API 路由必跑 `gen:api-types` + 前后端测试；④ 改 Electron 安全/IPC/Sidecar 必补 Node Vitest。
  5. **铁律**：现有测试失败先报告根因，**严禁为了变绿而削弱断言或删除旧测试**。

## 4. 前后端契约、React、性能与门禁硬红线（机械校验）

1. **契约先行，禁止凭记忆手写后端返回结构**：
   - 修改 FastAPI 路由响应或请求体后，必须执行 `cd web && npm run gen:api-types`（或 `uv run python scripts/export_openapi.py --sync-web`）更新 `web/src/lib/api-types.generated.ts`。
   - 前端新增调用必须引用生成的 schema 类型，禁止凭记忆手写 `interface` 猜测后端字段名。
2. **单文件行数硬上限（800 行）**：
   - `api/`、`core/`、`domain/`、`services/` 下的 `.py` 与 `web/src/` 下的 `.ts`/`.tsx`（不含 `*.generated.ts`、`__tests__/`、`*.test.*`、`*.spec.*`、`i18n/`）新文件一律 ≤ 800 行。
   - 存量超标文件登记在 `tests/test_architecture_gates.py` 的只减不增白名单中，禁止继续膨胀；拆分子模块须保持原文件 Facade 兼容与 monkeypatch 延迟读取安全。
3. **前端双语硬红线**：
   - `web/src/**/*.tsx` 新增文件 **0 容忍**硬编码中文，用户可见文案必须走 `t(...)` 并同步补齐 `zh-CN` / `en-US` 两套 locale JSON。
   - 存量硬编码中文受 `scripts/check_i18n_keys.py` + `scripts/i18n_zh_baseline.json` 基线约束，只减不增。
4. **React 状态、Hook、性能与安全红线**：
   - 严禁在条件分支或早退 `return` 之后调用任何 React Hook（Rules of Hooks）。
   - 所有列表/扫描/详情异步请求必须接入 `AbortSignal` 或 `reqId` 竞态守卫，并在组件卸载时清理。
   - 严禁在 `setState((prev) => ...)` updater 内部发起异步请求或嵌套调用其他 `setState` / DOM 副作用。
   - 所有前端轮询/计时器必须检查 `if (document.hidden) return;`，倒计时必须基于时间戳差值而非每 tick 递减；超百行表格必须使用 `@tanstack/react-virtual` 虚拟化。
   - 所有写操作（`POST`/`PUT`/`PATCH`/`DELETE`）必须有 `try/catch` 与用户可见错误提示。
   - 严禁使用 `dangerouslySetInnerHTML`；外部链接跳转必须校验 `/^https?:\/\//i`（更新页链接限 `https://`）并附带 `noopener,noreferrer`。
5. **后端、缓存、数据库与桌面壳防回归红线**：
   - 禁止在 `services/infra/schema_migrations.py` 为 `market_volume_snapshots(region_id, date)` 建索引（P15 性能防回归）。
   - 任何 `async def` 路由中涉及同步 SQLite 重查询、星图寻路或大循环评分的逻辑，必须用 `await asyncio.to_thread(...)` 卸载出事件循环；禁止在循环内写 N+1 DB/定价调用。
   - 所有后端进程内缓存（如 `TtlLRUCache`）必须有明确的失效函数并接入对应写路径/事件总线，严禁“只建不失效”。
   - 禁止在 `core/` 与 `services/` 写单行静默 `except Exception: pass/return/continue`。
   - **防御上限**：不为同仓库内部模块写 `try: import ... except ImportError` 兜底，不在热路径重复校验启动时已确定的配置。
   - 只有 `user.db` 走版本化迁移（只改 `DB_SCHEMA_VERSIONS` + `_MIGRATIONS` 并优先复用 `_add_columns`）；`reference/market/blueprint` 为可重建缓存。
   - `desktop-electron/src/` 保持零业务逻辑薄壳（单文件 ≤ 350 行、总行数 ≤ 1,500，`sandbox: true`、`contextIsolation: true`、`nodeIntegration: false`、`open_external_url` 仅放行 `http:`/`https:`）。

## 5. 动手前自检

四问：① 是否符合分层与红线 ② 是否已搜过 `core/ domain/ services/ api/ web/src/` 确认无现成实现 ③ 有什么隐患 ④ 有没有更简替代（小改动 ≤ 2 文件一句话带过）。

## 6. 迁移或重构前先读原文（强制）

改动任何已有业务前，必须先读原文件确认四类信息，禁止凭函数名或直觉重写：
- **并发模型**（串行 vs `Semaphore` 并发与限流）
- **失败策略**（部分失败是否保留旧数据，如 `complete` 标志防止误删全表）
- **口径与单位**（单件 vs 整批、分母是窗口天数 7/30 还是有成交天数、EVE 4 位有效数字、高安 `0.45` 阈值、Hek 区域 `10000042`（Metropolis）、物流用跳数与 `ISK/跳`、`ready` 计划在 `inventory_manager.py` 的占位扣减）
- **数据来源**（真实表/列名、星门自连接关系）
- **性能优化输出契约**：改解析器、缓存或启动并发前，必须先锁死「输入→输出等价契约」（必有表、最小行数、双向时序），严禁在提速提交中顺手删减下游依赖字段或表。
- **UI / 壳层替换功能对等清单**：替换整页视图或桌面壳前，必须先盘点旧视图交互入口（下拉切换、右键菜单、弹窗、快捷键），逐项勾选等价实现或经确认放弃后，才允许删旧代码。

## 7. 验收与提交

- **禁止口头宣称“已通过”**：每次交付必须实跑并贴出以下门禁的真实退出码与摘要：
  - `uv run ruff check .`
  - `uv run mypy . --ignore-missing-imports`
  - `uv run python scripts/check_version.py`
  - `uv run python scripts/check_docs_links.py`
  - `uv run python scripts/check_i18n_keys.py`
  - `EVE_TEST_LEDGER=0 uv run pytest tests/ -q -n 6`（本地推荐限核 `-n 6` 或运行 `scripts/check_all.py` 自动限核+低优先级，避免拉满 CPU 卡死；CI 仍使用 `-n auto`）
  - `cd web && npm run typecheck && npm run test && npm run build`
  - `cd desktop-electron && npm run typecheck && npm run test`
- 提交信息用中文，Conventional Commits 格式；**只允许本地提交**，推送 GitHub 必须当次明确指令。
- **改动与发版解耦**：单笔提交只做一类事（重构 / 功能 / 修 Bug / 发版互不混杂）；修补版与正式 `v*.*.*` 发版提交只改版本号、`CHANGELOG.md` 及必要打包配置，严禁夹带 UI 改版或架构重构。

## 8. 并行协作纪律

当存在 2 个以上互不依赖且单块预计 > 10 分钟的工作单元时，默认并行拆分；派活必须写清「写作用域 / 禁区 / 验证标准 / 先写文件后验证」四要素。注意 WSL 与 Windows `C:/...` 路径差异，脚本中一律使用仓库相对路径。主代理独占 `tests/test_architecture_gates.py`、路由注册、公共测试 setup 与最终集成复核，严禁直接采信子代理自报结果。

## 9. 打包、运行态与发版防呆硬红线（强制）

源码级单测与 Ubuntu CI 无法覆盖 Windows 打包态、权限、覆盖升级与国内无代理网络。涉及打包、更新、初始化或发版前审计时，**禁止仅凭单元测试通过即宣称“没有问题”**，必须执行以下三道防线：

1. **机械不变量（由 `tests/test_architecture_gates.py::test_release_and_packaged_runtime_invariants` 强制校验）**：
   - `desktop-electron/src/sidecar.ts` 打包态必须将 `EVE_ASSISTANT_APP_ROOT` 指向 `app.getPath("userData")` 并保留老安装目录数据自动迁移，绝不将 `user.db` / `downloads/` 写入安装目录。
   - `desktop-electron/src/main.ts` 禁止同时启用 `electron-updater`，更新统一收口到带国内镜像的 `UpdateBanner` + `update_service`。
   - `.github/workflows/release.yml` 仅允许 `tags: ["v*.*.*"]` 与 `workflow_dispatch` 触发；`pyproject.toml` 必须保持 `upload_to_vcs_release = false`，禁止普通 `push main` 自动建空 Release。
2. **三层审计清单（对外发版前必须逐层核查）**：
   - **源码与测试层**：业务公式、缓存失效、竞态守卫、无空壳/纯正则假测试。
   - **打包与运行态层**：安装目录只读权限（`Program Files`）、`userData` 持久化、Inno Setup 6 覆盖升级不丢数据、无残留 `python.exe`、冷启动 Splash 反馈、纯国内无代理网络的更新检测/种子库/图标包镜像回退。
   - **分发与首屏层**：`release.yml` 产物与 `SHA256SUMS.txt`、`README.md` 普通玩家一键下载入口与 SmartScreen 说明。
3. **发版前 5 分钟 `dry_run` + Windows Sandbox 实机闭环**：
   - 推送正式 `v*.*.*` tag 前，先手动触发一次 `Release (dry_run=true)` 下载试打安装包；
   - 在 Win10/11 自带 **Windows Sandbox** 中完成 5 步验收：① 干净安装并记录耗时 → ② 断代理冷启动完成 SDE 与去重图标包初始化 → ③ 新建 1 条制造计划后退出 → ④ 覆盖安装并确认数据完好无损、无残留进程 → ⑤ 断代理点击「检查更新」确认走镜像成功。
