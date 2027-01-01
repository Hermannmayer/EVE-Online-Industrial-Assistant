import { describe, expect, it } from "vitest";
import { buildEsiLocationTree, type EsiPreviewGroup } from "../esiImportTree";

const sampleGroups: EsiPreviewGroup[] = [
  {
    key: "60003760:CorpSAG3",
    label: "Jita IV - Moon 4 · CorpSAG3 · 制造材料",
    solar_system_id: 30000142,
    solar_system_name: "吉他 (Jita)",
    location_id: 60003760,
    location_name: "Jita IV - Moon 4 - Caldari Navy Assembly Plant",
    location_kind: "station",
    location_flag: "CorpSAG3",
    division: "CorpSAG3 · 制造材料",
    count: 500,
    top_items: [{ type_id: 34, name: "三钛合金", quantity: 10000 }],
  },
  {
    key: "1000000000001:CorpSAG4",
    label: "New Caldari - Freeport · CorpSAG4 · T1蓝图copy",
    solar_system_id: 30000145,
    solar_system_name: "新加达里 (New Caldari)",
    location_id: 1000000000001,
    location_name: "New Caldari - Freeport",
    location_kind: "structure",
    location_flag: "CorpSAG4",
    division: "CorpSAG4 · T1蓝图copy",
    count: 92,
    top_items: [{ type_id: 687, name: "裂谷级蓝图", quantity: 1 }],
  },
  {
    key: "60003466:CorpSAG5",
    label: "New Caldari II - Kaalakiota · CorpSAG5 · T2蓝图copy",
    solar_system_id: 30000145,
    solar_system_name: "新加达里 (New Caldari)",
    location_id: 60003466,
    location_name: "New Caldari II - Kaalakiota",
    location_kind: "station",
    location_flag: "CorpSAG5",
    division: "CorpSAG5 · T2蓝图copy",
    count: 148,
    top_items: [],
  },
];

describe("buildEsiLocationTree", () => {
  it("groups by solar system -> location -> division and pins target system first", () => {
    const tree = buildEsiLocationTree(sampleGroups, { targetSystemId: 30000145 });
    expect(tree).toHaveLength(2);
    expect(tree[0].systemId).toBe(30000145);
    expect(tree[0].isTargetSystem).toBe(true);
    expect(tree[0].locationCount).toBe(2);
    expect(tree[0].totalCount).toBe(240);
    expect(tree[1].systemId).toBe(30000142);
  });

  it("filters by item name inside top_items and supports onlySameSystem", () => {
    const byItem = buildEsiLocationTree(sampleGroups, { searchQuery: "三钛合金" });
    expect(byItem).toHaveLength(1);
    expect(byItem[0].locations[0].groups[0].key).toBe("60003760:CorpSAG3");

    const sameOnly = buildEsiLocationTree(sampleGroups, {
      targetSystemId: 30000145,
      onlySameSystem: true,
    });
    expect(sameOnly).toHaveLength(1);
    expect(sameOnly[0].systemId).toBe(30000145);
  });
});
