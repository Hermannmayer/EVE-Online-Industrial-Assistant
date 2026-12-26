/** 市场贸易套利页的固定选项与占位符。 */

import type { TradeSide } from "./types";

export const DASH = "—";

export const LIQUIDITY_OPTIONS = [
  { value: 0, labelKey: "trade.liquidity.unlimited" },
  { value: 1, labelKey: "trade.liquidity.bothSides1" },
  { value: 10, labelKey: "trade.liquidity.bothSides10" },
  { value: 100, labelKey: "trade.liquidity.bothSides100" },
] as const;

export const SIDE_OPTIONS: { value: TradeSide; labelKey: string }[] = [
  { value: "sell", labelKey: "trade.side.sell" },
  { value: "buy", labelKey: "trade.side.buy" },
];

export const HUB_LABEL_KEYS: Record<string, string> = {
  Jita: "trade.hubs.jita",
  Amarr: "trade.hubs.amarr",
  Dodixie: "trade.hubs.dodixie",
  Rens: "trade.hubs.rens",
  Hek: "trade.hubs.hek",
};
