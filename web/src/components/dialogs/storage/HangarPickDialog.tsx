/**
 * 从其他机库挑选物品跨库移入的弹窗。
 */

import React, { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, fmtNum } from "../../../lib/api";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { useTableVirtualizer } from "../../table/useTableVirtualizer";
import { getHangarDisplayLabel, type HangarOption, type HangarPickItem } from "./types";

export const HangarPickDialog: React.FC<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sourceHangar: HangarOption | null;
  onConfirm: (items: HangarPickItem[]) => void;
}> = ({ open, onOpenChange, sourceHangar, onConfirm }) => {
  const { t } = useTranslation();
  const tRef = useRef(t);
  tRef.current = t;
  const [items, setItems] = useState<HangarPickItem[]>([]);
  const [checkedIds, setCheckedIds] = useState<Set<number>>(new Set());
  const [filter, setFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || !sourceHangar) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    setFilter("");
    void apiGet<{ items?: Record<string, unknown>[] }>(
      `/api/inventory/items?hangar_id=${sourceHangar.id}&limit=2000`
    )
      .then((res) => {
        if (cancelled) return;
        const list = (res.items || [])
          .map((r) => ({
            id: Number(r.id || 0),
            type_id: Number(r.type_id || 0),
            name: String(r.display_name ?? r.zh_name ?? r.name ?? r.en_name ?? `ID:${r.type_id}`),
            quantity: Number(r.quantity || 0),
            cost_price: Number(r.cost_price || 0),
            source_hangar_id: sourceHangar.id,
          }))
          .filter((x) => x.type_id > 0 && x.quantity > 0);
        setItems(list);
        setCheckedIds(new Set(list.map((x) => x.type_id)));
      })
      .catch((err) => {
        if (cancelled) return;
        setError(tRef.current("dialogs.storage.hangarPick.loadFailed", { error: String(err) }));
        setItems([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, sourceHangar]);

  const visibleItems = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return items;
    return items.filter((it) => it.name.toLowerCase().includes(q) || String(it.type_id).includes(q));
  }, [items, filter]);
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(visibleItems.length, { estimateSize: 30 });

  const toggleAll = (checked: boolean) => {
    setCheckedIds((prev) => {
      const next = new Set(prev);
      for (const it of visibleItems) {
        if (checked) next.add(it.type_id);
        else next.delete(it.type_id);
      }
      return next;
    });
  };

  const handleConfirm = () => {
    onConfirm(items.filter((it) => checkedIds.has(it.type_id)));
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.storage.hangarPick.title")}
      subtitle={
        sourceHangar
          ? t("dialogs.storage.hangarPick.subtitle", { hangar: getHangarDisplayLabel(sourceHangar) })
          : ""
      }
      width={560}
      height={480}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.storage.hangarPick.cancel")}
          </RhineButton>
          <RhineButton
            variant="primary"
            disabled={loading || checkedIds.size === 0}
            onClick={handleConfirm}
          >
            {t("dialogs.storage.hangarPick.confirm", {
              count: items.filter((x) => checkedIds.has(x.type_id)).length,
            })}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-2" style={{ fontSize: "var(--fs-base)" }}>
        <div className="flex items-center gap-2 shrink-0">
          <RhineInput
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={t("dialogs.storage.hangarPick.filterPlaceholder")}
            className="flex-1"
          />
          <RhineButton size="compact" onClick={() => toggleAll(true)}>
            {t("dialogs.storage.hangarPick.selectAll")}
          </RhineButton>
          <RhineButton size="compact" onClick={() => toggleAll(false)}>
            {t("dialogs.storage.hangarPick.clearSelection")}
          </RhineButton>
        </div>

        <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {loading ? (
            <div className="p-8 text-center text-[var(--text-secondary)]">
              {t("dialogs.storage.hangarPick.loading")}
            </div>
          ) : visibleItems.length === 0 ? (
            <div className="p-8 text-center text-[var(--text-secondary)]">
              {t("dialogs.storage.hangarPick.empty")}
            </div>
          ) : (
            <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
                <tr>
                  <th className="w-9 p-1.5 text-center" />
                  <th className="p-1.5 text-left font-medium">
                    {t("dialogs.storage.hangarPick.columnName")}
                  </th>
                  <th className="p-1.5 text-right font-medium w-28">
                    {t("dialogs.storage.hangarPick.columnQuantity")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {topPad > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={3} style={{ height: topPad, padding: 0, border: 0 }} />
                  </tr>
                )}
                {indices.map((idx) => {
                  const it = visibleItems[idx];
                  const checked = checkedIds.has(it.type_id);
                  return (
                    <tr
                      key={`${it.id}-${it.type_id}`}
                      onClick={() =>
                        setCheckedIds((prev) => {
                          const next = new Set(prev);
                          if (next.has(it.type_id)) next.delete(it.type_id);
                          else next.add(it.type_id);
                          return next;
                        })
                      }
                      className={`border-b border-[var(--border)]/40 cursor-pointer hover:bg-[var(--bg-hover)]/45 ${
                        idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""
                      }`}
                    >
                      <td className="p-1.5 text-center" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          checked={checked}
                          className="accent-[var(--primary)]"
                          onChange={(e) =>
                            setCheckedIds((prev) => {
                              const next = new Set(prev);
                              if (e.target.checked) next.add(it.type_id);
                              else next.delete(it.type_id);
                              return next;
                            })
                          }
                        />
                      </td>
                      <td className="p-1.5 truncate max-w-[320px]">{it.name}</td>
                      <td className="p-1.5 text-right tabular-nums">{fmtNum(it.quantity)}</td>
                    </tr>
                  );
                })}
                {bottomPad > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={3} style={{ height: bottomPad, padding: 0, border: 0 }} />
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};
