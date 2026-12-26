/** 母项递归拆解弹窗的预览、应用响应类型与排序键。 */
export interface DecomposePreviewItem {
  product_type_id: number;
  name?: string;
  group_number?: number;
  sub_level?: number;
  demand?: number;
  runs?: number;
  parallels?: number;
  me_level?: number;
  te_level?: number;
  profit?: number | null;
  duration_sec?: number | null;
  market_unit_price?: number | null;
  self_unit_cost?: number | null;
  save_amount?: number | null;
  activity?: string;
}

export interface DecomposePreviewResp {
  plan_id: number;
  group_number?: number;
  is_empty?: boolean;
  items?: DecomposePreviewItem[];
  count?: number;
}

export interface DecomposeApplyResp {
  ok?: boolean;
  plan_id?: number;
  group_number?: number;
  created?: number;
  updated?: number;
  deleted?: number;
  removed?: number;
}

export type DecomposeSortKey =
  | "sub_level"
  | "name"
  | "demand"
  | "runs"
  | "me_level"
  | "duration_sec"
  | "save_amount"
  | "profit";
