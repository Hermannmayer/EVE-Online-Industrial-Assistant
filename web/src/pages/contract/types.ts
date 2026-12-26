/**
 * 合同市场页共享类型、常量与纯格式化函数。
 */

export type ContractTabKey = "auction" | "item_exchange" | "courier";

export interface RegionSuggestItem {
  region_id: number;
  name: string;
  en_name: string;
}

export interface ContractTaskState {
  busy: boolean;
  task_id?: string;
  kind?: string;
  title?: string;
  current?: number;
  total?: number;
  message?: string;
  error?: string;
}

export interface ContractCounts {
  auction: number;
  item_exchange: number;
  courier: number;
}

export const HUB_REGION_IDS: Record<string, number> = {
  Jita: 10000002,
  Amarr: 10000043,
  Dodixie: 10000032,
  Rens: 10000030,
  Hek: 10000042,
};

export const DASH = "—";
export const UNVALUED_STATUSES = new Set(["no_items", "no_price"]);

export const JUMP_MODE_OPTIONS = [
  { value: "none", label: "不计算" },
  { value: "shortest", label: "最短路线" },
  { value: "highsec", label: "避开低安" },
  { value: "custom", label: "自定义安全下限" },
] as const;

export type JumpMode = (typeof JUMP_MODE_OPTIONS)[number]["value"];

export const JUMP_STATUS_TEXT: Record<string, string> = {
  not_computed: "未计算",
  unknown_endpoint: "未知地点",
  unroutable: "需穿低安",
  ok: "",
};

export const TAB_DEFS: { key: ContractTabKey; label: string }[] = [
  { key: "auction", label: "拍卖" },
  { key: "item_exchange", label: "物品交换" },
  { key: "courier", label: "运输" },
];

export function isValued(row: Record<string, unknown>): boolean {
  return !UNVALUED_STATUSES.has(String(row.status ?? ""));
}

export function fmtIskInt(val: unknown): string {
  const n = Number(val);
  if (!val || Number.isNaN(n)) return DASH;
  return n.toLocaleString("zh-CN", { maximumFractionDigits: 0 });
}

export function fmtIskSigned(val: unknown): string {
  if (val === null || val === undefined || val === "") return DASH;
  const n = Number(val);
  if (Number.isNaN(n)) return DASH;
  return `${n >= 0 ? "+" : ""}${n.toLocaleString("zh-CN", { maximumFractionDigits: 0 })}`;
}

export function fmtPctSigned(val: unknown): string {
  if (val === null || val === undefined || val === "") return DASH;
  const n = Number(val);
  if (Number.isNaN(n)) return DASH;
  return `${n >= 0 ? "+" : ""}${n.toFixed(1)}%`;
}

export function fmtRemaining(seconds: unknown): string {
  if (seconds === null || seconds === undefined || seconds === "") return DASH;
  const secs = Math.floor(Number(seconds));
  if (Number.isNaN(secs)) return DASH;
  if (secs <= 0) return "已过期";
  const days = Math.floor(secs / 86400);
  const rest = secs % 86400;
  const hours = Math.floor(rest / 3600);
  if (days > 0) return `${days}天${hours}小时`;
  const minutes = Math.floor((rest % 3600) / 60);
  return `${hours}小时${minutes}分`;
}

export function fmtPlace(station: unknown, system: unknown, security: unknown): string {
  if (!station) return "未知地点";
  const sec = security !== null && security !== undefined && !Number.isNaN(Number(security))
    ? ` ${Number(security).toFixed(1)}`
    : "";
  return system ? `${String(station)} (${String(system)}${sec})` : String(station);
}

export function contentCellText(row: Record<string, unknown>): string {
  const name = String(row.top_item_name ?? "");
  if (!name) return "";
  const cnt = Number(row.item_count ?? 0);
  return cnt > 1 ? `${name} +${cnt - 1}` : name;
}
