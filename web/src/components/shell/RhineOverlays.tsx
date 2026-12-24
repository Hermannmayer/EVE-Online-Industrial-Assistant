/**
 * 莱茵切页转场遮罩（iris / glitch / none，120ms 淡出）与内容区右上角 Toast 通知堆叠（最多 3 条、3.6s 悬停暂停续跑、自动避让右侧 AI 停靠栏）。
 */

import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { useShellStore } from "../../stores/useShellStore";

const TRANSITION_DURATION_MS = 120;
const TOAST_LIFETIME_MS = 3600;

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

export const RhineToastOverlay: React.FC<{ offsetTop?: number; avoidAiDock?: boolean }> = ({
  offsetTop = 78,
  avoidAiDock = true,
}) => {
  const toasts = useShellStore((s) => s.toasts);
  const dismiss = useShellStore((s) => s.dismissToast);
  const aiOpen = useShellStore((s) => s.aiOpen);
  const aiWidth = useShellStore((s) => s.aiWidth);

  const rightPx = avoidAiDock && aiOpen ? aiWidth + 16 : 16;

  return (
    <div
      style={{ top: offsetTop, right: rightPx, width: "min(calc(310px * var(--font-scale, 1)), 92vw)" }}
      className="fixed z-[90] flex flex-col gap-2 pointer-events-none transition-[right] duration-150"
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
  const [paused, setPaused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const remainingRef = useRef(TOAST_LIFETIME_MS);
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
      initial={{ opacity: 0, x: 28 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 24 }}
      transition={{ duration: 0.2, ease: "easeOut" }}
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
      className="pointer-events-auto relative overflow-hidden bg-[var(--bg-elevated)]/95 border rounded-[2px] pl-[13px] pr-2.5 py-2 shadow-xl cursor-pointer backdrop-blur-sm transition-colors"
    >
      <div className="absolute left-0 top-0 bottom-0 w-[3px]" style={{ backgroundColor: accentColor }} />
      <div className="flex items-center gap-1.5 min-w-0">
        <span
          className="inline-block w-[6px] h-[6px] shrink-0"
          style={{
            backgroundColor: accentColor,
            animation: "rhine-toast-pulse 1.1s ease-in-out infinite",
            animationPlayState: paused ? "paused" : "running",
          }}
        />
        <span
          className="flex-1 min-w-0 font-semibold text-[var(--text-bright)] truncate"
          style={{ fontSize: "var(--fs-sm)" }}
          title={item.title}
        >
          {item.title}
        </span>
        <span className="shrink-0 font-mono text-[9px] tracking-[0.08em] text-[var(--text-secondary)]">
          RHINE-IO
        </span>
      </div>
      <div
        className="mt-0.5 text-[var(--text-primary)] break-words line-clamp-2"
        style={{ fontSize: "var(--fs-sm)" }}
        title={item.message}
      >
        {item.message}
      </div>
      <div
        className="absolute left-0 right-0 bottom-0 h-[2px] origin-left opacity-85"
        style={{
          backgroundColor: accentColor,
          animation: `rhine-toast-countdown ${TOAST_LIFETIME_MS}ms linear forwards`,
          animationPlayState: paused ? "paused" : "running",
        }}
      />
    </motion.div>
  );
};
