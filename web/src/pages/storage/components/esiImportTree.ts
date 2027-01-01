/**
 * ESI 同步预览分组的「星系 → 空间站/建筑 → 分部」三级树构建与搜索过滤纯函数。
 */

export interface EsiTopItemPreview {
  type_id: number;
  name: string;
  quantity: number;
}

export interface EsiPreviewGroup {
  key: string;
  label: string;
  solar_system_id?: number | null;
  solar_system_name?: string;
  location_id?: number | null;
  location_name?: string;
  location_kind?: "station" | "structure" | "other";
  location_flag?: string;
  division?: string;
  count: number;
  top_items?: EsiTopItemPreview[];
  items?: unknown[];
}

export interface EsiLocationNode {
  locationKey: string;
  locationId: number;
  locationName: string;
  locationKind: "station" | "structure" | "other";
  totalCount: number;
  groups: EsiPreviewGroup[];
}

export interface EsiSystemNode {
  systemKey: string;
  systemId: number;
  systemName: string;
  isTargetSystem: boolean;
  totalCount: number;
  locationCount: number;
  locations: EsiLocationNode[];
  groupKeys: string[];
}

/** 将平铺的 ESI 预览分组聚合成「星系 → 建筑 → 分部」三级树，支持关键词过滤与同星系置顶。 */
export function buildEsiLocationTree(
  groups: EsiPreviewGroup[],
  options: {
    targetSystemId?: number | null;
    searchQuery?: string;
    onlySameSystem?: boolean;
    unknownSystemLabel?: string;
    unknownLocationLabel?: string;
  } = {}
): EsiSystemNode[] {
  const {
    targetSystemId = null,
    searchQuery = "",
    onlySameSystem = false,
    unknownSystemLabel = "Unknown system",
    unknownLocationLabel = "Unknown location",
  } = options;
  const kw = searchQuery.trim().toLowerCase();

  const filtered = groups.filter((g) => {
    const sysId = Number(g.solar_system_id || 0);
    if (onlySameSystem && targetSystemId && targetSystemId > 0 && sysId !== targetSystemId) {
      return false;
    }
    if (!kw) return true;
    const haystack: string[] = [
      g.solar_system_name || "",
      g.location_name || "",
      g.division || "",
      g.location_flag || "",
      g.label || "",
      ...(g.top_items || []).map((it) => it.name || ""),
    ];
    return haystack.some((text) => text.toLowerCase().includes(kw));
  });

  const sysMap = new Map<
    string,
    {
      systemKey: string;
      systemId: number;
      systemName: string;
      isTargetSystem: boolean;
      totalCount: number;
      groupKeys: string[];
      locMap: Map<string, EsiLocationNode>;
    }
  >();

  for (const g of filtered) {
    const sysId = Number(g.solar_system_id || 0);
    const sysName = (g.solar_system_name || "").trim() || unknownSystemLabel;
    const sysKey = sysId > 0 ? `sys:${sysId}` : `sys-name:${sysName}`;
    let sysNode = sysMap.get(sysKey);
    if (!sysNode) {
      sysNode = {
        systemKey: sysKey,
        systemId: sysId,
        systemName: sysName,
        isTargetSystem: Boolean(targetSystemId && targetSystemId > 0 && sysId === targetSystemId),
        totalCount: 0,
        groupKeys: [],
        locMap: new Map(),
      };
      sysMap.set(sysKey, sysNode);
    }

    const locId = Number(g.location_id || 0);
    const locName = (g.location_name || "").trim() || unknownLocationLabel;
    const locKey = locId > 0 ? `${sysKey}|loc:${locId}` : `${sysKey}|loc-name:${locName}`;
    let locNode = sysNode.locMap.get(locKey);
    if (!locNode) {
      locNode = {
        locationKey: locKey,
        locationId: locId,
        locationName: locName,
        locationKind: g.location_kind || (locId >= 1_000_000_000_000 ? "structure" : locId > 0 ? "station" : "other"),
        totalCount: 0,
        groups: [],
      };
      sysNode.locMap.set(locKey, locNode);
    }

    const cnt = Number(g.count || 0);
    locNode.groups.push(g);
    locNode.totalCount += cnt;
    sysNode.totalCount += cnt;
    sysNode.groupKeys.push(g.key);
  }

  const result: EsiSystemNode[] = [];
  for (const s of sysMap.values()) {
    const locations = Array.from(s.locMap.values()).sort((a, b) => {
      if (b.totalCount !== a.totalCount) return b.totalCount - a.totalCount;
      return a.locationName.localeCompare(b.locationName);
    });
    for (const loc of locations) {
      loc.groups.sort((a, b) => (a.location_flag || a.division || a.label).localeCompare(b.location_flag || b.division || b.label));
    }
    result.push({
      systemKey: s.systemKey,
      systemId: s.systemId,
      systemName: s.systemName,
      isTargetSystem: s.isTargetSystem,
      totalCount: s.totalCount,
      locationCount: locations.length,
      locations,
      groupKeys: s.groupKeys,
    });
  }

  result.sort((a, b) => {
    if (a.isTargetSystem !== b.isTargetSystem) return a.isTargetSystem ? -1 : 1;
    if (b.totalCount !== a.totalCount) return b.totalCount - a.totalCount;
    return a.systemName.localeCompare(b.systemName);
  });
  return result;
}
