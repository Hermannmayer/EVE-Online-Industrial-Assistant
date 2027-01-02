/** 首次启动初始化向导弹窗与独立工具窗口。 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import { closeToolWindow } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import { useOnboardingStore } from "../../../stores/useOnboardingStore";
import { StandaloneToolWindowShell } from "../../../pages/windows/StandaloneToolWindowShell";
import { InitWizardBody } from "./InitWizardBody";
import { useInitWizardController } from "./initWizardController";

export const InitWizardDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onOpenChar: () => void;
  onOpenHangar: () => void;
  onTriggerSync: (domain: string) => void;
}> = ({ open, onOpenChange, onOpenChar, onOpenHangar }) => {
  const { t } = useTranslation();
  const ctrl = useInitWizardController({ enabled: open });

  const markSkipSession = () => {
    try {
      window.sessionStorage.setItem("eve_init_auto_skipped", "1");
    } catch {
      // ignore
    }
    onOpenChange(false);
  };

  const closeWizard = () => {
    if (!useOnboardingStore.getState().tourCompleted) {
      useOnboardingStore.getState().reopenChecklist();
    }
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={(o) => {
        if (!o) closeWizard();
        else onOpenChange(o);
      }}
      title={t("dialogs.extended.initWizard.title")}
      subtitle="DATA INITIALIZATION WIZARD"
      width={720}
      height={580}
      error={ctrl.error}
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            {ctrl.allDone ? (
              <RhineButton size="compact" variant="primary" onClick={closeWizard}>
                {t("dialogs.extended.initWizard.completeClose")}
              </RhineButton>
            ) : (
              <RhineButton
                size="compact"
                variant="primary"
                disabled={ctrl.isRunning}
                onClick={() => void ctrl.runAction({ action: ctrl.doneCount > 0 ? "continue" : "start" })}
              >
                {ctrl.doneCount > 0
                  ? t("dialogs.extended.initWizard.continueUnfinished")
                  : t("dialogs.extended.initWizard.startInit")}
              </RhineButton>
            )}
            {ctrl.failedCount > 0 && !ctrl.isRunning && (
              <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "retry_failed" })}>
                {t("dialogs.extended.initWizard.retryFailed", { count: ctrl.failedCount })}
              </RhineButton>
            )}
            <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "recheck" })}>
              {t("dialogs.extended.initWizard.recheck")}
            </RhineButton>
            <RhineButton size="compact" onClick={onOpenChar}>
              {t("dialogs.extended.initWizard.charConfig")}
            </RhineButton>
            <RhineButton size="compact" onClick={onOpenHangar}>
              {t("dialogs.extended.initWizard.hangarConfig")}
            </RhineButton>
          </div>
          <div className="flex items-center gap-2">
            {ctrl.isRunning && (
              <RhineButton size="compact" variant="danger" onClick={() => void ctrl.runAction({ action: "cancel" })}>
                {t("dialogs.extended.initWizard.cancel")}
              </RhineButton>
            )}
            <RhineButton
              size="compact"
              variant={ctrl.criticalDone && !ctrl.allDone ? "primary" : "default"}
              onClick={markSkipSession}
            >
              {ctrl.criticalDone && !ctrl.allDone
                ? t("dialogs.extended.initWizard.backgroundContinue")
                : t("dialogs.extended.initWizard.backgroundRun")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <InitWizardBody ctrl={ctrl} />
    </RhineDialog>
  );
};

export const InitWizardWindow: React.FC = () => {
  const { t } = useTranslation();
  const openDialog = useShellStore((s) => s.openDialog);
  const autoStart = React.useMemo(() => {
    try {
      return new URLSearchParams(window.location.search).get("auto") === "1";
    } catch {
      return false;
    }
  }, []);

  const ctrl = useInitWizardController({
    enabled: true,
    autoStart,
    onAutoDone: () => void closeToolWindow("init-wizard"),
  });

  const markSkipSession = () => {
    try {
      window.sessionStorage.setItem("eve_init_auto_skipped", "1");
    } catch {
      // ignore
    }
    void closeToolWindow("init-wizard");
  };

  return (
    <StandaloneToolWindowShell
      toolKey="init-wizard"
      title={t("dialogs.extended.initWizard.title")}
      subtitle="DATA INITIALIZATION WIZARD"
      defaultOnTop
      onRefresh={() => void ctrl.runAction({ action: "recheck" })}
      statusText={ctrl.error || ctrl.etaText}
      footerActions={
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          {!ctrl.allDone && (
            <RhineButton
              size="compact"
              variant="primary"
              disabled={ctrl.isRunning}
              onClick={() => void ctrl.runAction({ action: ctrl.doneCount > 0 ? "continue" : "start" })}
            >
              {ctrl.doneCount > 0
                ? t("dialogs.extended.initWizard.continueUnfinished")
                : t("dialogs.extended.initWizard.startInit")}
            </RhineButton>
          )}
          {ctrl.failedCount > 0 && !ctrl.isRunning && (
            <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "retry_failed" })}>
              {t("dialogs.extended.initWizard.retryFailed", { count: ctrl.failedCount })}
            </RhineButton>
          )}
          {ctrl.isRunning && (
            <RhineButton size="compact" variant="danger" onClick={() => void ctrl.runAction({ action: "cancel" })}>
              {t("dialogs.extended.initWizard.cancel")}
            </RhineButton>
          )}
          <RhineButton size="compact" onClick={() => openDialog("char-settings")}>
            {t("dialogs.extended.initWizard.charConfig")}
          </RhineButton>
          <RhineButton size="compact" onClick={() => openDialog("hangar-settings")}>
            {t("dialogs.extended.initWizard.hangarConfig")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant={ctrl.criticalDone && !ctrl.allDone ? "primary" : "default"}
            onClick={markSkipSession}
          >
            {ctrl.criticalDone && !ctrl.allDone
              ? t("dialogs.extended.initWizard.backgroundContinue")
              : t("dialogs.extended.initWizard.backgroundRun")}
          </RhineButton>
        </div>
      }
    >
      <div className="flex flex-col h-full p-3 overflow-hidden">
        <InitWizardBody ctrl={ctrl} />
      </div>
    </StandaloneToolWindowShell>
  );
};
