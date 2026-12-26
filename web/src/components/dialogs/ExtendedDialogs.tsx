/**
 * 细粒度业务弹窗统一导出入口，具体实现按弹窗拆分在 extended/ 下。
 */

export { InventionOutcomeDialog, type InventionOutcomeResult } from "./extended/inventionOutcome";
export { InventionOutcomeListDialog, type InventionListRow } from "./extended/inventionOutcomeList";
export { BlueprintImportReviewDialog } from "./extended/blueprintImportReview";
export { StartableFillDialog, type StartableCandidate } from "./extended/startableFill";
export { PlanMaterialsDialog } from "./extended/planMaterials";
export { MarketAdviceDialog } from "./extended/marketAdvice";
export { InitWizardDialog, InitWizardWindow } from "./extended/initWizard";
