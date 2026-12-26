/** 研究、拷贝与发明弹窗的私有响应与选项类型。 */
export interface HangarSelectItem {
  id: number;
  name?: string;
  owner_name?: string;
  solar_system_name?: string;
  solar_system_id?: number;
}

export interface ResearchOutcomeOption {
  blueprint_type_id: number;
  name: string;
  base_probability: number;
}

export interface DecryptorCompareRow {
  decryptor_type_id: number | null;
  decryptor_name: string;
  prob_mult: number;
  runs_mod: number;
  me_mod: number;
  te_mod: number;
  success_rate: number;
  base_probability: number;
  runs_per_bpc: number;
  base_runs: number;
  output_me: number;
  output_te: number;
  attempts: number;
  expected_runs: number;
  expected_bpc: number;
  material_cost: number;
  fee: number;
  total_cost: number;
  bpc_unit_cost: number;
  time_per_job: number;
  total_time: number;
  downstream_available: boolean;
  downstream_product_name: string;
  downstream_revenue_per_run: number;
  downstream_mfg_cost_per_run: number;
  expected_net_profit_per_run: number;
  expected_total_profit: number;
  expected_margin_pct: number;
  sci: number;
  recommended: boolean;
}

export interface OwnedBlueprintBrief {
  id: number;
  is_bpo: boolean;
  me_level: number;
  te_level: number;
  runs: number;
  quantity: number;
  hangar_id?: number | null;
}

export interface ResearchPreviewResp {
  ok: boolean;
  activity: string;
  message?: string;
  t1_blueprint_type_id?: number;
  t1_blueprint_name?: string;
  selected_blueprint_type_id?: number;
  selected_blueprint_name?: string;
  outcomes?: ResearchOutcomeOption[];
  solar_system_id?: number;
  facility_name?: string;
  mat_hangar_id?: number | null;
  skill_note?: string;
  time_skills?: Record<string, number>;
  owned_bpos?: OwnedBlueprintBrief[];
  owned_bpcs?: OwnedBlueprintBrief[];
  owned_t1_bpc_runs?: number;
  max_production_limit?: number;
  max_level?: number;
  current_level?: number;
  target_level?: number;
  copies?: number;
  runs_per_copy?: number;
  total_copy_runs?: number;
  material_cost?: number;
  fee?: number;
  total_cost?: number;
  unit_research_cost?: number;
  per_copy_cost?: number;
  time_per_job?: number;
  total_time?: number;
  sci?: number;
  structure_time_mod?: number;
  structure_cost_mult?: number;
  decryptor_comparison?: DecryptorCompareRow[];
}
