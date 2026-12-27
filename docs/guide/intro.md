# 项目简介

## EVE 工业助手是什么

EVE Online 工业助手是一个本地优先的开源桌面工作台，面向 [EVE Online](https://www.eveonline.com/) 的工业、市场与贸易玩家。桌面壳使用 **Electron + React 19 + TypeScript**，本地 API 与计算使用 **FastAPI + Python Sidecar**，所有业务公式与数据访问都留在 Python 后端。

- 🔍 **物品查询** — 多贸易中心价格、订单簿、价格走势、精炼与制造材料
- ⭐ **工业制造** — 生产计划、BOM 展开、成本核算、科研与甘特图
- 🚚 **物流与贸易** — 跨区价差、贸易评分、采购与库存成本
- 📊 **市场监控** — 市场指数、异动、关注列表与合同筛选
- 🗄️ **库存管理** — 机库、蓝图、加权平均成本与资产快照
- 🤖 **可选 AI 助手** — 只读工具调用、会话存储与提案确认；未配置时可完全离线使用

## 技术栈

| 组件 | 技术 |
|------|------|
| 桌面壳 | Electron + TypeScript |
| 界面 | React 19 + TypeScript + Vite |
| 本地 API | FastAPI + Uvicorn |
| 异步 HTTP | aiohttp |
| 数据库 | SQLite（aiosqlite）+ DuckDB/Parquet |
| 请求重试 | tenacity |
| 打包 | python-build-standalone Sidecar + electron-builder |
| 依赖管理 | uv + npm |
| 代码质量 | ruff（lint + format）+ mypy + tsc |
| 测试 | pytest |

## 数据库架构

按数据生命周期拆分为 4 个独立 SQLite 文件（`database/` 目录下）：

| 库名 | 用途 | 预估大小 |
|------|------|----------|
| `reference.db` | 静态参考数据（SDE 物品、市场分类、系统成本指数） | ~4 MB |
| `market.db` | 市场价格快照（频繁覆写） | ~18 MB |
| `blueprint.db` | 蓝图数据（活动、材料、产出、技能） | 中等 |
| `user.db` | 用户数据（机库、库存、蓝图、生产计划、角色技能） | 增长 |

通过 `services/infra/database_manager.py` 的 `ATTACH DATABASE` 机制支持跨库联合查询；历史行情使用 DuckDB 读取 Parquet 分区。

## 项目状态

- **版本阶段**：当前 0.x 开发阶段，功能与 API 均可能随时变化
- **许可证**：Apache License 2.0
- **来源数据**：ESI（市场价格）+ SDE（物品参考数据）
- **安全模型**：本地 Sidecar 使用每次启动生成的 `X-App-Token`，详见根目录 `SECURITY.md`

> ⚠️ 本项目仍在持续完善中。欢迎 [提交 Issue](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues) 或 Pull Request；安全问题请按 `SECURITY.md` 私下上报。
