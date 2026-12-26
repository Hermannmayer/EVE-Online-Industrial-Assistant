/** 首次启动初始化向导的步骤归一化、状态快照与 SSE 控制逻辑。 */

import React, { useEffect, useState } from "react";
import { apiEventSourceUrl, apiGet, apiSend } from "../../../lib/api";

/* ============================================================================
 * 6. 首次启动初始化向导弹窗 (InitWizardDialog) — 对接 /api/system/init/status & /run
 * ========================================================================== */
interface InitStepStatus {
  key: string;
  name?: string;
  label?: string;
  status: "pending" | "running" | "completed" | "failed" | "skipped" | "cancelled" | string;
  critical?: boolean;
  percent?: number;
  progress?: number;
  message?: string;
  detail?: string;
  ready?: boolean;
  done?: boolean;
}

interface InitStatusResp {
  running?: boolean;
  esi?: { ok?: boolean; detail?: string };
  esi_ok?: boolean;
  network_ok?: boolean;
  net_text?: string;
  steps?: InitStepStatus[];
  completed?: number;
  total?: number;
  percent?: number;
  elapsed_sec?: number;
  eta_sec?: number | null;
}

const DEFAULT_INIT_STEPS: InitStepStatus[] = [
  { key: "schema", name: "数据库结构", status: "pending", critical: true },
  { key: "items", name: "物品数据", status: "pending", critical: true },
  { key: "price_baseline", name: "价格基础数据", status: "pending", critical: false },
  { key: "industry", name: "工业数据", status: "pending", critical: true },
  { key: "implants", name: "植入体数据", status: "pending", critical: false },
  { key: "rigs", name: "结构改装件数据", status: "pending", critical: false },
  { key: "blueprints", name: "蓝图数据", status: "pending", critical: true },
  { key: "sde_core", name: "SDE扩展数据(星系/设施)", status: "pending", critical: true },
  { key: "icons", name: "物品图标", status: "pending", critical: false },
  { key: "sde_data", name: "SDE扩展数据(分类)", status: "pending", critical: true },
];

function formatElapsed(seconds: number): string {
  const sAll = Math.max(0, Math.floor(seconds));
  const m = Math.floor(sAll / 60);
  const s = sAll % 60;
  return m > 0 ? `${m}m${s}s` : `${s}s`;
}

export function stepMeta(status: string): { icon: string; color: string } {
  const norm = status.toLowerCase();
  if (norm === "running") return { icon: "⏳", color: "var(--primary)" };
  if (norm === "completed" || norm === "done" || norm === "ok") return { icon: "✅", color: "var(--accent-green)" };
  if (norm === "failed" || norm === "error") return { icon: "❌", color: "var(--accent-red)" };
  if (norm === "skipped") return { icon: "⏭️", color: "var(--text-secondary)" };
  if (norm === "cancelled") return { icon: "🚫", color: "var(--text-secondary)" };
  return { icon: "⏸️", color: "var(--text-secondary)" };
}

function normalizeInitSteps(raw?: InitStepStatus[]): InitStepStatus[] {
  if (!Array.isArray(raw) || raw.length === 0) return DEFAULT_INIT_STEPS;
  return raw.map((s) => {
    const isReady = Boolean(s.ready ?? s.done);
    const rawStatus = String(s.status || "").toLowerCase();
    const pct =
      typeof s.percent === "number"
        ? s.percent
        : typeof s.progress === "number"
        ? s.progress
        : isReady
        ? 100
        : 0;
    return {
      ...s,
      name: s.name || s.label || s.key,
      ready: isReady,
      percent: pct,
      status: isReady && rawStatus !== "running" ? "completed" : rawStatus || "pending",
    };
  });
}

export function useInitWizardController(opts: {
  enabled: boolean;
  autoStart?: boolean;
  onAutoDone?: () => void;
}) {
  const { enabled, autoStart = false, onAutoDone } = opts;
  const [steps, setSteps] = useState<InitStepStatus[]>(DEFAULT_INIT_STEPS);
  const [esiStatus, setEsiStatus] = useState<{ ok: boolean | null; text: string }>({
    ok: null,
    text: "检测中...",
  });
  const [isRunning, setIsRunning] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [etaSec, setEtaSec] = useState<number | null>(null);
  const [error, setError] = useState("");
  const autoStartedRef = React.useRef(false);
  const autoClosedRef = React.useRef(false);

  const applySnapshot = React.useCallback((res: InitStatusResp) => {
    if (Array.isArray(res.steps) && res.steps.length > 0) {
      setSteps(normalizeInitSteps(res.steps));
    }
    setIsRunning(Boolean(res.running));
    if (typeof res.elapsed_sec === "number") setElapsedSec(res.elapsed_sec);
    setEtaSec(res.eta_sec ?? null);
    const netOk = res.esi_ok ?? res.network_ok ?? res.esi?.ok;
    const netDetail = res.net_text || res.esi?.detail;
    if (typeof netOk === "boolean" && netDetail !== "已跳过探测") {
      setEsiStatus({ ok: netOk, text: netDetail || (netOk ? "ESI 网络正常" : "ESI 连接异常") });
    } else if (netDetail && netDetail !== "已跳过探测") {
      setEsiStatus({ ok: null, text: netDetail });
    }
  }, []);

  const fetchStatus = React.useCallback(
    async (probeEsi = true) => {
      try {
        const res = await apiGet<InitStatusResp>(
          probeEsi ? "/api/system/init/status" : "/api/system/init/status?probe_esi=false"
        );
        applySnapshot(res);
        setError("");
        return res;
      } catch (err) {
        setError(`读取初始化状态失败：${String(err)}`);
        return null;
      }
    },
    [applySnapshot]
  );

  const runAction = React.useCallback(
    async (payload: { action?: string; step?: string; steps?: string[] }) => {
      setError("");
      try {
        const res = await apiSend<InitStatusResp>("POST", "/api/system/init/run", payload);
        if (payload.action === "recheck" && res) {
          applySnapshot(res);
          return;
        }
        if (payload.action === "cancel") setIsRunning(false);
        else if (payload.action !== "skip") setIsRunning(true);
        await fetchStatus(false);
      } catch (err) {
        setError(`操作失败：${String(err)}`);
      }
    },
    [applySnapshot, fetchStatus]
  );

  useEffect(() => {
    if (!enabled) {
      autoStartedRef.current = false;
      autoClosedRef.current = false;
      return;
    }
    let alive = true;
    void fetchStatus(true).then((res) => {
      if (!alive || !res || !autoStart || autoStartedRef.current) return;
      const missing = (res.steps || []).some((s) => !(s.ready ?? s.done));
      if (missing && !res.running) {
        autoStartedRef.current = true;
        void runAction({ action: "start" });
      }
    });

    const es = new EventSource(apiEventSourceUrl("/api/events/stream"));
    const onProgress = (ev: MessageEvent) => {
      try {
        const payload = JSON.parse(ev.data) as InitStatusResp;
        if (alive) applySnapshot(payload);
      } catch {
        // ignore malformed sse frame
      }
    };
    es.addEventListener("init_progress", onProgress as EventListener);

    const fallbackTimer = window.setInterval(() => {
      void fetchStatus(false);
    }, 5000);

    return () => {
      alive = false;
      es.removeEventListener("init_progress", onProgress as EventListener);
      es.close();
      window.clearInterval(fallbackTimer);
    };
  }, [enabled, autoStart, applySnapshot, fetchStatus, runAction]);

  useEffect(() => {
    if (!enabled || !isRunning) return;
    const tick = window.setInterval(() => setElapsedSec((t) => t + 1), 1000);
    return () => window.clearInterval(tick);
  }, [enabled, isRunning]);

  const totalCount = steps.length || 10;
  const doneCount = steps.filter((s) => ["completed", "done", "ok", "skipped"].includes(s.status)).length;
  const failedCount = steps.filter((s) => ["failed", "error", "cancelled"].includes(s.status)).length;
  const criticalDone = steps
    .filter((s) => s.critical !== false)
    .every((s) => ["completed", "done", "ok"].includes(s.status));
  const allDone = doneCount >= totalCount;
  const totalPct = Math.round((doneCount / totalCount) * 100);
  const etaText = allDone
    ? "全部步骤已就绪"
    : etaSec !== null && etaSec > 0
    ? `已用 ${formatElapsed(elapsedSec)} · 预计剩余 ${formatElapsed(etaSec)}`
    : elapsedSec > 0
    ? `已用 ${formatElapsed(elapsedSec)}`
    : `已完成 ${doneCount} / ${totalCount} 步`;

  useEffect(() => {
    if (!enabled || !autoStart || !allDone || isRunning || !onAutoDone || autoClosedRef.current) return;
    autoClosedRef.current = true;
    const timer = window.setTimeout(() => onAutoDone(), 1500);
    return () => window.clearTimeout(timer);
  }, [enabled, autoStart, allDone, isRunning, onAutoDone]);

  return {
    steps,
    esiStatus,
    isRunning,
    error,
    totalCount,
    doneCount,
    failedCount,
    criticalDone,
    allDone,
    totalPct,
    etaText,
    fetchStatus,
    runAction,
  };
}
