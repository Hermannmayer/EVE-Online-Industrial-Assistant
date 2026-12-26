/**
 * 机库设置的设施类型、默认机库与改装件辅助类型和函数。
 */

import i18n from "../../../i18n";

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

export const FACILITY_OPTIONS: { value: string; label: string; mat: number; cost: number; time: number }[] = [
  {
    value: "npc",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.facility.npc");
    },
    mat: 1.0,
    cost: 1.0,
    time: 1.0,
  },
  {
    value: "raitaru",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.facility.raitaru");
    },
    mat: 0.99,
    cost: 0.97,
    time: 0.85,
  },
  {
    value: "azbel",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.facility.azbel");
    },
    mat: 0.99,
    cost: 0.96,
    time: 0.8,
  },
  {
    value: "sotiyo",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.facility.sotiyo");
    },
    mat: 0.99,
    cost: 0.95,
    time: 0.7,
  },
];

export const DEFAULT_HANGAR_ROWS: { key: "research" | "mat" | "output" | "trade"; label: string }[] = [
  {
    key: "research",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.defaultHangar.research");
    },
  },
  {
    key: "mat",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.defaultHangar.mat");
    },
  },
  {
    key: "output",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.defaultHangar.output");
    },
  },
  {
    key: "trade",
    get label() {
      return i18n.t("dialogs.config.hangarSchema.defaultHangar.trade");
    },
  },
];

export function getBaseBonusText(ftype: string): string {
  const hit = FACILITY_OPTIONS.find((f) => f.value === ftype);
  if (!hit || hit.value === "npc") return i18n.t("dialogs.config.hangarSchema.baseBonus.npc");
  return i18n.t("dialogs.config.hangarSchema.baseBonus.text", {
    mat: hit.mat,
    cost: hit.cost,
    time: hit.time,
  });
}

export function formatRigLabel(item: RigCatalogItem): string {
  const parts: string[] = [];
  if (item.mat_bonus) {
    const value = `${item.mat_bonus > 0 ? "+" : ""}${item.mat_bonus.toFixed(1)}%`;
    parts.push(i18n.t("dialogs.config.hangarSchema.rig.mat", { value }));
  }
  if (item.time_bonus) {
    const value = `${item.time_bonus > 0 ? "+" : ""}${item.time_bonus.toFixed(0)}%`;
    parts.push(i18n.t("dialogs.config.hangarSchema.rig.time", { value }));
  }
  const bonus =
    parts.length > 0
      ? parts.join(i18n.t("dialogs.config.hangarSchema.rig.separator"))
      : i18n.t("dialogs.config.hangarSchema.rig.missingBonus");
  return i18n.t("dialogs.config.hangarSchema.rig.label", { name: item.zh_name, bonus });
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
