/** 工业制造页与工作台的纯函数：状态判定、格式化、树形排序与列偏好读取。 */

import { fmtIsk } from "../../lib/api";
import type { SimplePlanRow } from "../../components/dialogs/AdvancedDialogs";
import i18n from "../../i18n";
import { PLAN_COLUMNS, STATUS_LABELS, TABLE_PREF_KEY } from "./constants";
import type {
  BlueprintCellInfo,
  ChildCounts,
  ExtendedPlanRow,
  StatusDisplay,
  TablePrefs,
} from "./types";

export const isRunningStatus = (st?: string) => st === "in_progress" || st === "running";
export const isReadyStatus = (st?: string) => st === "ready" || st === "completing";
export const isDoneStatus = (st?: string) => st === "completed" || st === "done";

export function getMarginTierMeta(mv: number): { cls: string; prefix: string } {
  if (mv >= 45) {
    return { cls: "bg-fuchsia-500/20 text-fuchsia-500 border-fuchsia-500/60 font-bold", prefix: "★ " };
  }
  if (mv >= 25) {
    return { cls: "bg-sky-500/20 text-sky-500 border-sky-500/60 font-bold", prefix: "" };
  }
  if (mv >= 10) {
    return { cls: "bg-emerald-500/20 text-emerald-500 border-emerald-500/60 font-semibold", prefix: "" };
  }
  if (mv >= 0) {
    return { cls: "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-[var(--border)]", prefix: "" };
  }
  return { cls: "bg-red-500/20 text-red-500 border-red-500/60 font-semibold", prefix: "" };
}

export function fmtDhms(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds || 0));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d${h}h${m}m`;
  if (h > 0) return `${h}h${m}m`;
  return `${m}m`;
}

export function fmtMmDd(ms: number): string {
  const d = new Date(ms);
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${mm}-${dd}`;
}

export function fmtShortRem(sec: number | null | undefined): string {
  if (sec === null || sec === undefined) return i18n.t("industry.time.running");
  const s = Math.max(0, Math.floor(sec));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d${h}h`;
  if (h > 0) return `${h}h${m}m`;
  return `${m}m`;
}

export function fmtSignedIsk(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const n = Number(val);
  const sign = n > 0 ? "+" : n < 0 ? "-" : "";
  return `${sign}${fmtIsk(Math.abs(n))}`;
}

export function boundLineCapacity(p: ExtendedPlanRow): number {
  if (p.bound_capacity !== undefined && p.bound_capacity !== null) return Number(p.bound_capacity);
  const bound = p.bound_blueprint_ids || [];
  if (bound.length > 0) return bound.length;
  return p.assigned_blueprint_id ? 1 : 0;
}

export function getLineLevels(p: ExtendedPlanRow): [number, number][] {
  const me = Number(p.me_level ?? p.me ?? 0);
  const te = Number(p.te_level ?? p.te ?? 0);
  const levels = (p.line_levels || []).map(([a, b]): [number, number] => [Number(a), Number(b)]);
  return levels.some(([a, b]) => a !== me || b !== te) ? levels : [];
}

export function getBlueprintCellInfo(p: ExtendedPlanRow): BlueprintCellInfo {
  const levels = getLineLevels(p);
  let me = Number(p.me_level ?? p.me ?? 0);
  let te = Number(p.te_level ?? p.te ?? 0);
  const uniqueLevels = new Set(levels.map(([a, b]) => `${a}-${b}`));
  const mixed = uniqueLevels.size > 1 ? "≠" : "";
  if (levels.length > 0) {
    me = Math.min(...levels.map(([a]) => a));
    te = Math.min(...levels.map(([, b]) => b));
  }
  const hasImg = Boolean(p.has_image);
  const need = Number(p.need_blueprints ?? 1);
  const cap = boundLineCapacity(p);
  const shortBy = Math.max(0, need - cap);
  const bpMark =
    cap >= need
      ? ` ✔${cap}/${need}`
      : need > 0
      ? ` ${i18n.t("industry.blueprint.shortBy", { count: shortBy })}`
      : "";
  const tip =
    levels.length > 0
      ? i18n.t("industry.blueprint.lineLevelsTip", {
          lines: levels
            .map(([a, b], idx) =>
              i18n.t("industry.blueprint.lineLevelLine", { index: idx + 1, me: a, te: b })
            )
            .join("\n"),
        })
      : p.bp_runs === null && cap > 0
      ? i18n.t("industry.blueprint.bpoTip")
      : p.bp_runs !== undefined && p.bp_runs !== null
      ? i18n.t("industry.blueprint.boundRunsTip", { runs: p.bp_runs })
      : i18n.t("industry.blueprint.bindHint");
  return {
    text: `${me}-${te}${mixed}[${hasImg ? i18n.t("industry.blueprint.hasImage") : i18n.t("industry.blueprint.noImage")}]${bpMark}`,
    tip,
    boundCount: cap,
    needCount: need,
    shortBy,
  };
}

export function getStatusDisplay(p: ExtendedPlanRow): StatusDisplay {
  const st = (p.status || "pending").toLowerCase();
  if (st === "pending") {
    const waiting = Number(p.material_waiting || 0);
    if (waiting > 0) {
      return {
        text: i18n.t("industry.status.waitingSubitems", { count: waiting }),
        tip: i18n.t("industry.status.waitingTip"),
        isShort: false,
        isWaiting: true,
      };
    }
    if (p.material_status === "short") {
      return {
        text: i18n.t("industry.status.materialShort"),
        tip: p.material_short_tip || i18n.t("industry.status.materialShortTip"),
        isShort: true,
        isWaiting: false,
      };
    }
  }
  return {
    text: STATUS_LABELS[st] ? i18n.t(STATUS_LABELS[st]) : st,
    tip: "",
    isShort: false,
    isWaiting: false,
  };
}

export function toSimplePlan(p: ExtendedPlanRow): SimplePlanRow {
  return {
    id: p.id,
    product_type_id: p.product_type_id,
    product_name: p.product_name,
    blueprint_name: p.bp_name,
    runs: p.runs,
    parallels: p.parallels,
    category: p.category,
    me: p.me_level ?? p.me ?? 0,
    te: p.te_level ?? p.te ?? 0,
    executor: p.char_name ?? p.character,
    facility: p.facility,
    status: p.status,
  };
}

export function readTablePrefs(): TablePrefs {
  try {
    const raw = window.localStorage.getItem(TABLE_PREF_KEY);
    if (!raw) return { widths: {}, hidden: [] };
    const parsed = JSON.parse(raw) as { widths?: Record<string, number>; hidden?: number[] };
    const widths: Record<number, number> = {};
    if (parsed.widths) {
      for (const [k, v] of Object.entries(parsed.widths)) {
        const idx = Number(k);
        if (Number.isInteger(idx) && Number.isFinite(v) && v >= 24) widths[idx] = v;
      }
    }
    return { widths, hidden: Array.isArray(parsed.hidden) ? parsed.hidden : [] };
  } catch {
    return { widths: {}, hidden: [] };
  }
}

export function buildChildCounts(plans: ExtendedPlanRow[]): ChildCounts {
  const byGroup: Record<number, number> = {};
  let shared = 0;
  for (const p of plans) {
    if (p._synthetic) continue;
    const gid = Number(p.group_id ?? p.group_number ?? 0);
    const lvl = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
    if (gid === -1) {
      shared += 1;
    } else if (gid > 0 && lvl > 0) {
      byGroup[gid] = (byGroup[gid] || 0) + 1;
    }
  }
  return { byGroup, shared };
}

export function buildVisibleRows(
  plans: ExtendedPlanRow[],
  expandedGroups: Set<number>,
  sortCol: number,
  sortAsc: boolean
): ExtendedPlanRow[] {
  const filtered = plans.filter((p) => {
    if (p._synthetic) return true;
    const gid = Number(p.group_id ?? p.group_number ?? 0);
    if (gid === -1) return expandedGroups.has(-1);
    const lvl = Number(p.indent ?? p.child_level ?? p.sub_level ?? 0);
    if (lvl === 0) return true;
    return expandedGroups.has(gid);
  });

  const sortDfsChildren = (
    mothers: ExtendedPlanRow[],
    children: ExtendedPlanRow[],
    cmp?: (a: ExtendedPlanRow, b: ExtendedPlanRow) => number
  ): ExtendedPlanRow[] => {
    if (children.length === 0) return mothers;
    const motherIds = new Set(mothers.map((m) => m.id));
    const childIds = new Set(children.map((c) => c.id));
    const byParent = new Map<number, ExtendedPlanRow[]>();
    const roots: ExtendedPlanRow[] = [];
    for (const ch of children) {
      const pid = Number(ch.parent_id ?? 0);
      if (pid && childIds.has(pid) && pid !== ch.id) {
        const list = byParent.get(pid) ?? [];
        list.push(ch);
        byParent.set(pid, list);
      } else if (pid && motherIds.has(pid)) {
        const list = byParent.get(pid) ?? [];
        list.push(ch);
        byParent.set(pid, list);
      } else {
        roots.push(ch);
      }
    }
    if (cmp) {
      roots.sort(cmp);
      for (const list of byParent.values()) list.sort(cmp);
    }
    const out: ExtendedPlanRow[] = [];
    const visited = new Set<number>();
    const emit = (node: ExtendedPlanRow) => {
      if (visited.has(node.id)) return;
      visited.add(node.id);
      out.push(node);
      for (const sub of byParent.get(node.id) ?? []) emit(sub);
    };
    for (const m of mothers) emit(m);
    for (const r of roots) emit(r);
    for (const ch of children) {
      if (!visited.has(ch.id)) out.push(ch);
    }
    return out;
  };

  const sharedHeader: ExtendedPlanRow[] = [];
  const sharedChildren: ExtendedPlanRow[] = [];
  const groupMap = new Map<number, { mothers: ExtendedPlanRow[]; children: ExtendedPlanRow[] }>();
  const groupOrder: number[] = [];
  const standalone: { idx: number; row: ExtendedPlanRow }[] = [];

  for (let i = 0; i < filtered.length; i += 1) {
    const row = filtered[i];
    const gid = Number(row.group_id ?? row.group_number ?? 0);
    const lvl = Number(row.child_level ?? row.sub_level ?? row.indent ?? 0);
    if (row._synthetic) {
      sharedHeader.push(row);
    } else if (gid === -1) {
      sharedChildren.push(row);
    } else if (gid > 0) {
      let bucket = groupMap.get(gid);
      if (!bucket) {
        bucket = { mothers: [], children: [] };
        groupMap.set(gid, bucket);
        groupOrder.push(gid);
      }
      if (lvl === 0) bucket.mothers.push(row);
      else bucket.children.push(row);
    } else {
      standalone.push({ idx: i, row });
    }
  }

  if (sortCol < 0) {
    const groupFirstIdx = new Map<number, number>();
    for (let i = 0; i < filtered.length; i += 1) {
      const row = filtered[i];
      const gid = Number(row.group_id ?? row.group_number ?? 0);
      if (!row._synthetic && gid > 0 && !groupFirstIdx.has(gid)) {
        groupFirstIdx.set(gid, i);
      }
    }
    const blocks: { idx: number; rows: ExtendedPlanRow[] }[] = [];
    for (const gid of groupOrder) {
      const bucket = groupMap.get(gid)!;
      blocks.push({
        idx: groupFirstIdx.get(gid) ?? 0,
        rows: sortDfsChildren(bucket.mothers, bucket.children),
      });
    }
    for (const s of standalone) {
      blocks.push({ idx: s.idx, rows: [s.row] });
    }
    blocks.sort((a, b) => a.idx - b.idx);
    return [...blocks.flatMap((b) => b.rows), ...sharedHeader, ...sharedChildren];
  }

  const colDef = PLAN_COLUMNS[sortCol];
  if (!colDef || !colDef.sortKey) return filtered;
  const key = colDef.sortKey;
  const dir = sortAsc ? 1 : -1;
  const compareRows = (a: ExtendedPlanRow, b: ExtendedPlanRow) => {
    const va = (a as unknown as Record<string, unknown>)[key];
    const vb = (b as unknown as Record<string, unknown>)[key];
    if (colDef.numeric) {
      const na = Number(va ?? (key === "make_cost" ? -Infinity : 0)) || 0;
      const nb = Number(vb ?? (key === "make_cost" ? -Infinity : 0)) || 0;
      return (na - nb) * dir;
    }
    return String(va ?? "").localeCompare(String(vb ?? ""), "zh-CN") * dir;
  };

  const blocks: { rep: ExtendedPlanRow; rows: ExtendedPlanRow[] }[] = [];
  for (const gid of groupOrder) {
    const bucket = groupMap.get(gid)!;
    bucket.mothers.sort(compareRows);
    const rep = bucket.mothers[0] ?? bucket.children[0];
    if (rep) {
      blocks.push({ rep, rows: sortDfsChildren(bucket.mothers, bucket.children, compareRows) });
    }
  }
  for (const s of standalone) {
    blocks.push({ rep: s.row, rows: [s.row] });
  }

  blocks.sort((a, b) => compareRows(a.rep, b.rep));
  sharedChildren.sort((a, b) => {
    const la = Number(a.child_level ?? a.sub_level ?? 1);
    const lb = Number(b.child_level ?? b.sub_level ?? 1);
    return la !== lb ? la - lb : compareRows(a, b);
  });

  return [...blocks.flatMap((b) => b.rows), ...sharedHeader, ...sharedChildren];
}
