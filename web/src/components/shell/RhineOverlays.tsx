/**
 * 莱茵切页转场遮罩（iris / glitch / none，120ms 淡出）与内容区右上角 Toast 通知堆叠（最多 3 条、3.6s 悬停暂停续跑、自动避让右侧 AI 停靠栏）。
 */

import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { useShellStore } from "../../stores/useShellStore";

const TRANSITION_DURATION_MS = 120;

export const RhineTransitionOverlay: React.FC = () => {
  const transition = useShellStore((s) => s.rhine.transition);
  const tick = useShellStore((s) => s.transitionTick);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    if (tick === 0 || transition === "none") return;
    setVisible(true);
    const t = window.setTimeout(() => setVisible(false), TRANSITION_DURATION_MS);
    return () => window.clearTimeout(t);
  }, [tick, transition]);

  if (!visible || transition === "none") return null;

  return (
    <motion.div
      key={tick}
      initial={
        transition === "glitch"
          ? { opacity: 0.55, x: -4 }
          : { opacity: 0.45, scale: 0.99 }
      }
      animate={{ opacity: 0, x: 0, scale: 1 }}
      transition={{ duration: TRANSITION_DURATION_MS / 1000, ease: "easeOut" }}
      className="pointer-events-none absolute inset-0 z-40 overflow-hidden"
      style={{
        background:
          transition === "glitch"
            ? "repeating-linear-gradient(180deg, rgba(34,211,238,0.14) 0px, rgba(34,211,238,0.14) 2px, transparent 2px, transparent 6px)"
            : "radial-gradient(circle at center, transparent 35%, color-mix(in srgb, var(--primary) 16%, transparent) 100%)",
      }}
    >
      <div
        className="h-[2px] w-full"
        style={{ backgroundColor: transition === "glitch" ? "var(--accent-cyan)" : "var(--primary)" }}
      />
    </motion.div>
  );
};

export const RhineToastOverlay: React.FC<{ offsetTop?: number; avoidAiDock?: boolean }> = () => {
  const toasts = useShellStore((s) => s.toasts);
  const dismiss = useShellStore((s) => s.dismissToast);

  return (
    <div
      style={{ bottom: 34, maxWidth: "min(560px, 92vw)" }}
      className="fixed left-1/2 -translate-x-1/2 z-[90] flex flex-col-reverse items-center gap-1.5 pointer-events-none"
    >
      <AnimatePresence>
        {toasts.map((t) => (
          <ToastCard key={t.id} item={t} onDismiss={() => dismiss(t.id)} />
        ))}
      </AnimatePresence>
    </div>
  );
};

const ToastCard: React.FC<{
  item: { id: string; title: string; message: string; level: "info" | "success" | "warning" | "error" };
  onDismiss: () => void;
}> = ({ item, onDismiss }) => {
  const lifetimeMs = item.level === "warning" || item.level === "error" ? 4200 : 2600;
  const [paused, setPaused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const remainingRef = useRef(lifetimeMs);
  const startedAtRef = useRef<number | null>(null);
  const onDismissRef = useRef(onDismiss);
  onDismissRef.current = onDismiss;

  useEffect(() => {
    if (paused) {
      if (startedAtRef.current !== null) {
        const elapsed = performance.now() - startedAtRef.current;
        remainingRef.current = Math.max(0, remainingRef.current - elapsed);
        startedAtRef.current = null;
      }
      return;
    }
    if (remainingRef.current <= 0) {
      onDismissRef.current();
      return;
    }
    startedAtRef.current = performance.now();
    const timer = window.setTimeout(() => {
      remainingRef.current = 0;
      startedAtRef.current = null;
      onDismissRef.current();
    }, remainingRef.current);
    return () => {
      window.clearTimeout(timer);
      if (startedAtRef.current !== null) {
        const elapsed = performance.now() - startedAtRef.current;
        remainingRef.current = Math.max(0, remainingRef.current - elapsed);
        startedAtRef.current = null;
      }
    };
  }, [paused]);

  const accentColor =
    item.level === "success"
      ? "var(--accent-green)"
      : item.level === "warning"
      ? "var(--accent-yellow)"
      : item.level === "error"
      ? "var(--accent-red)"
      : "var(--primary)";

  return (
    <motion.div
      initial={{ opacity: 0, y: 12, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: 8, scale: 0.98 }}
      transition={{ duration: 0.16, ease: "easeOut" }}
      onMouseEnter={() => {
        setHovered(true);
        setPaused(true);
      }}
      onMouseLeave={() => {
        setHovered(false);
        setPaused(false);
      }}
      onClick={onDismiss}
      style={{ borderColor: hovered ? accentColor : "var(--border)" }}
      className="pointer-events-auto relative overflow-hidden bg-[var(--bg-elevated)]/85 border rounded-[2px] pl-3 pr-3 py-1.5 shadow-lg cursor-pointer backdrop-blur-md transition-colors max-w-full"
    >
      <div className="absolute left-0 top-0 bottom-0 w-[3px]" style={{ backgroundColor: accentColor }} />
      <div className="flex items-center gap-2 min-w-0">
        <span
          className="inline-block w-[6px] h-[6px] shrink-0 rounded-full"
          style={{
            backgroundColor: accentColor,
            animation: "rhine-toast-pulse 1.1s ease-in-out infinite",
            animationPlayState: paused ? "paused" : "running",
          }}
        />
        <span
          className="shrink-0 font-semibold text-[var(--text-bright)] whitespace-nowrap"
          style={{ fontSize: "var(--fs-sm)" }}
          title={item.title}
        >
          {item.title}
        </span>
        {item.message && (
          <span
            className="min-w-0 text-[var(--text-primary)] truncate"
            style={{ fontSize: "var(--fs-sm)" }}
            title={item.message}
          >
            {item.message}
          </span>
        )}
      </div>
      <div
        className="absolute left-0 right-0 bottom-0 h-[1.5px] origin-left opacity-80"
        style={{
          backgroundColor: accentColor,
          animation: `rhine-toast-countdown ${lifetimeMs}ms linear forwards`,
          animationPlayState: paused ? "paused" : "running",
        }}
      />
    </motion.div>
  );
};
