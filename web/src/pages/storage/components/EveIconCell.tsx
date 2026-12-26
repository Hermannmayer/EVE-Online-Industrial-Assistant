/**
 * EVE 物品图标单元格：按 typeId 加载图标，缺失或加载失败时显示等尺寸占位。
 */

import React, { useEffect, useState } from "react";

export const EveIconCell: React.FC<{ typeId: number | null | undefined; size: number }> = ({ typeId, size }) => {
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
  }, [typeId]);
  if (!typeId || typeId <= 0 || failed) {
    return <span className="inline-block" style={{ width: size, height: size }} />;
  }
  return (
    <img
      src={`/api/icons/${typeId}.png`}
      alt=""
      width={size}
      height={size}
      loading="lazy"
      onError={() => setFailed(true)}
      className="object-contain block mx-auto select-none"
      style={{ width: size, height: size }}
    />
  );
};
