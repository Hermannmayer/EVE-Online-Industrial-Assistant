/** 工业制造域弹窗共享的解码器、活动与状态常量。 */

export const DECRYPTOR_OPTIONS: {
  type_id: number | null;
  name: string;
  prob_mult: number;
  me_mod: number;
  te_mod: number;
  runs_mod: number;
}[] = [
  { type_id: null, name: "不使用解码器", prob_mult: 1.0, me_mod: 0, te_mod: 0, runs_mod: 0 },
  { type_id: 34201, name: "加速装置解码器", prob_mult: 1.2, me_mod: 2, te_mod: 10, runs_mod: 1 },
  { type_id: 34202, name: "获取装置解码器", prob_mult: 1.8, me_mod: -1, te_mod: 4, runs_mod: 4 },
  { type_id: 34203, name: "放大装置解码器", prob_mult: 0.6, me_mod: -2, te_mod: 2, runs_mod: 9 },
  { type_id: 34204, name: "等价装置解码器", prob_mult: 1.5, me_mod: 1, te_mod: -2, runs_mod: 3 },
  { type_id: 34205, name: "处理装置解码器", prob_mult: 1.1, me_mod: 3, te_mod: 6, runs_mod: 0 },
  { type_id: 34206, name: "对称装置解码器", prob_mult: 1.0, me_mod: 1, te_mod: 8, runs_mod: 2 },
  { type_id: 34207, name: "优化的获取装置解码器", prob_mult: 1.9, me_mod: 1, te_mod: -2, runs_mod: 2 },
  { type_id: 34208, name: "优化的放大装置解码器", prob_mult: 0.9, me_mod: 2, te_mod: 0, runs_mod: 7 },
];

export const ACTIVITY_LABELS: Record<string, string> = {
  manufacturing: "制造",
  reaction: "反应",
  copying: "拷贝",
  invention: "发明",
  research_material: "ME 研究",
  research_time: "TE 研究",
  researching_material_efficiency: "ME 研究",
  researching_time_efficiency: "TE 研究",
};

export const RUNNING_STATUSES = new Set(["running", "in_progress"]);
