/** 单计划材料缺口明细弹窗。 */

import React, { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, fmtIsk, fmtNum } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { RhineButton } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import type { SimplePlanRow } from "../AdvancedDialogs";

/* ============================================================================
 * 4. 单计划材料缺口弹窗 (PlanMaterialsDialog)
 * ========================================================================== */
interface PlanMatItem {
  type_id: number;
  name?: string;
  zh_name?: string;
  required: number;
  stock: number;
  missing: number;
  unit_price: number;
}

export const PlanMaterialsDialog: React.FC<{
  open: boolean;
  plan: SimplePlanRow | null;
  onOpenChange: (o: boolean) => void;
  onCopied: () => void;
}> = ({ open, plan, onOpenChange, onCopied }) => {
  const { t } = useTranslation();
  const [loading, setLoading] = useState(false);
  const [items, setItems] = useState<PlanMatItem[]>([]);

  useEffect(() => {
    if (!open || !plan?.product_type_id) return;
    let cancelled = false;
    setLoading(true);
    Promise.all([
      apiGet<{ bom_materials?: { type_id: number; name?: string; zh_name?: string; quantity?: number; qty?: number; sell_price?: number; jita_sell?: number }[] }>(
        `/api/query/item/${plan.product_type_id}`
      ),
      apiGet<{ items?: { type_id: number; quantity: number }[] }>("/api/inventory/items?limit=2000").catch(() => ({ items: [] })),
    ])
      .then(([itemRes, invRes]) => {
        if (cancelled) return;
        const stockMap = new Map<number, number>();
        for (const it of invRes.items ?? []) {
          stockMap.set(it.type_id, (stockMap.get(it.type_id) ?? 0) + Number(it.quantity ?? 0));
        }
        const runs = Math.max(1, Number(plan.runs ?? 1));
        const meFactor = 1 - Math.min(10, Math.max(0, Number(plan.me ?? 0))) / 100;
        const list: PlanMatItem[] = (itemRes.bom_materials ?? []).map((m) => {
          const base = Math.max(1, Number(m.quantity ?? m.qty ?? 1));
          const req = Math.max(runs, Math.ceil(base * runs * meFactor));
          const stk = stockMap.get(m.type_id) ?? 0;
          return {
            type_id: m.type_id,
            name: m.zh_name || m.name || `#${m.type_id}`,
            required: req,
            stock: stk,
            missing: Math.max(0, req - stk),
            unit_price: Number(m.sell_price ?? m.jita_sell ?? 0),
          };
        });
        setItems(list);
      })
      .catch(() => {
        if (!cancelled) setItems([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, plan]);

  const missingItems = useMemo(() => items.filter((x) => x.missing > 0), [items]);
  const missingCost = useMemo(() => missingItems.reduce((s, x) => s + x.missing * x.unit_price, 0), [missingItems]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.extended.planMaterials.title")}
      subtitle={
        plan
          ? t("dialogs.extended.planMaterials.subtitle", {
              name: plan.product_name ?? "",
              runs: plan.runs ?? 1,
              me: plan.me ?? 0,
            })
          : ""
      }
      width={700}
      footer={
        <>
          <RhineButton
            disabled={missingItems.length === 0}
            onClick={async () => {
              const txt = missingItems.map((m) => `${m.name}\t${m.missing}`).join("\n");
              if (await copyToClipboard(txt)) {
                onCopied();
              }
            }}
          >
            {t("dialogs.extended.planMaterials.copyList", { count: missingItems.length })}
          </RhineButton>
          <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
            {t("dialogs.extended.planMaterials.close")}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center justify-between px-2.5 py-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <span className="text-[var(--text-secondary)]">
            {t("dialogs.extended.planMaterials.materialsPrefix", { count: items.length })}{" "}
            <b className="text-[var(--accent-red)]">{missingItems.length}</b>{" "}
            {t("dialogs.extended.planMaterials.materialsSuffix")}
          </span>
          <span className="font-mono text-[var(--primary)]">
            {t("dialogs.extended.planMaterials.estimatedPurchase", {
              cost: fmtIsk(missingCost, 2),
            })}
          </span>
        </div>
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">
            {t("dialogs.extended.planMaterials.loading")}
          </div>
        ) : items.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">
            {t("dialogs.extended.planMaterials.noMaterials")}
          </div>
        ) : (
          <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead className="bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5">
                    {t("dialogs.extended.planMaterials.columnMaterial")}
                  </th>
                  <th className="px-2 py-1.5 text-right">
                    {t("dialogs.extended.planMaterials.columnRequired")}
                  </th>
                  <th className="px-2 py-1.5 text-right">
                    {t("dialogs.extended.planMaterials.columnStock")}
                  </th>
                  <th className="px-2 py-1.5 text-right">
                    {t("dialogs.extended.planMaterials.columnMissing")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {items.map((m) => (
                  <tr key={m.type_id} className="border-b border-[var(--border)]/40">
                    <td className="px-2 py-1.5 text-[var(--text-bright)]">{m.name}</td>
                    <td className="px-2 py-1.5 text-right font-mono">{fmtNum(m.required)}</td>
                    <td className="px-2 py-1.5 text-right font-mono text-[var(--accent-green)]">{fmtNum(m.stock)}</td>
                    <td
                      className={`px-2 py-1.5 text-right font-mono ${
                        m.missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                      }`}
                    >
                      {m.missing > 0
                        ? fmtNum(m.missing)
                        : t("dialogs.extended.planMaterials.covered")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
