/** 市场贸易套利页的固定选项与占位符。 */

import type { TradeSide } from "./types";

export const DASH = "—";

export const LIQUIDITY_OPTIONS = [
  { value: 0, label: "不限" },
  { value: 1, label: "两侧 ≥ 1" },
  { value: 10, label: "两侧 ≥ 10" },
  { value: 100, label: "两侧 ≥ 100" },
] as const;

export const SIDE_OPTIONS: { value: TradeSide; label: string }[] = [
  { value: "sell", label: "卖单" },
  { value: "buy", label: "买单" },
];
