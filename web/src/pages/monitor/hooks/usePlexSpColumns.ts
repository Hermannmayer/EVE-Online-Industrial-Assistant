/** SP 成本阶梯表列定义的记忆化 Hook。 */

import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import type { ColumnDef } from "@tanstack/react-table";
import type { SpCostRow } from "../types/plexSp";
import { buildSpCostColumns } from "../components/plexSp/spCostColumns";

export function usePlexSpColumns(): ColumnDef<SpCostRow, unknown>[] {
  const { t } = useTranslation();
  return useMemo(() => buildSpCostColumns(t), [t]);
}
