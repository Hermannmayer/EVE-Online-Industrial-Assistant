# 任务导航

改代码前先定位所属链路，读对应文档与入口文件，**不要通读全库**
（`flows.md` 57KB、`feature-inventory.md` 50KB，通读是纯浪费）。

## 铁律

- **配色**：前端颜色走 `web/src/theme/tokens.ts` 与 CSS 变量，禁止随意硬编码色值
- **术语**：EVE 术语通过 `services.infra.terminology` 获取；技能 key 需在 `data/terminology.json` 注册
- **Schema**：`user.db` 表结构变更必须在 `services/infra/schema_migrations.py` 注册，不得在业务代码里写 `ALTER TABLE`

## 任务 → 入口

| 任务类型 | 入口文件（改这） | 相关文档（先读这） |
|---|---|---|
| 改制造/贸易/精炼公式 | `domain/formulas.py`、`domain/scoring.py`、`core/eve_formulas.py` | [功能链路](/dev/flows)；`docs/api/` |
| 改评分编排/取价 | `services/market/scoring_facade.py`、`services/market/scoring_service.py` | [功能链路](/dev/flows)（评分节） |
| 改统一定价/市场查询 | `services/market/pricing_service.py`、`services/repositories/market_repository.py` | [数据格式](/dev/data)（market.db 表） |
| 改 BOM 展开 | `services/industry/bom_expander.py`、`domain/bom.py` | [功能链路](/dev/flows)（BOM 节） |
| 改生产计划 | `services/industry/plan_service.py` + `services/repositories/plan_repository.py` + `api/routes/industry/plans.py` | [功能链路](/dev/flows)（计划节） |
| 改数据库 Schema | `services/infra/schema_migrations.py` | [迁移规范](/dev/schema-migration)；[数据格式](/dev/data) |
| 改数据导入（SDE/ESI） | `services/importers/get*.py`、`services/infra/init_service.py` | [功能链路](/dev/flows)（初始化节） |
| 改 FastAPI 路由 | `api/routes/`（`query/`、`industry/`、`contract_trade/`、`system/`、`ai/`、`estimate.py`） | [架构说明](/dev/architecture) |
| 改 React 前端页面/组件 | `web/src/pages/`、`web/src/components/`、`web/src/stores/`、`web/src/i18n/` | [架构说明](/dev/architecture) |
| 改 Electron 极薄桌面壳 | `desktop-electron/src/`（总行数 ≤ 1,000，零业务逻辑） | [架构说明](/dev/architecture) |
| 查/改 EVE 术语 | `data/terminology.json` + `services/infra/terminology.py` | [术语表](/dev/glossary) |

## 架构

`bootstrap/`（组合根）→ `core/`（工具/常量/缓存）→ `domain/`（纯函数，无 DB/缓存）→
`services/`（业务/DB/repositories）→ `api/`（FastAPI 路由层）→ `web/`（React 19 + TS 前端）→ `desktop-electron/`（极薄 Electron 壳）。

四个库独立：`reference.db` / `market.db` / `user.db` / `blueprint.db`，
统一走 `services/infra/database_manager.py`。详见 [架构说明](/dev/architecture)。

## 常用命令

```bash
# 后端质量门禁与测试
uv run ruff check .
uv run mypy . --ignore-missing-imports
uv run python scripts/check_version.py
uv run python scripts/check_docs_links.py
uv run python scripts/check_i18n_keys.py
EVE_TEST_LEDGER=0 uv run pytest tests/ -q -n auto

# 前端契约生成、类型检查、单测与构建
cd web && npm run gen:api-types
cd web && npm run typecheck && npm run test && npm run build

# Electron 桌面壳类型检查与单测
cd desktop-electron && npm run typecheck && npm run test
```

详见 [开发环境](/dev/setup)。**别用裸 `python`** —— 本机 PATH 上的可能是不带依赖的系统解释器。

## 文档索引（什么时候读哪页）

按需读，**不要通读全库**。侧边栏能看到全部页面，这里只说「什么时候该翻哪一本」。

| 页面 | 什么时候读 |
|---|---|
| [开发环境](/dev/setup) | 依赖或环境变更、首次跑起来 |
| [架构说明](/dev/architecture) | 改分层、主题、异步机制 |
| [界面结构规范图](/dev/ui-blueprint) | 任何 UI 改动前（区域命名以它为准） |
| [功能链路速查](/dev/flows) | 不清楚某功能从 UI 到 DB 怎么走 |
| [数据格式](/dev/data) | 改 `market.db` / 导入器 / 字段 |
| [数据库 ER 图](/dev/database-er) | 跨表查询、加列 |
| [迁移规范](/dev/schema-migration) | 改 schema 前 |
| [测试与规范](/dev/testing) | 改动要不要写测试、跑哪一档 |
| [决策记录](/dev/decisions) | **想改现行条款前**，查它当初的因果链；说不清为什么就别改 |
| [缺陷台账](/dev/backlog) | 发现缺陷先登记，再决定怎么修；**不要先就地 hotfix** |
| [功能清单](/dev/feature-inventory) | 确认某功能是否已经存在（防重复实现） |
| [术语表](/dev/glossary) | EVE 术语对不上时 |
| [演示数据集](/dev/demo-data) | 改 README 配图、造演示库 |
| [版本管理](/dev/versioning) | 发版、CHANGELOG、semantic-release |
| [审计报告](/dev/audit-report) | **历史快照**（2026-07-31），只作溯源，不代表现状 |

## EVE 术语来源

优先级：SDE（`database/reference.db` → `item` 表，CCP 官方翻译）→ `data/terminology.json`
→ 技能 key 需先注册。详见 [术语表](/dev/glossary)。
