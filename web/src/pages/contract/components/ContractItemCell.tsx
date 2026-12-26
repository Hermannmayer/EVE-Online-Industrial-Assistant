/**
 * 合同主表「物品」列单元格：图标组与主名称。
 */

import React from "react";
import { contentCellText } from "../types";

export const ContractItemCell: React.FC<{ row: Record<string, unknown> }> = ({ row }) => {
  const text = contentCellText(row);
  const icons = Array.isArray(row.icon_urls)
    ? (row.icon_urls as string[])
    : Array.isArray(row.icon_type_ids)
    ? (row.icon_type_ids as number[]).map((t) => `/api/icons/${t}.png`)
    : [];

  return (
    <div className="flex items-center gap-1 min-w-0">
      {icons.slice(0, 3).map((src, idx) => (
        <img
          key={`${src}-${idx}`}
          src={src}
          alt=""
          width={18}
          height={18}
          loading="lazy"
          className="w-[18px] h-[18px] object-contain shrink-0"
          onError={(e) => {
            (e.currentTarget as HTMLImageElement).style.display = "none";
          }}
        />
      ))}
      <span className="truncate">{text}</span>
    </div>
  );
};
