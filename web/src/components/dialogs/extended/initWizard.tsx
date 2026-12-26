/** 首次启动初始化向导弹窗与独立工具窗口。 */

import React from "react";
import { RhineButton } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import { closeToolWindow } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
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
  const ctrl = useInitWizardController({ enabled: open });

  const markSkipSession = () => {
    try {
      window.sessionStorage.setItem("eve_init_auto_skipped", "1");
    } catch {
      // ignore
    }
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="数据初始化"
      subtitle="DATA INITIALIZATION WIZARD"
      width={720}
      height={580}
      error={ctrl.error}
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <div className="flex items-center gap-2">
            {ctrl.allDone ? (
              <RhineButton size="compact" variant="primary" onClick={() => onOpenChange(false)}>
                完成并关闭
              </RhineButton>
            ) : (
              <RhineButton
                size="compact"
                variant="primary"
                disabled={ctrl.isRunning}
                onClick={() => void ctrl.runAction({ action: ctrl.doneCount > 0 ? "continue" : "start" })}
              >
                {ctrl.doneCount > 0 ? "继续未完成" : "开始初始化"}
              </RhineButton>
            )}
            {ctrl.failedCount > 0 && !ctrl.isRunning && (
              <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "retry_failed" })}>
                重试全部失败 ({ctrl.failedCount})
              </RhineButton>
            )}
            <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "recheck" })}>
              重新检测
            </RhineButton>
            <RhineButton size="compact" onClick={onOpenChar}>
              人物配置
            </RhineButton>
            <RhineButton size="compact" onClick={onOpenHangar}>
              机库配置
            </RhineButton>
          </div>
          <div className="flex items-center gap-2">
            {ctrl.isRunning && (
              <RhineButton size="compact" variant="danger" onClick={() => void ctrl.runAction({ action: "cancel" })}>
                取消
              </RhineButton>
            )}
            <RhineButton
              size="compact"
              variant={ctrl.criticalDone && !ctrl.allDone ? "primary" : "default"}
              onClick={markSkipSession}
            >
              {ctrl.criticalDone && !ctrl.allDone ? "后台继续并进入" : "后台运行"}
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
      title="数据初始化"
      subtitle="DATA INITIALIZATION WIZARD"
      defaultOnTop
      onRefresh={() => void ctrl.runAction({ action: "recheck" })}
      statusText={ctrl.error || ctrl.etaText}
      footerActions={
        <div className="flex items-center gap-2">
          {!ctrl.allDone && (
            <RhineButton
              size="compact"
              variant="primary"
              disabled={ctrl.isRunning}
              onClick={() => void ctrl.runAction({ action: ctrl.doneCount > 0 ? "continue" : "start" })}
            >
              {ctrl.doneCount > 0 ? "继续未完成" : "开始初始化"}
            </RhineButton>
          )}
          {ctrl.failedCount > 0 && !ctrl.isRunning && (
            <RhineButton size="compact" onClick={() => void ctrl.runAction({ action: "retry_failed" })}>
              重试全部失败 ({ctrl.failedCount})
            </RhineButton>
          )}
          {ctrl.isRunning && (
            <RhineButton size="compact" variant="danger" onClick={() => void ctrl.runAction({ action: "cancel" })}>
              取消
            </RhineButton>
          )}
          <RhineButton size="compact" onClick={() => openDialog("char-settings")}>
            人物配置
          </RhineButton>
          <RhineButton size="compact" onClick={() => openDialog("hangar-settings")}>
            机库配置
          </RhineButton>
          <RhineButton
            size="compact"
            variant={ctrl.criticalDone && !ctrl.allDone ? "primary" : "default"}
            onClick={markSkipSession}
          >
            {ctrl.criticalDone && !ctrl.allDone ? "后台继续并进入" : "后台运行"}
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
