/**
 * AI 助手停靠栏的快捷提问、工具到页面映射与提案类型文案常量。
 */
import type { NavKey } from "../../../theme/tokens";

export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;

export const QUICK_PROMPTS_BY_PAGE: Record<string, string[]> = {
  storage: ["当前机库总价值多少？", "哪些物料值得保留或出售？", "当前库存能造什么？"],
  industry: ["检查所有计划的开工就绪状态", "汇总当前计划的待采购清单", "当前机库能造什么？"],
  watchlist: [
    "现在哪条热门船产业链毛利剪刀差在扩大？",
    "当前脑浆利差和主流 LP 汇率怎么样？",
    "我待开工产线里哪些原料近期涨太猛？",
  ],
  trade: [
    "现在哪条热门船产业链毛利剪刀差在扩大？",
    "当前脑浆利差和主流 LP 汇率怎么样？",
    "检查 PLEX 跨区套利价差",
  ],
  contract: ["查看吉他近期公开交换合同", "检查快递合同有没有高收益路线", "对比当前挂单与市场行情"],
  query: ["分析当前活跃挂单状态", "当前角色产线槽位还剩多少？", "盘点当前机库资产"],
  estimate: ["给我今日工业投资机会简报", "查看近期价格异动榜", "盘点当前机库资产"],
};

export const DEFAULT_QUICK_PROMPTS = ["当前机库能造什么？", "盘点当前机库资产", "检查生产计划开工状态"];

export const TOOL_PAGE_MAP: Record<string, NavKey> = {
  "inventory.": "storage",
  "blueprint.": "industry",
  "bom.": "industry",
  "plan.": "industry",
  "procurement.": "industry",
  "purchase.": "industry",
  "research.": "industry",
  "refining.": "query",
  "contract.": "contract",
  "watchlist.": "watchlist",
  "orders.": "query",
  "character.": "industry",
  "market.": "watchlist",
  "trade.": "trade",
  "analytics.appraise": "storage",
  "analytics.investment": "storage",
  "analytics.startable": "industry",
  "analytics.blueprints": "industry",
};

export const PROPOSAL_KIND_LABELS: Record<string, string> = {
  build: "生产排产",
  watchlist: "新增关注",
  purchase: "采购清单",
  plan_create_custom: "新建自定义计划",
  plan_update: "更新生产计划",
  watchlist_update: "更新关注阈值",
  trade_cart_apply: "应用贸易购物车",
  composite: "复合提案",
};
