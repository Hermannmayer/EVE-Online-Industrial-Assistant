/** LP 商店面板的筛选与排序选项常量。 */

export const DAILY_ISK_PRESETS = [
  { label: "不限", val: 0 },
  { label: "≥100M", val: 1e8 },
  { label: "≥500M", val: 5e8 },
  { label: "≥1B", val: 1e9 },
] as const;

export const OFFER_TYPE_OPTIONS = [
  { key: "all", label: "全部" },
  { key: "item", label: "直接兑换" },
  { key: "bpc", label: "蓝图造船 (BPC)" },
] as const;

export const SORT_OPTIONS = [
  { key: "isk_per_lp", label: "挂单 ISK/LP" },
  { key: "instant_isk_per_lp", label: "即时 ISK/LP" },
  { key: "liquidity", label: "综合流动性" },
  { key: "daily_isk", label: "日成交额" },
] as const;
