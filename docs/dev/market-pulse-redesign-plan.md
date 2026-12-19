# 市场大盘重构计划（动态产业链 + 图表升级 + AI 联动）

> 基准提交：`bb77c5e4`（`0.28.3`，`main` 分支）
> 状态：已通过四维交叉审计（游戏实际 × 网上方案 × 软件实际 × 仓库设计规范），进入并行实施。

## 1. 设计目标与硬约束

1. **动态样本、零硬编码**：基于本地 `market.db.price_history` 近 30 日 Jita（`10000002`）真实 ISK 成交额动态筛选高流动性样本（T1 常规船链、T2 船/装备链、势力船/装备链），保留既有 CCP MER 5 指数（`mpi` / `pppi` / `sppi` / `cpi` / `plex`）作为宏观参考，不破坏既有物化表 `market_index_daily`。
2. **经济晴雨表与公开 LP 缓存**：
   - 脑浆/PLEX 利差（`44992` / `40519` / `40520`）复用本地现有行情与历史，零新数据源。
   - LP 商店兑换表通过 ESI 公开免登录接口 `/loyalty/stores/{corp_id}/offers/` 按需落盘到 `market.db.lp_store_offers`（可重建缓存，不走 `schema_migrations`，不新增任何 OAuth scope）；无缓存时优雅降级不报错。
3. **性能红线**：
   - 动态选篮与产业链每日剪刀差序列在后台线程物化至 `market.db.market_chain_daily`，切页仅读物化结果（目标 < 50ms）；只从本地 `price_history` 已有记录选品，主刷新零新增 ESI 历史请求。
   - `FLineChart.qml` 严禁 `Canvas`，成交额副图与高低价带采用单 `ShapePath` 批绘制，悬停十字准星隔离在独立顶层 `Item`，归一化序列按视口缓存。
4. **仓库设计规范**：
   - `bootstrap/container.py` 不新增服务属性；AI 层零网络、只读本地 4 库、工具返回 ≤ 200 行。
   - 图表颜色统一由 Python 侧经 `domain.theme_contrast.ensure_contrast` 计算下发；QML 字号/间距乘 `Theme.fontScale`（不用 `Theme.fs()`）；图表容器用 `FPanel`/`FChartStage`（不用 `FSection`）；表行点击用 `FTableClickArea`。

## 2. 三批并行作用域划分

| 批次 | 负责范围 | 互斥写作用域 |
|---|---|---|
| **批次 1** | 数据引擎、LP 公开导入、真异动与 1-tick 报价、AI 只读工具与流动性升级 | `services/market_chain_service.py`、`services/market_movers_service.py`、`services/market_advice_service.py`、`services/importers/getlpstore.py`、`services/ai_market.py`、`services/ai_tools.py` |
| **批次 2** | `FLineChart.qml` 图表升级、`MarketPulseBridge` 桥接与大盘 QML 页面重构 | `ui_qml/qml/components/FLineChart.qml`、`ui_qml/bridge/market_pulse_bridge.py`、`ui_qml/qml/pages/MarketPulsePane.qml`、`ui_qml/qml/pages/market_pulse/*.qml` |
| **批次 3** | AI 一键解读联动、上下文注入、文档同步与最终交叉审计/回归 | `ui_qml/bridge/ai_bridge.py`、`docs/dev/market-index.md`、`docs/dev/ui-blueprint.md` + 精简回归单测 |

## 3. 验收标准

- `pytest` 全量通过（含新增核心算法最小回归单测，不修改既有测试变绿）。
- `ruff check` 与 `mypy` 零报错。
- 性能实测：大盘物化 < 300ms、切页读物化 < 50ms、深浅主题对比度达标、无头 QML 加载零警告/零白屏。
- 产出完整本地提交与 `.patch` 补丁包供审查合并。
