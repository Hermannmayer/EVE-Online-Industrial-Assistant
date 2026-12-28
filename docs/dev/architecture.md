# 架构说明

## 总览

项目是本地优先的桌面工作台，桌面壳与业务后端解耦：

```mermaid
graph TB
    subgraph SHELL["桌面壳 — desktop-electron/src"]
        MAIN[main.ts — 单实例/Tray/生命周期]
        PRELOAD[preload.ts — contextBridge]
        WM[window-manager.ts — 主窗/工具窗/状态]
        IPC[ipc-handlers.ts — 本地原生能力]
        SIDE[sidecar.ts — 拉起/就绪/重启/关闭]
    end
    subgraph WEB["前端 — web/src"]
        REACT[React 19 + TypeScript]
        BRIDGE[lib/desktop.ts + lib/api.ts]
    end
    subgraph API["接口层 — api/"]
        FASTAPI[FastAPI + SSE]
        ROUTES[按域分包路由：ai/query/pulse/inventory/industry/market/commerce/system]
    end
    subgraph SVC["业务服务 — services/"]
        AI[ai]
        IND[industry]
        MKT[market]
        STO[storage]
        ESI[esi]
        INF[infra]
        REP[repositories]
        IMP[importers]
    end
    DOM[领域纯公式 — domain/]
    DATA[(SQLite: ref/bp/mkt/user + DuckDB/Parquet)]

    PRELOAD --> BRIDGE
    REACT --> BRIDGE
    BRIDGE --> MAIN
    MAIN --> WM
    MAIN --> SIDE
    SIDE --> FASTAPI
    REACT -->|HTTP/SSE + X-App-Token| FASTAPI
    FASTAPI --> ROUTES
    ROUTES --> SVC
    SVC --> DOM
    SVC --> DATA
    INF --> DATA
    REP --> DATA
```

## 分层与职责

### Electron 桌面壳

- `main.ts`：单实例锁、Tray、Sidecar 编排、重启后重建窗口、退出清理。
- `sidecar.ts`：开发态使用仓库 `.venv`，打包态使用 `resources/backend/python`；解析 stdout 单行就绪 JSON，失败弹窗/重启，`stop()` 结束子进程。
- `window-manager.ts`：主窗与独立置顶工具窗（Map 管理），`window-state.json` 持久化；工具窗关闭必须 `destroy()` 并从 Map 移除。
- `ipc-handlers.ts` / `preload.ts`：`contextIsolation: true`、`nodeIntegration: false`；暴露桌面能力，不包含业务计算或数据库访问。
- （已移除 `updater.ts` / `electron-updater`，应用更新统一收口至带国内镜像回退的 `UpdateBanner` + `services/infra/update_service.py`。）

桌面壳源码总行数必须保持 ≤1,000 行。任何 EVE 计算、市场规则或 SQL 都应放在 Python 服务中。

### 前端

- `web/src/pages/<domain>/`：页面入口 + `components/` + `hooks/` + `types`；大页面已拆分为纯展示组件与自定义 Hook。
- `web/src/lib/desktop.ts`：`DesktopBridgeApi` 兼容 Electron（优先）与旧壳；`getApiBaseUrl()` / `getApiToken()` 读取 preload 注入值。
- `web/src/lib/api.ts`：`apiFetch` 统一构造动态基址与 `X-App-Token`；`apiEventSourceUrl` 为 EventSource 追加本地 token 查询参数。
- 浏览器开发态返回相对 URL 且不附带 token；不得绕过统一请求封装。

### API 层

- `api/app.py`：应用工厂、token 中间件、静态前端与 SPA fallback；健康检查、图标与静态资源免鉴权。
- `api/server.py`：纯 Sidecar 入口，负责动态端口握手、数据库迁移、看门狗与清理。
- `api/routes/<domain>/`：同名包聚合 `router`，保持原有 URL/operationId；大型路由按域拆为子模块。
- API 不包含业务公式，只做请求校验、服务编排与响应转换。

### 服务层

`services/` 顶层只保留 `__init__.py`，业务按域分包：

| 子包 | 职责 |
| --- | --- |
| `ai/` | 多协议客户端、会话、工具注册、研判、提案、MCP |
| `industry/` | BOM、计划、排产、执行、采购、精炼、科研 |
| `market/` | 行情、指数、脉搏、定价、合同、贸易购物车、关注列表 |
| `storage/` | 资产快照、库存、机库、蓝图、钱包导入、Parquet 存储 |
| `esi/` | ESI 客户端、OAuth、角色配置与同步 |
| `infra/` | 数据库、迁移、事件总线、设置、命名、诊断 |
| `repositories/` | 参数化 SQL 数据访问 |
| `importers/` | SDE/市场/合同等数据导入 |

服务包可在入口保留对原内部符号的重导出与动态转发，以确保测试 monkeypatch 语义；新代码应直接依赖具体子模块，不新增兼容壳文件。

### 领域层与数据

- `domain/` 只包含纯函数/常量，不访问数据库、网络或 UI。
- SQLite：`reference.db`（公共 SDE 派生）、`blueprint.db`（蓝图缓存）、`market.db`（行情缓存）、`user.db`（用户数据/版本化迁移）。
- DuckDB + Parquet：历史行情冷热分离分析；共享连接限制线程数与内存并支持空闲释放。
- 用户数据库与 token 不入版本控制；打包过滤用户运行数据。

## 并发与退出

- FastAPI 应用托管调度器、全局事件广播与 SSE；Sidecar 退出时关闭调度器、释放 SQLite 连接与 DuckDB 只读连接。
- 父进程看门狗默认每 3 秒检测一次 PID；Electron 退出时调用 `Sidecar.stop()`，Python 端也会在父进程消失后优雅退出。
- 前端所有异步请求经统一封装，页面拆分后的 Hook 保持原 effect 顺序与取消/刷新语义。

## 架构守卫

- `tests/test_layer_boundary.py`：domain/core/services/api routes/web 源码边界，以及 services 顶层禁止新增 `.py`。
- `tests/test_architecture_gates.py`：禁止核心流水线静默吞 `Exception`，services 顶层只允许 `__init__.py`。
- `desktop-electron/src/` 总行数 ≤1,000 由 T19 验收约束；继续开发时不得突破。

历史决策与缺陷背景见 [decisions.md](decisions.md)、[backlog.md](backlog.md)。开发环境与命令见 [setup.md](setup.md)。
