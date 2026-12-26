# API 参考

本页汇总所有模块的函数级 API 文档。文档由 `scripts/gen_api_docs.py` 从源码自动生成，与代码同步更新。

::: tip 生成方式
每次 push main 时，CI 运行 `gen_api_docs.py` 重新生成所有 API 文档页。文档内容直接来自 Python AST 解析的函数签名和 docstring。
:::

## 工具层（core/）

| 模块 | 说明 |
|------|------|
| [`core.cache`](/api/core/cache) | `TtlLRUCache` 线程安全 LRU + TTL 缓存 |
| [`core.constants`](/api/core/constants) | 全局常量（贸易中心 ID 映射） |
| [`core.container`](/api/core/container) | IOC 容器 — 15+ 服务生命周期管理 |
| [`core.eve_formulas`](/api/core/eve_formulas) | EVE Online 游戏公式（税率、经纪人费率、精炼产出率等） |
| [`core.hot_reload`](/api/core/hot_reload) | dev.py 热重载支持 |
| [`core.logger`](/api/core/logger) | 日志配置 |
| [`core.paths`](/api/core/paths) | 所有路径集中管理 |
| [`core.single_instance`](/api/core/single_instance) | 单实例锁（防止多开） |
| [`core.version`](/api/core/version) | 单一版本源（`__version__`） |

## 业务层 — 核心服务（services/）

| 模块 | 说明 |
|------|------|
| [`services.market.scoring_service`](/api/services/market/scoring_service) | 评分核心 — ScoringCache + 定价查询 + 制造/贸易/精炼评分 |
| [`domain/formulas.py`](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/blob/main/domain/formulas.py) | 制造计算核心（材料用量/安装费/生产时长） |
| [`services.market.pricing_service`](/api/services/market/pricing_service) | 统一定价 + 成交量 + 系统成本指数 |
| [`services.industry.bom_expander`](/api/services/industry/bom_expander) | BOM 递归展开（T2/T3 产业链完整材料树） |
| [`services.market.logistics`](/api/services/market/logistics) | 物流运费估算与利润计算 |
| [`services.industry.refining_service`](/api/services/industry/refining_service) | 精炼价值计算 |
| [`services.storage.inventory_manager`](/api/services/storage/inventory_manager) | 库存 CRUD + 加权平均成本 |
| [`services.industry.plan_aggregator`](/api/services/industry/plan_aggregator) | 计划数据聚合 |
| [`services.infra.database_manager`](/api/services/infra/database_manager) | 多库连接管理（ATTACH DATABASE） |
| [`services.infra.init_check`](/api/services/infra/init_check) | 数据初始化状态检测 |
| [`services.infra.init_service`](/api/services/infra/init_service) | 初始化服务（SDE/ESI 数据拉取） |

## 业务层 — 数据仓库（services/repositories/）

| 模块 | 说明 |
|------|------|
| [`services.repositories.item_repository`](/api/services/repositories/item_repository) | 物品数据仓库 |
| [`services.repositories.market_repository`](/api/services/repositories/market_repository) | 市场数据仓库 |
| [`services.repositories.blueprint_repository`](/api/services/repositories/blueprint_repository) | 蓝图数据仓库 |
| [`services.repositories.plan_repository`](/api/services/repositories/plan_repository) | 生产计划仓库 |

## 业务层 — 其他（services/）

| 模块 | 说明 |
|------|------|
| [`services.storage.blueprint_reader`](/api/services/storage/blueprint_reader) | 蓝图数据读取 |
| [`services.infra.name_resolver`](/api/services/infra/name_resolver) | 物品名称解析 |
| [`services.infra.terminology`](/api/services/infra/terminology) | EVE 术语查询 |
| [`services.esi.char_config_resolver`](/api/services/esi/char_config_resolver) | 角色配置合并解析 |
| [`services.esi.char_config_validator`](/api/services/esi/char_config_validator) | 角色配置验证 |
| [`services.infra.schema_migrations`](/api/services/infra/schema_migrations) | 数据库 Schema 迁移 |
| [`services.market.watchlist_manager`](/api/services/market/watchlist_manager) | 关注列表管理 |
| [`services.market.price_history`](/api/services/market/price_history) | 价格历史查询与缓存 |
| [`services.esi.client`](/api/services/esi/client) | ESI HTTP 客户端 |

## 业务层 — 数据导入器（services/importers/）

| 模块 | 说明 |
|------|------|
| [`services.importers.getprices`](/api/services/importers/getprices) | 市场价格拉取 |
| [`services.importers.getindustry`](/api/services/importers/getindustry) | 工业系统成本指数拉取 |
| [`services.importers.getcontracts`](/api/services/importers/getcontracts) | 合同数据拉取 |

## 前端与桌面壳

> 旧版 Qt/QML 界面（`ui_qml/`）已整体移除，以上自动生成页不再包含 UI 模块。

| 位置 | 说明 |
|------|------|
| `api/routes/` | FastAPI 路由（query / industry / inventory / pulse / contract_trade / ai / system） |
| `web/src/` | React + TypeScript 前端（i18next 中英双语，按页面与共享组件分层） |
| `desktop-electron/src/` | Electron 零业务壳：主进程、Sidecar 拉起、窗口管理、更新器、IPC 与 preload |
