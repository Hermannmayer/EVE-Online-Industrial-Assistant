/**
 * 机库设置的设施类型、默认机库与改装件辅助类型和函数。
 */

export interface HangarRow {
  id: number;
  name: string;
  system_id?: number | null;
  solar_system_id?: number | null;
  system_name?: string;
  facility_type?: string;
  facility_tax?: number | null;
  rigs?: number[];
}

export interface RigCatalogItem {
  type_id: number;
  zh_name: string;
  en_name?: string;
  group_id?: number;
  category_key: string;
  category_label: string;
  effect?: string;
  mat_bonus: number;
  time_bonus: number;
}

export interface HangarDraft {
  name: string;
  system_id: number | null;
  system_name: string;
  facility_type: string;
  tax_follow_default: boolean;
  tax_value: number;
  rigs: number[];
}

export const FACILITY_OPTIONS = [
  { value: "npc", label: "NPC 空间站", mat: 1.0, cost: 1.0, time: 1.0 },
  { value: "raitaru", label: "莱塔卢 (Raitaru, 中)", mat: 0.99, cost: 0.97, time: 0.85 },
  { value: "azbel", label: "阿兹贝尔 (Azbel, 大)", mat: 0.99, cost: 0.96, time: 0.8 },
  { value: "sotiyo", label: "索迪约 (Sotiyo, 超大)", mat: 0.99, cost: 0.95, time: 0.7 },
];

export const DEFAULT_HANGAR_ROWS: { key: "research" | "mat" | "output" | "trade"; label: string }[] = [
  { key: "research", label: "科研机库" },
  { key: "mat", label: "制造材料机库" },
  { key: "output", label: "制造产出机库" },
  { key: "trade", label: "商业机库" },
];

export function getBaseBonusText(ftype: string): string {
  const hit = FACILITY_OPTIONS.find((f) => f.value === ftype);
  if (!hit || hit.value === "npc") return "NPC 空间站无结构本体加成，不可装配改装件";
  return `材料 ${hit.mat} / 成本 ${hit.cost} / 时间 ${hit.time}（NPC=1.0）`;
}

export function formatRigLabel(item: RigCatalogItem): string {
  const parts: string[] = [];
  if (item.mat_bonus) parts.push(`材料 ${item.mat_bonus > 0 ? "+" : ""}${item.mat_bonus.toFixed(1)}%`);
  if (item.time_bonus) parts.push(`时间 ${item.time_bonus > 0 ? "+" : ""}${item.time_bonus.toFixed(0)}%`);
  const bonus = parts.length > 0 ? parts.join("、") : "加成未拉取（运行数据初始化）";
  return `${item.zh_name}  [${bonus}]`;
}

export function parseRigIds(raw: unknown): number[] {
  if (Array.isArray(raw)) return raw.map((x) => Number(x)).filter((n) => Number.isFinite(n) && n > 0);
  if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) return parsed.map((x) => Number(x)).filter((n) => Number.isFinite(n) && n > 0);
    } catch {
      return [];
    }
  }
  return [];
}
