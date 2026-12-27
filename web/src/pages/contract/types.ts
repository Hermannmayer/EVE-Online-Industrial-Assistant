/**
 * 合同市场页共享类型、常量与纯格式化函数。
 */

import type { TFunction } from "i18next";

export type ContractTabKey = "auction" | "item_exchange" | "courier" | "public_courier";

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
  public_courier?: number;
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
  { value: "none", labelKey: "contract.jumpMode.none" },
  { value: "shortest", labelKey: "contract.jumpMode.shortest" },
  { value: "highsec", labelKey: "contract.jumpMode.highsec" },
  { value: "custom", labelKey: "contract.jumpMode.custom" },
] as const;

export type JumpMode = (typeof JUMP_MODE_OPTIONS)[number]["value"];

export const JUMP_STATUS_KEYS: Record<string, string | undefined> = {
  not_computed: "contract.jumpStatus.notComputed",
  unknown_endpoint: "contract.jumpStatus.unknownEndpoint",
  unroutable: "contract.jumpStatus.unroutable",
  ok: "",
};

export const TAB_DEFS: { key: ContractTabKey; labelKey: string }[] = [
  { key: "auction", labelKey: "contract.tabs.auction" },
  { key: "item_exchange", labelKey: "contract.tabs.itemExchange" },
  { key: "courier", labelKey: "contract.tabs.courier" },
  { key: "public_courier", labelKey: "contract.tabs.publicCourier" },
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

export function fmtRemaining(seconds: unknown, t: TFunction): string {
  if (seconds === null || seconds === undefined || seconds === "") return DASH;
  const secs = Math.floor(Number(seconds));
  if (Number.isNaN(secs)) return DASH;
  if (secs <= 0) return t("contract.remaining.expired");
  const days = Math.floor(secs / 86400);
  const rest = secs % 86400;
  const hours = Math.floor(rest / 3600);
  if (days > 0) return t("contract.remaining.daysHours", { days, hours });
  const minutes = Math.floor((rest % 3600) / 60);
  return t("contract.remaining.hoursMinutes", { hours, minutes });
}

export function fmtPlace(station: unknown, system: unknown, security: unknown, t: TFunction): string {
  if (!station) return t("contract.place.unknown");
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
