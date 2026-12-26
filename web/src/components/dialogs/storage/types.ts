/**
 * 仓库管理域对话框共享的类型定义与机库显示标签工具。
 */

export interface HangarOption {
  id: number;
  name: string;
  solar_system_id?: number | null;
  display_label?: string;
  label?: string;
}

export function getHangarDisplayLabel(h: HangarOption): string {
  return h.display_label || h.label || h.name;
}

export interface ImportChangeItem {
  name: string;
  qty_before: number;
  qty_after: number;
  qty_delta: number;
  cost_before: number;
  cost_after: number;
}

export interface BlueprintImportChangeItem {
  name: string;
  attr?: string;
  is_bpo?: boolean;
  me_level?: number;
  te_level?: number;
  qty_before: number;
  qty_after: number;
  qty_delta: number;
  action?: "new" | "update" | "delete" | "same";
}

export interface HangarPickItem {
  id: number;
  type_id: number;
  name: string;
  quantity: number;
  cost_price: number;
  source_hangar_id: number;
}

export interface PreviewRow {
  type_id: number;
  name: string;
  en_name?: string;
  import_qty: number;
  old_qty: number;
  new_qty: number;
  delta: number;
  cost_price: number;
  action: "new" | "update" | "same" | "missing";
  checked: boolean;
  missing?: boolean;
  unmatched?: boolean;
  merged_note?: string;
  source_hangar_id?: number;
  source_hangar_label?: string;
}

export interface ImportReviewDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  hangars: HangarOption[];
  defaultHangarId: number | null;
  initialMode?: "full" | "incremental";
  autoReadClipboard?: boolean;
  onApplied: () => void;
}

export type BlueprintPlanActivity =
  | "manufacturing"
  | "copying"
  | "invention"
  | "research_material"
  | "research_time";
