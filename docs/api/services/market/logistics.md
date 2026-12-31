# services.market.logistics

> 源文件 `services/market/logistics.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

物流/运输分析 — 运费估算与利润计算（Facade）

提供跨区域运输的跳数计算、带权避险路由、多单约束 TSP 规划与智能派单推荐。
数据来源：硬编码 TRADE_HUB_DISTANCES 距离表、reference.db stargate/solar_system 表。

⚠️ **`compute_jumps` / 距离工具仍在使用**：`services/contract_service.py` 用它给合同每行算跳数，
`list_trade_hub_distances` 供 UI 距离表。原运费估算（`estimate_freight_cost`）与运输利润
（`calc_transport_profit`）没有 UI 调用方，已按 2026-10-17 审计 04-4 删除；将来接合同市场时再按需加回。

_（此模块无可公开的类或函数）_
