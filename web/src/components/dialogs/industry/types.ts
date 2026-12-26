/** 工业制造域弹窗共享的数据类型。 */

export interface IndustryPlanRow {
  id: number;
  product_type_id?: number;
  blueprint_type_id?: number;
  product_name?: string;
  bp_name?: string;
  status?: string;
  category?: string;
  runs?: number;
  parallels?: number;
  me_level?: number;
  te_level?: number;
  me?: number;
  te?: number;
  char_name?: string;
  character?: string;
  facility?: string;
  mat_hub?: string;
  sell_hub?: string;
  mat_hangar_id?: number | null;
  deposit_hangar_id?: number | null;
  solar_system_id?: number | null;
  decryptor_type_id?: number | null;
  success_rate?: number | null;
  research_target_level?: number;
  current_level?: number;
  group_number?: number | null;
  sub_level?: number;
  profit?: number;
  margin?: number;
  margin_pct?: number;
  material_cost?: number;
  iskph?: number;
  calculated_time?: number;
  duration_sec?: number;
  notes?: string;
  activity?: string;
  shortfall_count?: number;
  remaining_sec?: number | null;
  remaining_text?: string;
  materials_ready?: number | boolean;
  output_hangar?: string;
}

export interface ResearchCostResp {
  blueprint_type_id: number;
  solar_system_id?: number | null;
  kind?: string | null;
  cost_per_run?: number;
  research?: Record<string, unknown> | null;
  activities?: Record<
    string,
    {
      base_time_sec?: number;
      estimated_time_sec?: number;
      max_production_limit?: number;
      from_level?: number;
      to_level?: number;
    }
  >;
}
