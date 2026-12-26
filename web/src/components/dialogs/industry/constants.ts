/** 工业制造域弹窗共享的解码器、活动与状态常量。 */

import i18n from "../../../i18n";

export const DECRYPTOR_OPTIONS: {
  type_id: number | null;
  name: string;
  prob_mult: number;
  me_mod: number;
  te_mod: number;
  runs_mod: number;
}[] = [
  {
    type_id: null,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.none");
    },
    prob_mult: 1.0,
    me_mod: 0,
    te_mod: 0,
    runs_mod: 0,
  },
  {
    type_id: 34201,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.accelerant");
    },
    prob_mult: 1.2,
    me_mod: 2,
    te_mod: 10,
    runs_mod: 1,
  },
  {
    type_id: 34202,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.attainment");
    },
    prob_mult: 1.8,
    me_mod: -1,
    te_mod: 4,
    runs_mod: 4,
  },
  {
    type_id: 34203,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.augmentation");
    },
    prob_mult: 0.6,
    me_mod: -2,
    te_mod: 2,
    runs_mod: 9,
  },
  {
    type_id: 34204,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.parity");
    },
    prob_mult: 1.5,
    me_mod: 1,
    te_mod: -2,
    runs_mod: 3,
  },
  {
    type_id: 34205,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.process");
    },
    prob_mult: 1.1,
    me_mod: 3,
    te_mod: 6,
    runs_mod: 0,
  },
  {
    type_id: 34206,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.symmetry");
    },
    prob_mult: 1.0,
    me_mod: 1,
    te_mod: 8,
    runs_mod: 2,
  },
  {
    type_id: 34207,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.optimizedAttainment");
    },
    prob_mult: 1.9,
    me_mod: 1,
    te_mod: -2,
    runs_mod: 2,
  },
  {
    type_id: 34208,
    get name() {
      return i18n.t("dialogs.industry.constants.decryptor.optimizedAugmentation");
    },
    prob_mult: 0.9,
    me_mod: 2,
    te_mod: 0,
    runs_mod: 7,
  },
];

export const ACTIVITY_LABELS: Record<string, string> = {
  get manufacturing() {
    return i18n.t("dialogs.industry.constants.activity.manufacturing");
  },
  get reaction() {
    return i18n.t("dialogs.industry.constants.activity.reaction");
  },
  get copying() {
    return i18n.t("dialogs.industry.constants.activity.copying");
  },
  get invention() {
    return i18n.t("dialogs.industry.constants.activity.invention");
  },
  get research_material() {
    return i18n.t("dialogs.industry.constants.activity.researchMaterial");
  },
  get research_time() {
    return i18n.t("dialogs.industry.constants.activity.researchTime");
  },
  get researching_material_efficiency() {
    return i18n.t("dialogs.industry.constants.activity.researchMaterial");
  },
  get researching_time_efficiency() {
    return i18n.t("dialogs.industry.constants.activity.researchTime");
  },
};

export const RUNNING_STATUSES = new Set(["running", "in_progress"]);
