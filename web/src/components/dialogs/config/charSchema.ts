/**
 * 人物设置对话框的动态 Schema 类型、默认值与归一化函数。
 */

export interface SkillCategorySchema {
  name: string;
  icon: string;
  skills: string[];
}

export interface ImplantOptionSchema {
  type_id: number;
  zh_name: string;
  en_name?: string;
  bonus_desc?: string;
  slot?: string;
}

export interface TradeHubSchema {
  key: string;
  name: string;
  faction_label: string;
  corp_label: string;
}

export interface CharSchema {
  categories: SkillCategorySchema[];
  implants: ImplantOptionSchema[];
  slot_titles: string[];
  trade_hubs: TradeHubSchema[];
}

export const DEFAULT_SLOT_TITLES = ["插槽 A — 生产与研究", "插槽 B — 精炼与采矿", "插槽 C — 通用"];
export const FALLBACK_HUBS: TradeHubSchema[] = [
  { key: "jita", name: "吉他 Jita", faction_label: "派系声望 (加达里 Caldari):", corp_label: "军团声望 (加达里海军 Caldari Navy):" },
  { key: "amarr", name: "艾玛 Amarr", faction_label: "派系声望 (艾玛 Amarr):", corp_label: "军团声望 (皇族 Emperor Family):" },
  { key: "dodixie", name: "多迪 Dodixie", faction_label: "派系声望 (盖伦特 Gallente):", corp_label: "军团声望 (盖伦特统计局):" },
  { key: "rens", name: "伦斯 Rens", faction_label: "派系声望 (米玛塔尔 Minmatar):", corp_label: "军团声望 (米玛塔尔矿业):" },
];

const ICON_FALLBACK_MAP: Record<string, string> = {
  settings: "gear-six",
  wrench: "gear-six",
};

export function normalizeSchema(raw: Record<string, unknown> | null): CharSchema {
  if (!raw) {
    return { categories: [], implants: [], slot_titles: DEFAULT_SLOT_TITLES, trade_hubs: FALLBACK_HUBS };
  }
  const rawCats = (raw.categories ?? raw.skill_categories ?? []) as unknown[];
  const categories: SkillCategorySchema[] = rawCats.map((c) => {
    if (Array.isArray(c)) {
      return {
        name: String(c[0] || ""),
        icon: ICON_FALLBACK_MAP[String(c[1] || "gear-six")] || String(c[1] || "gear-six"),
        skills: Array.isArray(c[2]) ? c[2].map((s) => String(s)) : [],
      };
    }
    const obj = c as Record<string, unknown>;
    const iconRaw = String(obj.icon || obj.icon_key || "gear-six");
    return {
      name: String(obj.name || obj.label || ""),
      icon: ICON_FALLBACK_MAP[iconRaw] || iconRaw,
      skills: Array.isArray(obj.skills)
        ? obj.skills.map((s) => (typeof s === "string" ? s : String((s as Record<string, unknown>).name || "")))
        : [],
    };
  });

  const rawImps = (raw.implants ?? []) as Record<string, unknown>[];
  const implants: ImplantOptionSchema[] = rawImps.map((imp) => ({
    type_id: Number(imp.type_id ?? imp.typeId ?? 0),
    zh_name: String(imp.zh_name ?? imp.name ?? imp.label ?? ""),
    en_name: imp.en_name ? String(imp.en_name) : undefined,
    bonus_desc: imp.bonus_desc ?? imp.bonusDesc ? String(imp.bonus_desc ?? imp.bonusDesc) : "",
    slot: imp.slot ? String(imp.slot) : undefined,
  }));

  const rawSlots = (raw.slot_titles ?? raw.implant_slots ?? raw.slots) as unknown[];
  const slot_titles =
    Array.isArray(rawSlots) && rawSlots.length === 3
      ? rawSlots.map((s) => (typeof s === "string" ? s : String((s as Record<string, unknown>).title || "")))
      : DEFAULT_SLOT_TITLES;

  const rawHubs = (raw.trade_hubs ?? raw.hubs ?? []) as unknown[];
  const trade_hubs: TradeHubSchema[] =
    rawHubs.length > 0
      ? rawHubs.map((h) => {
          if (Array.isArray(h)) {
            return {
              key: String(h[0]),
              name: String(h[1]),
              faction_label: `派系声望 (${String(h[2])}):`,
              corp_label: `军团声望 (${String(h[3])}):`,
            };
          }
          const obj = h as Record<string, unknown>;
          return {
            key: String(obj.key || obj.id || ""),
            name: String(obj.name || obj.label || ""),
            faction_label: String(obj.faction_label || obj.factionLabel || `派系声望 (${obj.faction_name || obj.faction || ""}):`),
            corp_label: String(obj.corp_label || obj.corpLabel || `军团声望 (${obj.corp_name || obj.corp || ""}):`),
          };
        })
      : FALLBACK_HUBS;

  return { categories, implants, slot_titles, trade_hubs };
}

export function makeDefaultChar(hubs: TradeHubSchema[]): Record<string, unknown> {
  const market: Record<string, { faction_standing: number; corp_standing: number }> = {};
  for (const h of hubs) {
    market[h.key] = { faction_standing: 5.0, corp_standing: 5.0 };
  }
  return { skills: {}, implants: [null, null, null], market };
}
