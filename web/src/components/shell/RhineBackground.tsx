/**
 * 莱茵背景纹理（horizon / grid / clean）：1:1 复刻 RhineBackground.qml，纯 SVG/CSS 零 Canvas。
 */

import React from "react";
import { useShellStore } from "../../stores/useShellStore";

function arcPath(cx: number, cy: number, r: number, startDeg: number, sweepDeg: number): string {
  const startRad = (startDeg * Math.PI) / 180;
  const endRad = ((startDeg + sweepDeg) * Math.PI) / 180;
  const x1 = cx + r * Math.cos(startRad);
  const y1 = cy + r * Math.sin(startRad);
  const x2 = cx + r * Math.cos(endRad);
  const y2 = cy + r * Math.sin(endRad);
  const largeArc = Math.abs(sweepDeg) > 180 ? 1 : 0;
  const sweepFlag = sweepDeg >= 0 ? 1 : 0;
  return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${r.toFixed(2)} ${r.toFixed(2)} 0 ${largeArc} ${sweepFlag} ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

const HORIZON_LATITUDES = [0.72, 0.77, 0.83, 0.91] as const;
const GRID_COLS = ["A", "B", "C", "D"] as const;
const GRID_ROWS = ["01", "02", "03"] as const;

const OUTER_ARC_PATH = arcPath(100, 100, 84.6, -165, 210);
const INNER_ARC_PATH = arcPath(100, 100, 57.7, 20, 260);

export const RhineBackground: React.FC = () => {
  const bgMode = useShellStore((s) => s.rhine.bg_mode);
  const themeId = useShellStore((s) => s.themeId);

  if (bgMode === "clean") return null;

  const isDark = themeId !== "rhine-lab-light";
  const lineColor = isDark
    ? "color-mix(in srgb, var(--border) 36%, transparent)"
    : "color-mix(in srgb, var(--border) 65%, transparent)";
  const accentSoft = isDark
    ? "color-mix(in srgb, var(--primary) 24%, transparent)"
    : "color-mix(in srgb, var(--primary) 16%, transparent)";
  const accentLine = isDark
    ? "color-mix(in srgb, var(--primary) 42%, transparent)"
    : "color-mix(in srgb, var(--primary) 32%, transparent)";

  if (bgMode === "grid") {
    return (
      <div className="pointer-events-none absolute inset-0 overflow-hidden z-0 select-none">
        {GRID_COLS.map((col, idx) => (
          <div
            key={col}
            className="absolute top-0 bottom-0"
            style={{
              left: `${idx * 25}%`,
              width: "25%",
              borderLeft: idx > 0 ? `1px solid ${lineColor}` : undefined,
            }}
          >
            <span
              className="absolute top-2 left-2.5 font-mono text-[10px] tracking-[0.1em]"
              style={{ color: "color-mix(in srgb, var(--text-secondary) 42%, transparent)" }}
            >
              COL-{col}
            </span>
          </div>
        ))}

        {GRID_ROWS.map((row, idx) => (
          <div
            key={row}
            className="absolute left-0 right-0"
            style={{
              top: `${(idx * 100) / 3}%`,
              height: `${100 / 3}%`,
              borderTop: idx > 0 ? `1px solid ${lineColor}` : undefined,
            }}
          >
            <span
              className="absolute top-2 right-2.5 font-mono text-[10px] tracking-[0.1em]"
              style={{ color: "color-mix(in srgb, var(--text-secondary) 42%, transparent)" }}
            >
              ROW-{row}
            </span>
          </div>
        ))}

        <div
          className="absolute overflow-hidden"
          style={{
            left: "75%",
            top: `${(200 / 3).toFixed(4)}%`,
            width: "25%",
            height: `${(100 / 3).toFixed(4)}%`,
            backgroundColor: isDark
              ? "color-mix(in srgb, var(--primary) 5%, transparent)"
              : "color-mix(in srgb, var(--primary) 4%, transparent)",
            border: `1px solid ${accentLine}`,
          }}
        >
          <svg className="absolute inset-0 w-full h-full" viewBox="0 0 100 100" preserveAspectRatio="none">
            <line x1="0" y1="35" x2="35" y2="0" stroke={accentSoft} strokeWidth="1" vectorEffect="non-scaling-stroke" />
            <line x1="0" y1="75" x2="75" y2="0" stroke={accentSoft} strokeWidth="1" vectorEffect="non-scaling-stroke" />
            <line x1="15" y1="100" x2="100" y2="15" stroke={accentSoft} strokeWidth="1" vectorEffect="non-scaling-stroke" />
            <line x1="55" y1="100" x2="100" y2="55" stroke={accentSoft} strokeWidth="1" vectorEffect="non-scaling-stroke" />
          </svg>
          <div
            className="absolute right-3 bottom-2.5 font-mono text-[10px] tracking-[0.12em]"
            style={{ color: "color-mix(in srgb, var(--primary) 72%, transparent)" }}
          >
            ARCHIVE SHEET // D-03
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      className="pointer-events-none absolute inset-0 overflow-hidden z-0 select-none"
      style={{ containerType: "size" }}
    >
      <div
        className="absolute rounded-full"
        style={{
          width: "72cqmin",
          height: "72cqmin",
          right: "-27.36cqmin",
          bottom: "-31.68cqmin",
          background: isDark
            ? "radial-gradient(circle, color-mix(in srgb, var(--primary) 20%, transparent) 0%, color-mix(in srgb, var(--accent-cyan) 6%, transparent) 48%, transparent 100%)"
            : "radial-gradient(circle, color-mix(in srgb, var(--primary) 14%, transparent) 0%, color-mix(in srgb, var(--accent-cyan) 4%, transparent) 48%, transparent 100%)",
          animation: "rhine-horizon-glow 7.2s ease-in-out infinite",
        }}
      >
        <svg
          className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2"
          style={{ width: "52%", height: "52%" }}
          viewBox="0 0 200 200"
        >
          <path d={OUTER_ARC_PATH} fill="none" stroke={accentLine} strokeWidth="1" vectorEffect="non-scaling-stroke" />
          <path
            d={INNER_ARC_PATH}
            fill="none"
            stroke={lineColor}
            strokeWidth="1"
            strokeDasharray="4 6"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
      </div>

      <div
        className="absolute left-0 right-0 h-[1px]"
        style={{ top: "68%", backgroundColor: accentLine }}
      />

      {HORIZON_LATITUDES.map((lat) => (
        <div
          key={lat}
          className="absolute left-0 right-0 h-[1px]"
          style={{ top: `${(lat * 100).toFixed(2)}%`, backgroundColor: lineColor }}
        />
      ))}

      <svg className="absolute inset-0 w-full h-full" viewBox="0 0 100 100" preserveAspectRatio="none">
        <line x1="72" y1="68" x2="0" y2="100" stroke={lineColor} strokeWidth="1" vectorEffect="non-scaling-stroke" />
        <line x1="72" y1="68" x2="25" y2="100" stroke={lineColor} strokeWidth="1" vectorEffect="non-scaling-stroke" />
        <line x1="72" y1="68" x2="52" y2="100" stroke={lineColor} strokeWidth="1" vectorEffect="non-scaling-stroke" />
        <line x1="72" y1="68" x2="80" y2="100" stroke={lineColor} strokeWidth="1" vectorEffect="non-scaling-stroke" />
        <line x1="72" y1="68" x2="100" y2="92" stroke={lineColor} strokeWidth="1" vectorEffect="non-scaling-stroke" />
      </svg>

      <div className="absolute right-3 top-1/2 -translate-y-1/2 flex flex-col items-end gap-[14px]">
        {Array.from({ length: 12 }, (_, idx) => (
          <div
            key={idx}
            style={{
              width: idx % 3 === 0 ? 14 : 6,
              height: 1,
              backgroundColor: idx % 3 === 0 ? accentLine : lineColor,
            }}
          />
        ))}
      </div>

      <div className="absolute right-[18px] bottom-3 flex items-center gap-2">
        <span className="inline-block w-[6px] h-[6px] opacity-72" style={{ backgroundColor: "var(--primary)" }} />
        <span
          className="font-mono text-[10px] tracking-[0.14em]"
          style={{ color: "color-mix(in srgb, var(--text-secondary) 55%, transparent)" }}
        >
          PANEL 07 · HORIZON // RHINE LAB
        </span>
      </div>
    </div>
  );
};
