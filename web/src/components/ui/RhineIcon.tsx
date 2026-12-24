/**
 * 复用 ui_qml/assets/icons/*.svg 的 Phosphor 单色矢量图标组件（支持 currentColor 染色）。
 */

import React, { useEffect, useState } from "react";

interface RhineIconProps {
  name: string;
  size?: number;
  className?: string;
  color?: string;
}

export const RhineIcon: React.FC<RhineIconProps> = ({ name, size = 16, className = "", color }) => {
  const url = `/assets/icons/${name}.svg`;
  return (
    <span
      aria-hidden="true"
      className={`inline-block shrink-0 ${className}`}
      style={{
        width: size,
        height: size,
        backgroundColor: color ?? "currentColor",
        WebkitMaskImage: `url(${url})`,
        WebkitMaskRepeat: "no-repeat",
        WebkitMaskPosition: "center",
        WebkitMaskSize: "contain",
        maskImage: `url(${url})`,
        maskRepeat: "no-repeat",
        maskPosition: "center",
        maskSize: "contain",
      }}
    />
  );
};

interface ItemIconProps {
  typeId?: number | null;
  url?: string | null;
  size?: number;
  className?: string;
}

export const ItemIcon: React.FC<ItemIconProps> = ({ typeId, url, size = 24, className = "" }) => {
  const src = url || (typeId ? `/api/icons/${typeId}.png` : "");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  if (!src || failed) {
    return (
      <span
        aria-hidden="true"
        className={`inline-flex items-center justify-center shrink-0 rounded-[2px] border border-[var(--border)]/60 bg-[var(--bg-surface-light)]/80 ${className}`}
        style={{ width: size, height: size }}
      >
        <span
          className="inline-block rounded-[1px] bg-[var(--primary)]/25"
          style={{ width: Math.max(4, Math.round(size * 0.36)), height: Math.max(4, Math.round(size * 0.36)) }}
        />
      </span>
    );
  }

  return (
    <img
      src={src}
      alt=""
      width={size}
      height={size}
      draggable={false}
      loading="lazy"
      onError={() => setFailed(true)}
      className={`inline-block shrink-0 object-contain select-none ${className}`}
      style={{ width: size, height: size }}
    />
  );
};
