# EVE Online 工业助手

> 面向 EVE Online 工业玩家与贸易商的本地桌面工作台：制造规划、BOM 决策、市场价格、库存成本、合同筛选、跨区贸易与可选 AI 助手，全部在一个本地应用里完成。

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

## English Summary

EVE Online Industrial Assistant is a local-first desktop workbench for industrial planning, BOM analysis, market pricing, inventory valuation, contracts, trade arbitrage and optional AI assistance. The current architecture is **Electron + React 19 + TypeScript + FastAPI + embedded Python Sidecar + DuckDB/SQLite**. The desktop shell contains no EVE business logic or direct database access; all calculations live in the Python backend. Browser-only development is supported through Vite and the FastAPI HTTP API. The project is free to try without login, is not affiliated with CCP Games, and never requires a project-operated cloud account.

## Security & EULA Notes

- **Local-first**：业务数据保存在本机 SQLite/DuckDB。项目不提供自营云端后端，也不收集用户的市场、库存、角色或聊天数据。
- **ESI / SSO**：仅使用 EVE Online 官方 OAuth 与公开 ESI 接口；access/refresh token 保存在本地用户数据库。请只授予实际需要的 scope，并妥善保护本机账户与 `database/` 目录。
- **可选 AI**：未配置模型服务时，所有制造与市场计算均可离线使用。配置 AI 后，提示词与所选业务上下文会发送到用户自行选择的模型供应商，适用该供应商的隐私与计费条款。
- **EVE Online 资产**：EVE Online、CCP、ESI 及相关名称与素材归其权利人所有；本项目为社区开源工具，与 CCP Games 无隶属、赞助或背书关系。使用本项目不替代或豁免用户应遵守的 EVE Online EULA、开发者许可条款及所在地法律。
- **数据与投资风险**：价格、评分、利润与采购建议仅供参考，不构成任何收益保证。游戏更新、市场波动、ESI 限流或本地数据陈旧都可能导致结果偏差；执行大额交易前请自行复核。
- **透明构建**：前端、桌面壳与 Python 后端均可从源码构建；发布工作流定义在 `.github/workflows/release.yml`。开放源码不等于自动获得官方代码签名，签名与证书状态见 [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md)。

## 下载与安装（普通玩家）

1. 前往 [GitHub Releases 最新版本](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest) 下载 `EVE-Industrial-Assistant-*-x64.exe`（Inno Setup 安装器，支持自定义安装目录，原位覆盖升级，卸载默认保留用户数据）；也可下载免安装便携版 `EVE-Industrial-Assistant-*-x64-portable.zip`。
2. 双击安装运行；软件内置官方 SDE 种子库与国内镜像加速，首次启动按引导完成数据同步即可使用，无需登录也能离线计算制造与市场数据。
3. **关于 Windows SmartScreen 提示**：本项目完全开源且由 GitHub Actions 自动构建（可在 Release 页核对 `SHA256SUMS.txt`），目前未购买商业 EV 代码签名证书，首次运行若弹出“Windows 已保护你的电脑”，点击 **「更多信息」→「仍要运行」** 即可。

## 界面预览

![工业制造规划](docs/public/screenshots/industry.png)
*工业生产规划：计划表、BOM 成本、利润率与排产工具。*

![物品查询](docs/public/screenshots/query.png)
*物品查询：多贸易中心报价、市场深度、精炼与制造材料。*

![仓库管理](docs/public/screenshots/storage.png)
*仓库管理：机库、库存估值、成本与蓝图。*

![合同市场](docs/public/screenshots/contract.png)
*合同市场：合同筛选、估值、物品明细与关注。*

![主界面框架](docs/public/screenshots/shell.png)
*主壳层：导航、价格同步、任务状态与可停靠 AI 助手。*

## 核心能力

| 业务域 | 能力 |
| --- | --- |
| 物品查询 | 中英文/Type ID 搜索、五贸易中心报价、K 线与订单簿、精炼、制造材料与采购建议 |
| 库存与资产 | 多机库库存、加权成本、钱包/订单导入、蓝图库存与绑定占用、资产快照 |
| 工业规划 | 多活动生产计划、20 列计划表、BOM 展开与自制/外购决策、ME/TE 与结构减免、利润/个人利润率、产线容量与甘特图 |
| 执行与采购 | 开工门禁、部分开工、子项与大规模并行、拆解、完工入库、采购聚合、钱包导入与缺口覆盖 |
| 市场与贸易 | 市场指数、监测与异动、跨区价差、套利排行、购物车、价格源设置与可信度护栏 |
| 合同 | 合同拉取/补齐、多星域估值、细分物品、关注批量操作 |
| AI（可选） | 多协议模型客户端、会话存储、只读工具调用、结构化研判、提案与撤销栈、MCP 配置 |
| 科研 | 拷贝/发明/ME/TE 成本与收益预览、科研计划调度 |

## 架构

```text
Electron 主进程 / preload / 10+ 独立工具窗口
          │ IPC：桌面能力、剪贴板、窗口、外部链接
          ▼
React 19 + TypeScript（web/，Vite 构建）
          │ HTTP / SSE：动态本地端口 + X-App-Token
          ▼
FastAPI（api/）— 路由按业务域分包，无业务公式
          │
          ▼
Domain 纯公式（domain/） + 业务服务（services/）
  services/ai · industry · market · storage · esi · infra · repositories · importers
          │
          ├─ SQLite：reference / blueprint / market / user
          └─ DuckDB + Parquet：历史行情分析

desktop-electron/ ── 拉起 ──► 嵌入式 Python Sidecar（python-build-standalone）
```

分层规则：

- `domain/` 为纯业务计算，不依赖数据访问、接口层或 UI 框架。
- `services/` 顶层只保留 `__init__.py`，业务代码必须归入域子包；`repositories/` 与 `importers/` 保持数据访问/导入职责。
- `api/` 只做协议转换与编排；`web/` 不直接导入 Python 后端模块；`desktop-electron/src/` **不得超过 1,000 行**且禁止 EVE 业务计算或数据库直连。
- 组件与路由文件遵循单文件 ≤800 行硬上限。

## 快速开始

### 环境要求

- Python **3.12+**
- [uv](https://docs.astral.sh/uv/)
- Node.js **22+** 与 npm（前端/桌面壳/文档站）
- Windows 10/11（桌面发行目标；Python 后端与前端开发可在 Linux/macOS 进行）

### 开发环境

```bash
git clone https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant.git
cd EVE-Online-Industrial-Assistant

# Python 依赖
uv sync --dev

# Web 前端
cd web && npm ci && npm run build && cd ..

# Electron 壳
cd desktop-electron && npm ci && npm run build && cd ..
```

启动联调（Vite Dev Server + Electron + 本地 FastAPI Sidecar）：

```bash
cd desktop-electron
npm run dev
```

仅调试后端：

```bash
# 动态端口，就绪后 stdout 输出 {"ready": true, "port": N}
uv run python api/server.py --token dev-token

# 指定端口便于浏览器调试
uv run python api/server.py --port 8765
```

首次启动会初始化/迁移数据库。公共 SDE、市场行情与可选 AI 均需用户主动触发更新或配置；未登录也可使用公共数据与本地计算。

### 常用检查

```bash
uv run ruff check .
uv run mypy . --ignore-missing-imports
uv run pytest tests/ -q -n auto --maxfail=5

cd web && npx tsc --noEmit && npm run build
cd desktop-electron && npx tsc --noEmit && npm run build
uv run python scripts/check_docs_links.py
```

Python 兼容基线为 3.12，CI matrix 覆盖 3.12 / 3.13 / 3.14。

### 打包

```bash
# 1. 构建前端
cd web && npm ci && npm run build && cd ..

# 2. 准备嵌入式 Python + 生产依赖 + 后端源码 + web/dist
uv run python scripts/bundle_python_sidecar.py

# 3. 解包 Electron 应用并编译 Inno Setup 安装包与便携免安装版 .zip
cd desktop-electron
npm run dist:win
```

真正发布前还需在干净 Windows 环境验证安装、冷启动、父进程强杀无残留、升级与卸载。不要在未获得当次明确授权时推送 tag、触发 Release 或发布商店。

## 仓库结构

```text
api/                     FastAPI 入口与按域拆分的路由包
bootstrap/ core/         IoC 组合根、路径/日志/常量等基础层
database/                本地 SQLite 数据库（不入库用户运行数据）
domain/                  纯业务公式与领域模型
services/                业务服务（ai/industry/market/storage/esi/infra/…）
web/                     React 19 + TypeScript 前端
desktop-electron/        Electron 零业务壳：main/sidecar/window/ipc/preload/updater
scripts/                 迁移、文档校验、Sidecar 打包等工具
tests/                   Python 单元、集成与 Web API 测试
docs/                    VitePress 在线文档
```

## 参与贡献

请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [docs/dev/contribution.md](docs/dev/contribution.md)。提交 PR 时请说明行为变化、验证命令与结果；不得通过删除/跳过/放宽测试断言让失败变绿。架构与历史决策见 [docs/dev/architecture.md](docs/dev/architecture.md)、[docs/dev/decisions.md](docs/dev/decisions.md)。

## 许可证

[Apache License 2.0](LICENSE)。使用本项目即表示你理解并自行承担游戏条款合规、数据安全与交易决策风险。
