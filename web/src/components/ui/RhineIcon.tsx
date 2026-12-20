/**
 * 复用 ui_qml/assets/icons/*.svg 的 Phosphor 单色矢量图标组件（支持 currentColor 染色）。
 */

import React from "react";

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
