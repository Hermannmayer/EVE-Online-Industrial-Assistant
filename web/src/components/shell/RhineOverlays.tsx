/**
 * 莱茵切页转场遮罩（iris / glitch / none）与右上角 Toast 通知堆叠（最多 3 条、3.6s 悬停暂停）。
 */

import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { useShellStore } from "../../stores/useShellStore";

export const RhineTransitionOverlay: React.FC = () => {
  const transition = useShellStore((s) => s.rhine.transition);
  const tick = useShellStore((s) => s.transitionTick);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    if (tick === 0 || transition === "none") return;
    setVisible(true);
    const t = window.setTimeout(() => setVisible(false), 180);
    return () => window.clearTimeout(t);
  }, [tick, transition]);

  if (!visible || transition === "none") return null;

  return (
    <motion.div
      key={tick}
      initial={{ opacity: 0.45 }}
      animate={{ opacity: 0 }}
      transition={{ duration: 0.18 }}
      className="pointer-events-none absolute inset-0 z-40"
      style={{
        background:
          transition === "glitch"
            ? "linear-gradient(180deg, rgba(34,211,238,0.18) 0%, transparent 14%)"
            : "radial-gradient(circle at center, transparent 40%, rgba(255,107,43,0.12) 100%)",
      }}
    >
      <div
        className="h-[2px] w-full"
        style={{ backgroundColor: transition === "glitch" ? "var(--accent-cyan)" : "var(--primary)" }}
      />
    </motion.div>
  );
};

export const RhineToastOverlay: React.FC = () => {
  const toasts = useShellStore((s) => s.toasts);
  const dismiss = useShellStore((s) => s.dismissToast);

  return (
    <div className="fixed top-[78px] right-4 z-[90] flex flex-col gap-2 w-[300px] pointer-events-none">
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

  useEffect(() => {
    if (paused) return;
    const timer = window.setTimeout(onDismiss, 3600);
    return () => window.clearTimeout(timer);
  }, [paused, onDismiss]);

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
      initial={{ opacity: 0, x: 24 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: 28 }}
      transition={{ duration: 0.18 }}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onClick={onDismiss}
      className="pointer-events-auto relative overflow-hidden bg-[var(--bg-elevated)]/95 border border-[var(--border)] rounded-[2px] px-3 py-2 shadow-xl cursor-pointer backdrop-blur-sm"
    >
      <div className="absolute left-0 top-0 bottom-0 w-[3px]" style={{ backgroundColor: accentColor }} />
      <div className="pl-2 text-[12px] font-semibold text-[var(--text-bright)]">{item.title}</div>
      <div className="pl-2 text-[11px] text-[var(--text-secondary)] mt-0.5 break-words">{item.message}</div>
    </motion.div>
  );
};
