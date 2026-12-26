/** 蓝图导入审核弹窗的预览/应用响应类型与导入模式归一化。 */

import type { BlueprintImportChangeItem } from "../StorageDialogs";

export interface BpExistingRow {
  id: number;
  runs: number;
  quantity: number;
  notes?: string;
  occupied?: boolean;
}

export interface BpPreviewRow {
  blueprint_type_id: number;
  type_id: number;
  name: string;
  is_bpo: boolean;
  me?: number;
  te?: number;
  me_level: number;
  te_level: number;
  runs: number;
  clip_runs?: number[];
  existing_rows?: BpExistingRow[];
  qty?: number;
  quantity: number;
  existing_id?: number | null;
  existing_qty: number;
  target_qty: number;
  delta: number;
  occupied_count: number;
  pending_occupied_count?: number;
  blocked: boolean;
  selected: boolean;
  checked: boolean;
  diff_status: "new" | "update" | "delete" | "same";
}

export interface BpPreviewResponse {
  hangar_id?: number;
  mode?: string;
  items?: BpPreviewRow[];
  filtered_materials?: number;
  unresolved_count?: number;
  unmatched?: string[];
}

export interface BpApplyResponse {
  ok?: boolean;
  added?: number;
  removed?: number;
  blocked?: number;
  applied?: number;
  changes?: BlueprintImportChangeItem[];
}

export type BpImportMode = "full" | "incremental" | "overwrite";

export function normalizeBpMode(mode: BpImportMode): "full" | "incremental" {
  return mode === "incremental" ? "incremental" : "full";
}
