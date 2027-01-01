/**
 * 机库设置左侧树构建纯函数：按「星系 → 空间站/建筑（或手工未绑定）→ 机库/分部」分组并统计同建筑共享数。
 */

import { parseEsiBinding, type HangarDraft, type HangarEsiBinding, type HangarRow } from "./hangarSchema";
import type { RhineSelectOption } from "../../ui/RhineSelect";

export interface HangarTreeLeaf {
  hangar: HangarRow;
  draft: HangarDraft | undefined;
  mode: "manual" | "personal" | "corp";
  divisionShort: string;
  locationId: number;
  siblingCount: number;
}

export interface HangarTreeLocationNode {
  locationKey: string;
  locationId: number;
  locationName: string;
  isUnbound: boolean;
  items: HangarTreeLeaf[];
}

export interface HangarTreeSystemNode {
  systemKey: string;
  systemId: number;
  systemName: string;
  isUnbound: boolean;
  locations: HangarTreeLocationNode[];
  totalCount: number;
}

/** 计算每个已绑定 `location_id` 下挂靠的机库数量，用于提示同建筑共享设施配置。 */
export function countHangarsByLocation(
  hangars: HangarRow[],
  drafts: Record<number, HangarDraft>
): Map<number, number> {
  const counts = new Map<number, number>();
  for (const h of hangars) {
    const locId = Number(drafts[h.id]?.esi_binding?.location_id ?? 0);
    if (locId > 0) {
      counts.set(locId, (counts.get(locId) ?? 0) + 1);
    }
  }
  return counts;
}

/** 将扁平机库列表聚合成「星系 → 空间站/建筑 → 机库/分部」三级树。 */
export function buildHangarSettingsTree(
  hangars: HangarRow[],
  drafts: Record<number, HangarDraft>,
  labels: {
    unboundSystemLabel: string;
    unboundLocationLabel: string;
  }
): HangarTreeSystemNode[] {
  const locCounts = countHangarsByLocation(hangars, drafts);
  const sysMap = new Map<
    string,
    {
      systemKey: string;
      systemId: number;
      systemName: string;
      isUnbound: boolean;
      locMap: Map<string, HangarTreeLocationNode>;
      totalCount: number;
    }
  >();

  for (const h of hangars) {
    const d = drafts[h.id];
    const binding = d?.esi_binding;
    const mode = binding?.mode ?? "manual";
    const locId = Number(binding?.location_id ?? 0);
    const sysId = Number(d?.system_id ?? h.solar_system_id ?? 0);
    const sysName = (d?.system_name || h.system_name || "").trim();
    const isUnboundSys = sysId <= 0 && !sysName;
    const sysKey = isUnboundSys ? "sys:unbound" : sysId > 0 ? `sys:${sysId}` : `sys-name:${sysName}`;

    let sysNode = sysMap.get(sysKey);
    if (!sysNode) {
      sysNode = {
        systemKey: sysKey,
        systemId: sysId,
        systemName: isUnboundSys ? labels.unboundSystemLabel : sysName || String(sysId),
        isUnbound: isUnboundSys,
        locMap: new Map(),
        totalCount: 0,
      };
      sysMap.set(sysKey, sysNode);
    }

    const isUnboundLoc = locId <= 0;
    const locName = isUnboundLoc
      ? labels.unboundLocationLabel
      : (binding?.location_name || String(locId)).trim();
    const locKey = isUnboundLoc ? `${sysKey}|loc:manual` : `${sysKey}|loc:${locId}`;
    let locNode = sysNode.locMap.get(locKey);
    if (!locNode) {
      locNode = {
        locationKey: locKey,
        locationId: locId,
        locationName: locName,
        isUnbound: isUnboundLoc,
        items: [],
      };
      sysNode.locMap.set(locKey, locNode);
    }

    const divShort = (binding?.division_label || binding?.location_flag || binding?.division || "").trim();
    locNode.items.push({
      hangar: h,
      draft: d,
      mode,
      divisionShort: divShort,
      locationId: locId,
      siblingCount: locId > 0 ? (locCounts.get(locId) ?? 1) : 1,
    });
    sysNode.totalCount += 1;
  }

  const out: HangarTreeSystemNode[] = [];
  for (const s of sysMap.values()) {
    const locations = Array.from(s.locMap.values()).sort((a, b) => {
      if (a.isUnbound !== b.isUnbound) return a.isUnbound ? 1 : -1;
      return a.locationName.localeCompare(b.locationName);
    });
    out.push({
      systemKey: s.systemKey,
      systemId: s.systemId,
      systemName: s.systemName,
      isUnbound: s.isUnbound,
      locations,
      totalCount: s.totalCount,
    });
  }

  out.sort((a, b) => {
    if (a.isUnbound !== b.isUnbound) return a.isUnbound ? 1 : -1;
    return a.systemName.localeCompare(b.systemName);
  });
  return out;
}

export interface GroupedHangarSelectItem {
  id: number;
  name: string;
  system_name?: string | null;
  solar_system_id?: number | null;
  esi_binding?: HangarEsiBinding | string | null;
}

/** 构建仓库页顶部机库下拉的分组选项：已绑定建筑按「星系 · 建筑」聚合排前，未绑定归入末尾分组。 */
export function buildGroupedHangarSelectOptions(
  hangars: GroupedHangarSelectItem[],
  labels: {
    unboundGroupLabel: string;
    modeCorpLabel: string;
    modePersonalLabel: string;
    modeManualLabel: string;
  }
): RhineSelectOption[] {
  const buckets = new Map<string, { isUnbound: boolean; group: string; options: RhineSelectOption[] }>();

  for (const h of hangars) {
    const binding = parseEsiBinding(h.esi_binding);
    const locId = Number(binding.location_id ?? 0);
    const isBound = binding.mode !== "manual" && locId > 0;
    const sysName = (h.system_name || "").trim();
    const locName = (binding.location_name || (locId > 0 ? String(locId) : "")).trim();
    const divLabel = (binding.division_label || binding.location_flag || binding.division || "").trim();

    const group = isBound
      ? sysName
        ? `${sysName} · ${locName}`
        : locName
      : sysName
        ? `${sysName} · ${labels.unboundGroupLabel}`
        : labels.unboundGroupLabel;
    const bucketKey = isBound ? `0:${group}` : `1:${group}`;

    const subtitle =
      binding.mode === "corp"
        ? divLabel
          ? `${labels.modeCorpLabel} · ${divLabel}`
          : labels.modeCorpLabel
        : binding.mode === "personal"
          ? labels.modePersonalLabel
          : labels.modeManualLabel;

    const searchText = [h.name, sysName, locName, divLabel, subtitle].filter(Boolean).join(" ");

    let bucket = buckets.get(bucketKey);
    if (!bucket) {
      bucket = { isUnbound: !isBound, group, options: [] };
      buckets.set(bucketKey, bucket);
    }
    bucket.options.push({
      value: String(h.id),
      label: h.name,
      group,
      subtitle,
      searchText,
    });
  }

  return Array.from(buckets.values())
    .sort((a, b) => {
      if (a.isUnbound !== b.isUnbound) return a.isUnbound ? 1 : -1;
      return a.group.localeCompare(b.group);
    })
    .flatMap((b) => b.options);
}
