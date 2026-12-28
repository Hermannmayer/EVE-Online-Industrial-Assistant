/**
 * 莱茵生命启动仪式 SplashScreen：1:1 对齐 ui_qml/qml/shell/Splash.qml 并对接真实 GET /api/system/startup-checks。
 */

import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { useShellStore } from "../../stores/useShellStore";
import { isDesktopEnv, openToolWindow } from "../../lib/desktop";
import { apiFetch } from "../../lib/api";
import { RhineIcon } from "../ui/RhineIcon";

interface RawStartupStep {
  key?: string;
  name?: string;
  state?: string;
  ready?: boolean;
  detail?: string;
}

interface StartupStep {
  key: string;
  name: string;
  state: "checking" | "ready" | "missing";
  detail?: string;
}

interface StartupChecksPayload {
  progress?: number;
  stage?: string;
  message?: string;
  steps?: RawStartupStep[];
}

const REQUEST_TIMEOUT_MS = 4500;
const POLL_INTERVAL_MS = 400;
const MAX_POLL_ATTEMPTS = 8;
const EXIT_HOLD_MS = 350;

function normalizeStep(raw: RawStartupStep, idx: number, t: TFunction): StartupStep {
  let state: StartupStep["state"] = "checking";
  if (raw.state === "ready" || raw.ready === true) state = "ready";
  else if (raw.state === "missing" || raw.ready === false) state = "missing";
  return {
    key: String(raw.key || `step_${idx}`),
    name: String(raw.name || raw.key || t("splash.stepFallback", { index: idx + 1 })),
    state,
    detail: typeof raw.detail === "string" && raw.detail ? raw.detail : undefined,
  };
}

function computeProgress(payload: StartupChecksPayload, steps: StartupStep[]): number {
  if (typeof payload.progress === "number" && Number.isFinite(payload.progress)) {
    return Math.max(0, Math.min(100, Math.round(payload.progress)));
  }
  if (steps.length === 0) return 100;
  const done = steps.filter((s) => s.state !== "checking").length;
  return Math.round((done / steps.length) * 100);
}

function stepStateText(state: StartupStep["state"], t: TFunction): string {
  if (state === "ready") return t("splash.stateReady");
  if (state === "missing") return t("splash.stateMissing");
  return t("splash.stateChecking");
}

export const SplashScreen: React.FC = () => {
  const { t } = useTranslation();
  const initialized = useShellStore((s) => s.initialized);
  const splashEnabled = useShellStore((s) => s.rhine.splash_enabled);
  const setSplashVisible = useShellStore((s) => s.setSplashVisible);
  const openDialog = useShellStore((s) => s.openDialog);

  const [dismissed, setDismissed] = useState(false);
  const [progress, setProgress] = useState(0);
  const [stageText, setStageText] = useState(t("splash.initKernel"));
  const [messageText, setMessageText] = useState("");
  const [steps, setSteps] = useState<StartupStep[]>([]);
  const [typeLen, setTypeLen] = useState(0);

  const closedRef = useRef(false);
  const exitTimerRef = useRef<number | null>(null);
  const pollTimerRef = useRef<number | null>(null);

  const visible = !dismissed && (!initialized || splashEnabled);
  const fullTelemetry =
    progress >= 100 ? "SYSTEM ONLINE // ACCESS GRANTED" : "INITIALIZING INDUSTRIAL KERNEL...";

  const dismissNow = () => {
    if (closedRef.current) return;
    closedRef.current = true;
    if (exitTimerRef.current !== null) {
      window.clearTimeout(exitTimerRef.current);
      exitTimerRef.current = null;
    }
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
    setDismissed(true);
  };

  useEffect(() => {
    setSplashVisible(visible);
    return () => setSplashVisible(false);
  }, [visible, setSplashVisible]);

  useEffect(() => {
    if (!visible) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      setTypeLen((prev) => (prev < fullTelemetry.length ? prev + 1 : prev));
    }, 36);
    return () => window.clearInterval(timer);
  }, [visible, fullTelemetry]);

  useEffect(() => {
    setTypeLen((prev) => Math.min(prev, fullTelemetry.length));
  }, [fullTelemetry]);

  useEffect(() => {
    if (!initialized) return;
    if (!splashEnabled) {
      setDismissed(true);
      return;
    }
    if (dismissed) return;

    closedRef.current = false;
    let activeController: AbortController | null = null;
    let attempts = 0;

    const scheduleExit = (needsWizard = false) => {
      if (closedRef.current || exitTimerRef.current !== null) return;
      exitTimerRef.current = window.setTimeout(() => {
        if (!closedRef.current) {
          closedRef.current = true;
          setDismissed(true);
          let skippedThisSession = false;
          try {
            skippedThisSession = window.sessionStorage.getItem("eve_init_auto_skipped") === "1";
          } catch {
            skippedThisSession = false;
          }
          if (needsWizard && !skippedThisSession) {
            if (isDesktopEnv()) {
              void openToolWindow(
                "init-wizard",
                "/window/init-wizard?auto=1",
                t("splash.dataInit"),
                720,
                580,
                true
              );
            } else {
              openDialog("init-wizard");
            }
          }
        }
      }, EXIT_HOLD_MS);
    };

    const runCheck = async () => {
      if (closedRef.current) return;
      attempts += 1;
      const controller = new AbortController();
      activeController = controller;
      const timeoutId = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

      try {
        const [resp, initResp] = await Promise.all([
          apiFetch("/api/system/startup-checks", {
            headers: { Accept: "application/json" },
            signal: controller.signal,
          }),
          apiFetch("/api/system/init/status?probe_esi=false", {
            headers: { Accept: "application/json" },
            signal: controller.signal,
          }).catch(() => null),
        ]);
        window.clearTimeout(timeoutId);
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = (await resp.json()) as StartupChecksPayload;
        let missingCount = 0;
        if (initResp && initResp.ok) {
          try {
            const initData = (await initResp.json()) as {
              missing_count?: number;
              critical_done?: boolean;
            };
            missingCount =
              typeof initData.missing_count === "number"
                ? initData.missing_count
                : initData.critical_done === false
                ? 1
                : 0;
          } catch {
            missingCount = 0;
          }
        }
        const needsWizard = missingCount > 0;
        if (closedRef.current) return;

        const nextSteps = Array.isArray(data.steps)
          ? data.steps.map((item, idx) => normalizeStep(item, idx, t))
          : [];
        const hasPending = nextSteps.some((s) => s.state === "checking");
        const pct = computeProgress(data, nextSteps);

        setSteps(nextSteps);
        setProgress(hasPending ? Math.min(99, pct) : pct);
        if (typeof data.stage === "string" && data.stage.trim()) {
          setStageText(data.stage.trim());
        } else {
          setStageText(
            hasPending
              ? t("splash.checkingModules")
              : needsWizard
              ? t("splash.missingWizard", { count: missingCount })
              : t("splash.checksDone")
          );
        }
        if (typeof data.message === "string") {
          setMessageText(data.message);
        } else if (nextSteps.length > 0 && !hasPending) {
          const readyCount = nextSteps.filter((s) => s.state === "ready").length;
          const missingStepCount = nextSteps.filter((s) => s.state === "missing").length;
          setMessageText(
            missingStepCount > 0
              ? t("splash.readySome", { ready: readyCount, missing: missingStepCount })
              : t("splash.allReady", { ready: readyCount })
          );
        }

        if (hasPending && attempts < MAX_POLL_ATTEMPTS) {
          pollTimerRef.current = window.setTimeout(() => void runCheck(), POLL_INTERVAL_MS);
        } else {
          setProgress(100);
          scheduleExit(needsWizard);
        }
      } catch {
        window.clearTimeout(timeoutId);
        if (closedRef.current) return;
        setProgress(100);
        setStageText(t("splash.unavailable"));
        setMessageText(t("splash.checkLater"));
        scheduleExit(false);
      } finally {
        if (activeController === controller) activeController = null;
      }
    };

    void runCheck();

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") dismissNow();
    };
    window.addEventListener("keydown", onKey);

    return () => {
      closedRef.current = true;
      activeController?.abort();
      if (exitTimerRef.current !== null) {
        window.clearTimeout(exitTimerRef.current);
        exitTimerRef.current = null;
      }
      if (pollTimerRef.current !== null) {
        window.clearTimeout(pollTimerRef.current);
        pollTimerRef.current = null;
      }
      window.removeEventListener("keydown", onKey);
    };
  }, [initialized, splashEnabled, dismissed]);

  const discRadius = 107;
  const innerRingR = discRadius * 0.78;

  return (
    <AnimatePresence>
      {visible && (
        <motion.div
          initial={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.28, ease: "easeOut" }}
          className="fixed inset-0 z-[200] flex items-center justify-center bg-[var(--bg-dark)]/92 backdrop-blur-[2px] text-[var(--text-primary)] select-none"
        >
          <div
            className="relative w-[360px] max-w-[94vw] h-[470px] rounded-[4px] bg-[var(--bg-surface)] overflow-hidden border"
            style={{ borderColor: "color-mix(in srgb, var(--primary) 55%, transparent)" }}
          >
            {/* 4×5 网格底纹 */}
            <div className="pointer-events-none absolute inset-0 opacity-25">
              {[1, 2, 3, 4].map((i) => (
                <span
                  key={`v_${i}`}
                  className="absolute top-0 bottom-0 w-[1px] bg-[var(--border)]"
                  style={{ left: `${(i / 5) * 100}%` }}
                />
              ))}
              {[1, 2, 3, 4, 5].map((i) => (
                <span
                  key={`h_${i}`}
                  className="absolute left-0 right-0 h-[1px] bg-[var(--border)]"
                  style={{ top: `${(i / 6) * 100}%` }}
                />
              ))}
            </div>

            {/* 顶部 28px 遥测栏 */}
            <div
              className="relative h-[28px] px-3 flex items-center justify-between border-b"
              style={{
                backgroundColor: "color-mix(in srgb, var(--bg-dark) 72%, transparent)",
                borderBottomColor: "color-mix(in srgb, var(--primary) 45%, transparent)",
              }}
            >
              <div className="flex items-center gap-1.5">
                <span className="inline-block w-[6px] h-[6px] bg-[var(--primary)]" />
                <span className="font-mono text-[9px] tracking-[0.11em] text-[var(--text-secondary)]">
                  PANEL 01 · INDUSTRIAL TERMINAL
                </span>
              </div>
              <span className="font-mono text-[9px] font-bold tracking-[0.12em] text-[var(--primary)]">
                RHINE LAB
              </span>
            </div>

            {/* 四角 10×2 L 准星 */}
            <div className="pointer-events-none absolute inset-[6px]">
              <span className="absolute left-0 top-0 w-[10px] h-[2px] bg-[var(--primary)]" />
              <span className="absolute left-0 top-0 w-[2px] h-[10px] bg-[var(--primary)]" />
              <span className="absolute right-0 top-0 w-[10px] h-[2px] bg-[var(--primary)]" />
              <span className="absolute right-0 top-0 w-[2px] h-[10px] bg-[var(--primary)]" />
              <span className="absolute left-0 bottom-0 w-[10px] h-[2px] bg-[var(--primary)]" />
              <span className="absolute left-0 bottom-0 w-[2px] h-[10px] bg-[var(--primary)]" />
              <span className="absolute right-0 bottom-0 w-[10px] h-[2px] bg-[var(--primary)]" />
              <span className="absolute right-0 bottom-0 w-[2px] h-[10px] bg-[var(--primary)]" />
            </div>

            {/* 主体内容 */}
            <div className="relative z-10 flex flex-col items-center pt-2 gap-1.5 px-4">
              {/* 222×222 径向渐变圆盘 + 双轨准星 + 内六边形 + 旋转主弧 */}
              <div className="relative w-[222px] h-[222px] flex items-center justify-center shrink-0">
                <div
                  className="absolute inset-[4px] rounded-full border"
                  style={{
                    borderColor: "color-mix(in srgb, var(--primary) 35%, transparent)",
                    background:
                      "radial-gradient(circle at center, var(--bg-surface-light) 0%, var(--bg-dark) 75%, var(--bg-surface) 100%)",
                  }}
                />

                {/* 反向青色虚线准星弧 */}
                <svg
                  viewBox="0 0 222 222"
                  className="absolute inset-0 w-full h-full pointer-events-none"
                  style={{ animation: "rhine-spin-rev 6.5s linear infinite" }}
                >
                  <path
                    d="M 32.1 55.8 A 96.3 96.3 0 1 1 86.1 204.0"
                    fill="none"
                    stroke="var(--accent-cyan)"
                    strokeWidth="1.5"
                    strokeDasharray="6 5"
                    strokeOpacity="0.92"
                  />
                </svg>

                {/* 内圈基准环 */}
                <div
                  className="absolute rounded-full border-2 border-[var(--bg-surface-light)] pointer-events-none"
                  style={{ width: innerRingR * 2, height: innerRingR * 2 }}
                />

                {/* 内六边形几何框 */}
                <svg
                  viewBox="0 0 126 126"
                  className="absolute w-[126px] h-[126px] pointer-events-none"
                >
                  <polygon
                    points="121,63 92,113 34,113 5,63 34,13 92,13"
                    fill="none"
                    stroke="var(--primary)"
                    strokeOpacity="0.55"
                    strokeWidth="1.2"
                  />
                </svg>

                {/* 旋转主弧 */}
                <svg
                  viewBox="0 0 222 222"
                  className="absolute inset-0 w-full h-full pointer-events-none"
                  style={{ animation: "rhine-spin-slow 2.16s linear infinite" }}
                >
                  <circle
                    cx="111"
                    cy="111"
                    r={innerRingR}
                    fill="none"
                    stroke="var(--primary)"
                    strokeWidth="4"
                    strokeLinecap="butt"
                    pathLength="360"
                    strokeDasharray="120 240"
                  />
                </svg>

                {/* 中央百分比与遥测标签 */}
                <div className="relative flex flex-col items-center justify-center gap-0.5">
                  <span
                    className="font-mono font-bold leading-none text-[var(--text-bright)] tabular-nums"
                    style={{ fontSize: "calc(36px * var(--font-scale, 1))" }}
                  >
                    {progress}%
                  </span>
                  <span className="font-mono text-[9px] tracking-[0.14em] text-[var(--primary)]">
                    SYNC // ACTIVE
                  </span>
                </div>
              </div>

              {/* 打字机英文遥测副标题 */}
              <div className="font-mono text-[9px] tracking-[0.1em] text-[var(--accent-cyan)] h-[14px]">
                {fullTelemetry.slice(0, typeLen)}
                {typeLen < fullTelemetry.length ? "_" : ""}
              </div>

              {/* 中文阶段文案 */}
              <div
                className="text-[var(--text-secondary)] truncate max-w-full text-center"
                style={{ fontSize: "var(--fs-sm)" }}
                title={stageText}
              >
                {stageText}
              </div>

              {/* 248×3 实心进度条 */}
              <div className="w-[248px] h-[3px] rounded-[1px] bg-[var(--bg-surface-light)] overflow-hidden mt-0.5">
                <div
                  className="h-full bg-[var(--primary)] transition-all duration-200"
                  style={{ width: `${Math.max(0, Math.min(100, progress))}%` }}
                />
              </div>

              {/* 2 列网格真实启动步骤 */}
              <div className="w-full max-w-[300px] mt-2 grid grid-cols-2 gap-x-4 gap-y-1 min-h-[84px]">
                {steps.map((step) => {
                  const iconName =
                    step.state === "ready"
                      ? "check"
                      : step.state === "missing"
                      ? "x"
                      : "circle";
                  const iconColor =
                    step.state === "ready"
                      ? "var(--accent-green)"
                      : step.state === "missing"
                      ? "var(--accent-red)"
                      : "var(--primary)";
                  return (
                    <div
                      key={step.key}
                      title={step.detail || `${step.name}: ${stepStateText(step.state, t)}`}
                      className="flex items-center gap-2 min-w-0"
                    >
                      <RhineIcon name={iconName} size={14} color={iconColor} />
                      <span
                        className="text-[var(--text-primary)] truncate"
                        style={{ fontSize: "var(--fs-sm)" }}
                        title={step.name}
                      >
                        {step.name}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* 底部提示行 */}
            <div
              className="absolute bottom-[14px] left-12 right-24 text-center text-[var(--text-secondary)] truncate"
              style={{ fontSize: "var(--fs-xs)" }}
              title={messageText}
            >
              {messageText}
            </div>

            {/* 右下角 SKIP [ESC] 跳过按钮 */}
            <button
              type="button"
              onClick={dismissNow}
              className="absolute right-[12px] bottom-[10px] px-1.5 h-[18px] rounded-[2px] border border-[var(--border)] hover:border-[var(--primary)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--primary)] font-mono text-[8px] tracking-[0.08em] cursor-pointer transition-colors"
            >
              SKIP [ESC]
            </button>

            {/* 入场微脉冲遮罩 */}
            <motion.div
              initial={{ opacity: 0.14 }}
              animate={{ opacity: 0 }}
              transition={{ duration: 0.25, ease: "easeOut" }}
              className="pointer-events-none absolute inset-0 bg-[var(--primary)]"
            />
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
