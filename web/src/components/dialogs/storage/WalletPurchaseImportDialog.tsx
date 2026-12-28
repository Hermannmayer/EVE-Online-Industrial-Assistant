/**
 * 从钱包交易记录粘贴导入库存的弹窗。
 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiSend, fmtIsk, fmtNum } from "../../../lib/api";
import { readFromClipboard } from "../../../lib/desktop";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineBadge, RhineButton, RhineSelect } from "../../ui/RhineControls";
import { useTableVirtualizer } from "../../table/useTableVirtualizer";
import { useShellStore } from "../../../stores/useShellStore";
import { ImportChangeDialog } from "./ImportChangeDialog";
import { getHangarDisplayLabel, type HangarOption, type ImportChangeItem } from "./types";

interface WalletPreviewRow {
  type_id: number;
  name: string;
  time?: string;
  seller?: string;
  qty: number;
  unit_price: number;
  checked: boolean;
}

export const WalletPurchaseImportDialog: React.FC<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  hangars: HangarOption[];
  defaultHangarId: number | null;
  onApplied: () => void;
}> = ({ open, onOpenChange, hangars, defaultHangarId, onApplied }) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [hangarId, setHangarId] = useState<number>(defaultHangarId ?? hangars[0]?.id ?? 0);
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<WalletPreviewRow[]>([]);
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(rows.length, { estimateSize: 30 });
  const [stats, setStats] = useState<{ sales?: number; unparsed?: number }>({});
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState("");
  const [changeState, setChangeState] = useState<{
    open: boolean;
    changes: ImportChangeItem[];
    added: number;
  }>({ open: false, changes: [], added: 0 });

  useEffect(() => {
    if (open) {
      setHangarId(defaultHangarId ?? hangars[0]?.id ?? 0);
      setError("");
    }
  }, [open, defaultHangarId, hangars]);

  const previewReqRef = useRef(0);

  useEffect(() => {
    if (!open) previewReqRef.current += 1;
    return () => {
      previewReqRef.current += 1;
    };
  }, [open]);

  const runPreview = async (textOverride?: string) => {
    const reqId = ++previewReqRef.current;
    const text = textOverride ?? rawText;
    if (!text.trim()) {
      setRows([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await apiSend<{
        items?: Array<Record<string, unknown>>;
        rows?: Array<Record<string, unknown>>;
        stats?: { sales?: number; unparsed?: number };
        unmatched?: string[];
      }>("POST", "/api/inventory/import/wallet-preview", {
        hangar_id: hangarId,
        text,
      });
      if (reqId !== previewReqRef.current) return;
      const list = res.items || res.rows || [];
      setRows(
        list
          .map((r) => ({
            type_id: Number(r.type_id ?? 0),
            name: String(r.name ?? r.zh_name ?? r.raw_name ?? `ID:${r.type_id}`),
            time: r.time ? String(r.time) : "",
            seller: r.seller ? String(r.seller) : "",
            qty: Number(r.qty ?? r.quantity ?? 0),
            unit_price: Number(r.unit_price ?? r.price ?? 0),
            checked: r.checked !== false && Number(r.type_id ?? 0) > 0,
          }))
          .filter((x) => x.type_id > 0 && x.qty > 0)
      );
      setStats(res.stats || {});
      setUnmatched(res.unmatched || []);
    } catch (err) {
      if (reqId !== previewReqRef.current) return;
      setError(t("dialogs.storage.walletPurchaseImport.parseFailed", { error: String(err) }));
    } finally {
      if (reqId === previewReqRef.current) setLoading(false);
    }
  };

  const applyImport = async () => {
    const selected = rows.filter((r) => r.checked);
    if (!hangarId || !selected.length) return;
    setApplying(true);
    setError("");
    try {
      const res = await apiSend<{ applied?: number; changes?: ImportChangeItem[] }>(
        "POST",
        "/api/inventory/import/wallet-apply",
        {
          hangar_id: hangarId,
          items: selected.map((r) => ({
            type_id: r.type_id,
            name: r.name,
            qty: r.qty,
            quantity: r.qty,
            unit_price: r.unit_price,
            cost_price: r.unit_price,
          })),
        }
      );
      const changes: ImportChangeItem[] =
        Array.isArray(res.changes) && res.changes.length > 0
          ? res.changes
          : selected.map((r) => ({
              name: r.name,
              qty_before: 0,
              qty_after: r.qty,
              qty_delta: r.qty,
              cost_before: 0,
              cost_after: r.unit_price,
            }));
      pushToast(
        t("dialogs.storage.walletPurchaseImport.importSuccessTitle"),
        t("dialogs.storage.walletPurchaseImport.importSuccessMessage", {
          count: res.applied ?? selected.length,
        }),
        "success"
      );
      onApplied();
      onOpenChange(false);
      setChangeState({ open: true, changes, added: Number(res.applied ?? selected.length) });
    } catch (err) {
      setError(t("dialogs.storage.walletPurchaseImport.importFailed", { error: String(err) }));
    } finally {
      setApplying(false);
    }
  };

  const checkedRows = rows.filter((r) => r.checked);
  const totalSpend = checkedRows.reduce((acc, r) => acc + r.qty * r.unit_price, 0);

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={onOpenChange}
        title={t("dialogs.storage.walletPurchaseImport.title")}
        subtitle={t("dialogs.storage.walletPurchaseImport.subtitle")}
        width={860}
        height={600}
        error={error}
        footer={
          <>
            <RhineButton onClick={() => onOpenChange(false)}>
              {t("dialogs.storage.walletPurchaseImport.cancel")}
            </RhineButton>
            <RhineButton
              variant="primary"
              disabled={applying || checkedRows.length === 0}
              onClick={() => void applyImport()}
            >
              {applying
                ? t("dialogs.storage.walletPurchaseImport.importing")
                : t("dialogs.storage.walletPurchaseImport.confirmImport", { count: checkedRows.length })}
            </RhineButton>
          </>
        }
      >
        <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
          <div className="flex items-center gap-2 flex-wrap shrink-0">
            <RhineSelect
              size="compact"
              value={String(hangarId)}
              onChange={(val) => setHangarId(Number(val))}
              options={hangars.map((h) => ({
                value: String(h.id),
                label: t("dialogs.storage.walletPurchaseImport.hangarOption", {
                  hangar: getHangarDisplayLabel(h),
                }),
              }))}
              className="min-w-[160px]"
            />
            <RhineButton
              size="compact"
              onClick={async () => {
                const clip = (await readFromClipboard()) || rawText;
                setRawText(clip);
                await runPreview(clip);
              }}
            >
              {t("dialogs.storage.walletPurchaseImport.readClipboard")}
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={loading} onClick={() => void runPreview()}>
              {loading
                ? t("dialogs.storage.walletPurchaseImport.parsing")
                : t("dialogs.storage.walletPurchaseImport.refreshPreview")}
            </RhineButton>
            {(stats.sales ?? 0) > 0 && (
              <RhineBadge tone="neutral">
                {t("dialogs.storage.walletPurchaseImport.ignoredSales", { count: stats.sales })}
              </RhineBadge>
            )}
            {(stats.unparsed ?? 0) > 0 && (
              <RhineBadge tone="yellow">
                {t("dialogs.storage.walletPurchaseImport.unparsedRows", { count: stats.unparsed })}
              </RhineBadge>
            )}
          </div>

          <textarea
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
            placeholder={t("dialogs.storage.walletPurchaseImport.placeholder")}
            className="h-24 shrink-0 w-full bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 outline-none focus:border-[var(--primary)] resize-none selectable"
          />

          <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
            <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
                <tr>
                  <th className="p-1.5 w-9 text-center">
                    <input
                      type="checkbox"
                      checked={rows.length > 0 && rows.every((r) => r.checked)}
                      onChange={(e) => setRows((prev) => prev.map((r) => ({ ...r, checked: e.target.checked })))}
                      className="accent-[var(--primary)]"
                    />
                  </th>
                  <th className="p-1.5 text-left font-medium">
                    {t("dialogs.storage.walletPurchaseImport.columnName")}
                  </th>
                  <th className="p-1.5 text-right font-medium w-24">
                    {t("dialogs.storage.walletPurchaseImport.columnQuantity")}
                  </th>
                  <th className="p-1.5 text-right font-medium w-28">
                    {t("dialogs.storage.walletPurchaseImport.columnUnitPrice")}
                  </th>
                  <th className="p-1.5 text-right font-medium w-28">
                    {t("dialogs.storage.walletPurchaseImport.columnSubtotal")}
                  </th>
                  <th className="p-1.5 text-left font-medium w-36">
                    {t("dialogs.storage.walletPurchaseImport.columnTime")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="p-8 text-center text-[var(--text-secondary)]">
                      {t("dialogs.storage.walletPurchaseImport.empty")}
                    </td>
                  </tr>
                ) : (
                  <>
                    {topPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={6} style={{ height: topPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                    {indices.map((idx) => {
                      const r = rows[idx];
                      return (
                        <tr
                          key={`${r.type_id}-${r.time}-${idx}`}
                          className={`border-b border-[var(--border)]/40 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                        >
                          <td className="p-1.5 text-center">
                            <input
                              type="checkbox"
                              checked={r.checked}
                              className="accent-[var(--primary)]"
                              onChange={(e) =>
                                setRows((prev) =>
                                  prev.map((it, i) => (i === idx ? { ...it, checked: e.target.checked } : it))
                                )
                              }
                            />
                          </td>
                          <td className="p-1.5 truncate max-w-[240px]">{r.name}</td>
                          <td className="p-1.5 text-right tabular-nums">{fmtNum(r.qty)}</td>
                          <td className="p-1.5 text-right tabular-nums">{fmtIsk(r.unit_price, 2)}</td>
                          <td className="p-1.5 text-right tabular-nums text-[var(--accent-cyan)]">
                            {fmtIsk(r.qty * r.unit_price, 1)}
                          </td>
                          <td className="p-1.5 text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
                            {r.time || "—"}
                          </td>
                        </tr>
                      );
                    })}
                    {bottomPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={6} style={{ height: bottomPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                  </>
                )}
              </tbody>
            </table>
          </div>

          <div
            className="shrink-0 flex items-center justify-between text-[var(--text-secondary)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            <span>
              {t("dialogs.storage.walletPurchaseImport.selectedPrefix")}{" "}
              <b className="text-[var(--text-bright)]">{checkedRows.length}</b>{" "}
              {t("dialogs.storage.walletPurchaseImport.selectedSuffix")}
              {unmatched.length > 0
                ? t("dialogs.storage.walletPurchaseImport.unmatchedSuffix", { count: unmatched.length })
                : ""}
            </span>
            <span className="tabular-nums">
              {t("dialogs.storage.walletPurchaseImport.totalSpend")}
              <b className="text-[var(--primary)]">{fmtIsk(totalSpend, 2)} ISK</b>
            </span>
          </div>
        </div>
      </RhineDialog>

      <ImportChangeDialog
        open={changeState.open}
        onOpenChange={(o) => setChangeState((prev) => ({ ...prev, open: o }))}
        changes={changeState.changes}
        addedCount={changeState.added}
        title={t("dialogs.storage.walletPurchaseImport.changeTitle")}
      />
    </>
  );
};
