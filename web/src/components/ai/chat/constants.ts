/**
 * AI 助手停靠栏的快捷提问、工具到页面映射与提案类型文案常量。
 */
import type { NavKey } from "../../../theme/tokens";

export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;

export const QUICK_PROMPTS_BY_PAGE: Record<string, string[]> = {
  storage: [
    "common.ai.quickPrompts.hangarValue",
    "common.ai.quickPrompts.whatToKeep",
    "common.ai.quickPrompts.canBuild",
  ],
  industry: [
    "common.ai.quickPrompts.planReadiness",
    "common.ai.quickPrompts.procurement",
    "common.ai.quickPrompts.canBuild",
  ],
  watchlist: [
    "common.ai.quickPrompts.shipSpread",
    "common.ai.quickPrompts.injectorSpread",
    "common.ai.quickPrompts.inputPrices",
  ],
  trade: [
    "common.ai.quickPrompts.shipSpread",
    "common.ai.quickPrompts.injectorSpread",
    "common.ai.quickPrompts.plexArbitrage",
  ],
  stationTrading: [
    "common.ai.quickPrompts.shipSpread",
    "common.ai.quickPrompts.injectorSpread",
    "common.ai.quickPrompts.ordersVsMarket",
  ],
  contract: [
    "common.ai.quickPrompts.jitaContracts",
    "common.ai.quickPrompts.courierContracts",
    "common.ai.quickPrompts.ordersVsMarket",
  ],
  query: [
    "common.ai.quickPrompts.activeOrders",
    "common.ai.quickPrompts.characterSlots",
    "common.ai.quickPrompts.hangarAudit",
  ],
  estimate: [
    "common.ai.quickPrompts.investmentBrief",
    "common.ai.quickPrompts.priceMovers",
    "common.ai.quickPrompts.hangarAudit",
  ],
};

export const DEFAULT_QUICK_PROMPTS = [
  "common.ai.quickPrompts.canBuild",
  "common.ai.quickPrompts.hangarAudit",
  "common.ai.quickPrompts.planStatus",
];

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

export const PROPOSAL_KIND_KEYS: Record<string, string> = {
  build: "common.ai.proposalKind.build",
  watchlist: "common.ai.proposalKind.watchlist",
  purchase: "common.ai.proposalKind.purchase",
  plan_create_custom: "common.ai.proposalKind.planCreateCustom",
  plan_update: "common.ai.proposalKind.planUpdate",
  watchlist_update: "common.ai.proposalKind.watchlistUpdate",
  trade_cart_apply: "common.ai.proposalKind.tradeCartApply",
  composite: "common.ai.proposalKind.composite",
};
