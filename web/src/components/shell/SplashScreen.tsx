/**
 * 莱茵启动仪式 SplashScreen：1:1 复刻 Splash.qml 核心视觉（双轨反向旋转弧 / 六边形框 / 遥测进度 / SKIP [ESC]）。
 */

import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { useShellStore } from "../../stores/useShellStore";

export const SplashScreen: React.FC = () => {
  const splashEnabled = useShellStore((s) => s.rhine.splash_enabled);
  const [visible, setVisible] = useState(splashEnabled);
  const [progress, setProgress] = useState(0);
  const [stageText, setStageText] = useState("INITIALIZING RHINE LAB KERNEL...");

  useEffect(() => {
    if (!splashEnabled) {
      setVisible(false);
      return;
    }
    const stages = [
      { at: 20, text: "MOUNTING DUCKDB / PARQUET ARCHIVE..." },
      { at: 50, text: "SYNCING SQLITE SCHEMAS & CACHE..." },
      { at: 80, text: "ESTABLISHING SSE TELEMETRY LINK..." },
      { at: 100, text: "SYSTEM READY // WELCOME OPERATOR" },
    ];
    const timer = window.setInterval(() => {
      setProgress((p) => {
        const next = Math.min(100, p + 8);
        const hit = [...stages].reverse().find((s) => next >= s.at);
        if (hit) setStageText(hit.text);
        if (next >= 100) {
          window.clearInterval(timer);
          window.setTimeout(() => setVisible(false), 220);
        }
        return next;
      });
    }, 55);

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        window.clearInterval(timer);
        setVisible(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("keydown", onKey);
    };
  }, [splashEnabled]);

  return (
    <AnimatePresence>
      {visible && (
        <motion.div
          initial={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.28 }}
          onClick={() => setVisible(false)}
          className="fixed inset-0 z-[200] flex flex-col items-center justify-center bg-[var(--bg-dark)] text-[var(--text-primary)] select-none cursor-pointer"
        >
          {/* 细网格底纹 */}
          <div
            className="pointer-events-none absolute inset-0 opacity-20"
            style={{
              backgroundImage:
                "linear-gradient(to right, var(--border) 1px, transparent 1px), linear-gradient(to bottom, var(--border) 1px, transparent 1px)",
              backgroundSize: "48px 48px",
            }}
          />
          <div className="relative flex flex-col items-center gap-6 px-8 py-10 border border-[var(--border)] bg-[var(--bg-surface)]/92 rounded-[2px] rhine-frame w-[360px]">
            <div className="w-full flex items-center justify-between text-[10px] font-mono text-[var(--text-secondary)]">
              <span>RHINE LAB // v2.0</span>
              <span className="text-[var(--primary)]">BOOTING</span>
            </div>

            {/* 双轨反向旋转弧 + Logo */}
            <div className="relative w-32 h-32 flex items-center justify-center">
              <svg
                className="absolute inset-0 w-full h-full"
                viewBox="0 0 120 120"
                style={{ animation: "rhine-spin-slow 6s linear infinite" }}
              >
                <circle
                  cx="60"
                  cy="60"
                  r="52"
                  fill="none"
                  stroke="var(--primary)"
                  strokeWidth="1.5"
                  strokeDasharray="60 28 18 20"
                />
              </svg>
              <svg
                className="absolute inset-0 w-full h-full opacity-65"
                viewBox="0 0 120 120"
                style={{ animation: "rhine-spin-rev 9s linear infinite" }}
              >
                <circle
                  cx="60"
                  cy="60"
                  r="42"
                  fill="none"
                  stroke="var(--accent-cyan)"
                  strokeWidth="1"
                  strokeDasharray="36 16"
                />
              </svg>
              <img src="/assets/logo_dark.png" alt="Logo" className="w-14 h-14 object-contain" />
            </div>

            <div className="w-full space-y-2">
              <div className="text-center text-[13px] font-semibold tracking-wider text-[var(--text-bright)]">
                EVE 商人助手
              </div>
              <div className="text-center text-[10px] font-mono text-[var(--text-secondary)] h-4">
                {stageText}
              </div>
              <div className="w-full h-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[1px] overflow-hidden">
                <div
                  className="h-full bg-[var(--primary)] transition-all duration-100"
                  style={{ width: `${progress}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-[10px] font-mono text-[var(--text-secondary)]">
                <span>{progress}%</span>
                <span>SKIP [ESC]</span>
              </div>
            </div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
};
