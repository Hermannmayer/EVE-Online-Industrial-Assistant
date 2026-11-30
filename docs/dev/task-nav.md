# 任务导航

改代码前先定位所属链路，读对应文档与入口文件，**不要通读全库**
（`flows.md` 57KB、`feature-inventory.md` 50KB，通读是纯浪费）。

## 铁律

- **配色**：所有颜色从 `ui_qml.theme.registry` 导入（QML 侧也读这一份），禁止 hex / rgb / 颜色名
- **术语**：EVE 术语通过 `services.terminology` 获取；技能 key 需在 `data/terminology.json` 注册
- **Schema**：表结构变更必须在 `services/schema_migrations.py` 注册，不得在业务代码里写 `ALTER TABLE`

## 任务 → 入口

| 任务类型 | 入口文件（改这） | 相关文档（先读这） |
|---|---|---|
| 改制造/贸易/精炼公式 | `domain/formulas.py`、`domain/scoring.py`、`core/eve_formulas.py` | [功能链路](/dev/flows)；`docs/api/` |
| 改评分编排/取价 | `services/scoring_facade.py`、`services/scoring_service.py` | [功能链路](/dev/flows)（评分节） |
| 改统一定价/市场查询 | `services/pricing_service.py`、`services/repositories/market_repository.py` | [数据格式](/dev/data)（market.db 表） |
| 改 BOM 展开 | `services/bom_expander.py`、`domain/bom.py` | [功能链路](/dev/flows)（BOM 节） |
| 改生产计划 | `services/plan_service.py` + `services/repositories/plan_repository.py` + `plan_*.py` | [功能链路](/dev/flows)（计划节） |
| 改数据库 Schema | `services/schema_migrations.py` | [迁移规范](/dev/schema-migration)；[数据格式](/dev/data) |
| 改数据导入（SDE/ESI） | `services/importers/get*.py`、`services/init_service.py` | [功能链路](/dev/flows)（初始化节） |
| 改 UI 页面/异步任务 | `ui_qml/qml/pages/`、`ui_qml/bridge/`、`ui_qml/models/`、`ui_qml/workers/` | [架构说明](/dev/architecture) |
| 改外壳（标题栏/导航/状态栏） | `ui_qml/shell_window.py` + `ui_qml/qml/shell/` | [界面结构规范图](/dev/ui-blueprint) |
| 看界面实际效果 | `scripts/shell_snapshot.py` | 见下「界面感知」 |
| 查/改 EVE 术语 | `data/terminology.json` + `services/terminology.py` | [术语表](/dev/glossary) |
| 改 UI 配色 | `ui_qml/theme/registry.py` | [架构说明](/dev/architecture)（主题） |

## 架构

`bootstrap/`（组合根）→ `core/`（工具/常量）→ `domain/`（纯函数，无 DB/Qt/缓存）→
`services/`（业务/DB/repositories）→ `ui_qml/`（QML UI，新代码写这里）。

四个库独立：`reference.db` / `market.db` / `user.db` / `blueprint.db`，
统一走 `services/database_manager.py`。详见 [架构说明](/dev/architecture)。

## 界面感知

只读代码理解不了界面。改 UI 前先跑一次快照，用截图确认现状，改完再跑一次对比：

```bash
python scripts/shell_snapshot.py                 # 离屏，验结构/配色
python scripts/shell_snapshot.py --real          # 真窗口，验字形/毛玻璃
python scripts/shell_snapshot.py --page industry # 切到某页再拍
```

离屏下 `QFontDatabase` 是 0 个字体（文字全成方框），**字形必须用 `--real` 看**。
脚本默认把 `database/` + `data/` 复制到 `%TEMP%` 隔离根，退出即删，不碰真实用户库。
区域命名以 [界面结构规范图](/dev/ui-blueprint) 为准。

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

## 常用命令

见 [开发环境](/dev/setup)。**别用裸 `python`** —— 本机 PATH 上的可能是不带依赖的系统解释器。

## EVE 术语来源

优先级：SDE（`database/reference.db` → `item` 表，CCP 官方翻译）→ `data/terminology.json`
→ 技能 key 需先注册。详见 [术语表](/dev/glossary)。
