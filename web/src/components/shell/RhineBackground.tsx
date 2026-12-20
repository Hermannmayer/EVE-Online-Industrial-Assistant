/**
 * 莱茵背景纹理（horizon / grid / clean）：1:1 复刻 RhineBackground.qml，纯 SVG/CSS 零 Canvas。
 */

import React from "react";
import { useShellStore } from "../../stores/useShellStore";

export const RhineBackground: React.FC = () => {
  const bgMode = useShellStore((s) => s.rhine.bg_mode);
  if (bgMode === "clean") return null;

  if (bgMode === "grid") {
    return (
      <div className="pointer-events-none absolute inset-0 overflow-hidden z-0 opacity-45">
        <div
          className="absolute inset-0"
          style={{
            backgroundImage:
              "linear-gradient(to right, var(--border) 1px, transparent 1px), linear-gradient(to bottom, var(--border) 1px, transparent 1px)",
            backgroundSize: "25% 33.33%",
          }}
        />
        <div className="absolute top-2 left-3 text-[10px] tracking-widest text-[var(--text-secondary)]/50">
          COL-A // ROW-01
        </div>
        <div className="absolute top-2 right-3 text-[10px] tracking-widest text-[var(--text-secondary)]/50">
          COL-D // SECTOR-04
        </div>
        <div
          className="absolute bottom-0 right-0 w-1/4 h-1/3 opacity-25"
          style={{
            backgroundImage:
              "repeating-linear-gradient(-45deg, var(--primary), var(--primary) 1px, transparent 1px, transparent 10px)",
          }}
        />
      </div>
    );
  }

  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden z-0">
      <div
        className="absolute -right-24 -bottom-24 w-[520px] h-[520px] rounded-full opacity-18"
        style={{
          background: "radial-gradient(circle, var(--primary) 0%, transparent 68%)",
          animation: "rhine-pulse-slow 7s ease-in-out infinite",
        }}
      />
      <svg className="absolute right-8 bottom-8 w-72 h-72 opacity-20" viewBox="0 0 200 200">
        <circle cx="100" cy="100" r="88" fill="none" stroke="var(--primary)" strokeWidth="0.6" strokeDasharray="6 4" />
        <circle cx="100" cy="100" r="56" fill="none" stroke="var(--border)" strokeWidth="0.8" />
        <line x1="100" y1="0" x2="100" y2="200" stroke="var(--border)" strokeWidth="0.5" />
        <line x1="0" y1="100" x2="200" y2="100" stroke="var(--border)" strokeWidth="0.5" />
      </svg>
      <div className="absolute bottom-3 left-4 text-[10px] tracking-[0.25em] text-[var(--text-secondary)]/30 font-mono">
        RHINE LAB // INDUSTRIAL TELEMETRY INTERFACE
      </div>
    </div>
  );
};
