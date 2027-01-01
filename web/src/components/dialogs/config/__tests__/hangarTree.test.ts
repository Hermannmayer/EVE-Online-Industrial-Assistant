import { describe, expect, it } from "vitest";
import { buildGroupedHangarSelectOptions, buildHangarSettingsTree } from "../hangarTree";
import type { HangarDraft, HangarRow } from "../hangarSchema";

const hangars: HangarRow[] = [
  { id: 1, name: "Manual Ore", solar_system_id: null, system_name: "" },
  { id: 2, name: "Freeport Mats", solar_system_id: 30000145, system_name: "New Caldari" },
  { id: 3, name: "Freeport BPC", solar_system_id: 30000145, system_name: "New Caldari" },
];

const drafts: Record<number, HangarDraft> = {
  1: {
    name: "Manual Ore",
    system_id: null,
    system_name: "",
    facility_type: "npc",
    tax_follow_default: true,
    tax_value: 0.25,
    rigs: [],
    esi_binding: { mode: "manual" },
  },
  2: {
    name: "Freeport Mats",
    system_id: 30000145,
    system_name: "New Caldari",
    facility_type: "azbel",
    tax_follow_default: false,
    tax_value: 1,
    rigs: [],
    esi_binding: {
      mode: "corp",
      location_id: 1030000000001,
      location_name: "New Caldari - Freeport",
      location_flag: "CorpSAG3",
    },
  },
  3: {
    name: "Freeport BPC",
    system_id: 30000145,
    system_name: "New Caldari",
    facility_type: "azbel",
    tax_follow_default: false,
    tax_value: 1,
    rigs: [],
    esi_binding: {
      mode: "corp",
      location_id: 1030000000001,
      location_name: "New Caldari - Freeport",
      location_flag: "CorpSAG4",
    },
  },
};

describe("buildHangarSettingsTree", () => {
  it("groups bound hangars under system -> structure with shared sibling counts and puts unbound manual last", () => {
    const tree = buildHangarSettingsTree(hangars, drafts, {
      unboundSystemLabel: "Unbound System",
      unboundLocationLabel: "Manual Hangars",
    });

    expect(tree).toHaveLength(2);
    expect(tree[0].systemId).toBe(30000145);
    expect(tree[0].locations).toHaveLength(1);
    expect(tree[0].locations[0].items).toHaveLength(2);
    expect(tree[0].locations[0].items[0].siblingCount).toBe(2);

    expect(tree[1].isUnbound).toBe(true);
    expect(tree[1].locations[0].isUnbound).toBe(true);
    expect(tree[1].locations[0].items[0].hangar.id).toBe(1);
  });
});

describe("buildGroupedHangarSelectOptions", () => {
  const labels = {
    unboundGroupLabel: "Unbound / Manual",
    modeCorpLabel: "Corp",
    modePersonalLabel: "Personal",
    modeManualLabel: "Manual",
  };

  it("groups bound hangars by system · structure ahead of unbound manual group", () => {
    const options = buildGroupedHangarSelectOptions(
      [
        { id: 1, name: "Manual Ore", system_name: "", esi_binding: { mode: "manual" } },
        {
          id: 2,
          name: "Freeport Mats",
          system_name: "New Caldari",
          esi_binding: {
            mode: "corp",
            location_id: 1030000000001,
            location_name: "Freeport",
            location_flag: "CorpSAG3",
          },
        },
        {
          id: 3,
          name: "Jita Personal",
          system_name: "Jita",
          esi_binding: {
            mode: "personal",
            location_id: 60003760,
            location_name: "Jita IV - Moon 4",
          },
        },
      ],
      labels
    );

    expect(options.map((o) => o.value)).toEqual(["3", "2", "1"]);
    expect(options[0].group).toBe("Jita · Jita IV - Moon 4");
    expect(options[1].group).toBe("New Caldari · Freeport");
    expect(options[2].group).toBe("Unbound / Manual");
  });

  it("builds accurate subtitle and searchText for corp division, personal, and manual items", () => {
    const options = buildGroupedHangarSelectOptions(
      [
        {
          id: 10,
          name: "BPC Vault",
          system_name: "New Caldari",
          esi_binding: {
            mode: "corp",
            location_id: 1030000000001,
            location_name: "Freeport",
            division_label: "CorpSAG4 · BPC",
          },
        },
        {
          id: 11,
          name: "My Station",
          system_name: "Jita",
          esi_binding: {
            mode: "personal",
            location_id: 60003760,
            location_name: "Jita 4-4",
          },
        },
        {
          id: 12,
          name: "Legacy Bin",
          system_name: "",
          esi_binding: null,
        },
      ],
      labels
    );

    const corp = options.find((o) => o.value === "10");
    const personal = options.find((o) => o.value === "11");
    const manual = options.find((o) => o.value === "12");

    expect(corp?.subtitle).toBe("Corp · CorpSAG4 · BPC");
    expect(corp?.searchText).toContain("New Caldari");
    expect(corp?.searchText).toContain("Freeport");
    expect(corp?.searchText).toContain("CorpSAG4 · BPC");

    expect(personal?.subtitle).toBe("Personal");
    expect(personal?.searchText).toContain("Jita 4-4");

    expect(manual?.subtitle).toBe("Manual");
    expect(manual?.group).toBe("Unbound / Manual");
  });
});
