/** LP 商店面板的筛选与排序选项常量。 */

export const DAILY_ISK_PRESETS = [
  { labelKey: "monitor.lp.any", val: 0 },
  { labelKey: "monitor.lp.dailyIsk100m", val: 1e8 },
  { labelKey: "monitor.lp.dailyIsk500m", val: 5e8 },
  { labelKey: "monitor.lp.dailyIsk1b", val: 1e9 },
] as const;

export const OFFER_TYPE_OPTIONS = [
  { key: "all", labelKey: "monitor.common.all" },
  { key: "item", labelKey: "monitor.lp.offerTypeItem" },
  { key: "bpc", labelKey: "monitor.lp.offerTypeBpc" },
] as const;

export const SORT_OPTIONS = [
  { key: "isk_per_lp", labelKey: "monitor.lp.sortOrderIskPerLp" },
  { key: "instant_isk_per_lp", labelKey: "monitor.lp.sortInstantIskPerLp" },
  { key: "liquidity", labelKey: "monitor.lp.sortLiquidity" },
  { key: "daily_isk", labelKey: "monitor.lp.sortDailyIsk" },
] as const;
