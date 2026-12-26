/**
 * 人物设置对话框的动态 Schema 类型、默认值与归一化函数。
 */

import i18n from "../../../i18n";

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

function liveStrings(readers: (() => string)[]): string[] {
  const values: string[] = [];
  readers.forEach((read, index) => {
    Object.defineProperty(values, index, { enumerable: true, get: read });
  });
  return values;
}

export const DEFAULT_SLOT_TITLES: string[] = liveStrings([
  () => i18n.t("dialogs.config.charSchema.slotTitles.a"),
  () => i18n.t("dialogs.config.charSchema.slotTitles.b"),
  () => i18n.t("dialogs.config.charSchema.slotTitles.c"),
]);
export const FALLBACK_HUBS: TradeHubSchema[] = [
  {
    key: "jita",
    get name() {
      return i18n.t("dialogs.config.charSchema.hub.jita.name");
    },
    get faction_label() {
      return i18n.t("dialogs.config.charSchema.factionLabel", {
        name: i18n.t("dialogs.config.charSchema.hub.jita.factionName"),
      });
    },
    get corp_label() {
      return i18n.t("dialogs.config.charSchema.corpLabel", {
        name: i18n.t("dialogs.config.charSchema.hub.jita.corpName"),
      });
    },
  },
  {
    key: "amarr",
    get name() {
      return i18n.t("dialogs.config.charSchema.hub.amarr.name");
    },
    get faction_label() {
      return i18n.t("dialogs.config.charSchema.factionLabel", {
        name: i18n.t("dialogs.config.charSchema.hub.amarr.factionName"),
      });
    },
    get corp_label() {
      return i18n.t("dialogs.config.charSchema.corpLabel", {
        name: i18n.t("dialogs.config.charSchema.hub.amarr.corpName"),
      });
    },
  },
  {
    key: "dodixie",
    get name() {
      return i18n.t("dialogs.config.charSchema.hub.dodixie.name");
    },
    get faction_label() {
      return i18n.t("dialogs.config.charSchema.factionLabel", {
        name: i18n.t("dialogs.config.charSchema.hub.dodixie.factionName"),
      });
    },
    get corp_label() {
      return i18n.t("dialogs.config.charSchema.corpLabel", {
        name: i18n.t("dialogs.config.charSchema.hub.dodixie.corpName"),
      });
    },
  },
  {
    key: "rens",
    get name() {
      return i18n.t("dialogs.config.charSchema.hub.rens.name");
    },
    get faction_label() {
      return i18n.t("dialogs.config.charSchema.factionLabel", {
        name: i18n.t("dialogs.config.charSchema.hub.rens.factionName"),
      });
    },
    get corp_label() {
      return i18n.t("dialogs.config.charSchema.corpLabel", {
        name: i18n.t("dialogs.config.charSchema.hub.rens.corpName"),
      });
    },
  },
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
              get faction_label() {
                return i18n.t("dialogs.config.charSchema.factionLabel", { name: String(h[2]) });
              },
              get corp_label() {
                return i18n.t("dialogs.config.charSchema.corpLabel", { name: String(h[3]) });
              },
            };
          }
          const obj = h as Record<string, unknown>;
          const explicitFactionLabel = obj.faction_label || obj.factionLabel;
          const explicitCorpLabel = obj.corp_label || obj.corpLabel;
          const factionName = String(obj.faction_name || obj.faction || "");
          const corpName = String(obj.corp_name || obj.corp || "");
          return {
            key: String(obj.key || obj.id || ""),
            name: String(obj.name || obj.label || ""),
            get faction_label() {
              return explicitFactionLabel
                ? String(explicitFactionLabel)
                : i18n.t("dialogs.config.charSchema.factionLabel", { name: factionName });
            },
            get corp_label() {
              return explicitCorpLabel
                ? String(explicitCorpLabel)
                : i18n.t("dialogs.config.charSchema.corpLabel", { name: corpName });
            },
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
