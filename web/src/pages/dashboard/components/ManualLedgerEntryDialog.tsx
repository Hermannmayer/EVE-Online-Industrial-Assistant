/** 离线手动记账弹窗：支持物品搜索或输入 type_id 录入买入/卖出交易到财务账本。 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { isImeEnter } from "../../../lib/ime";
import { useShellStore } from "../../../stores/useShellStore";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";

interface SuggestHit {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
}

export interface ManualLedgerEntryDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: () => void;
}

export const ManualLedgerEntryDialog: React.FC<ManualLedgerEntryDialogProps> = ({
  open,
  onOpenChange,
  onSaved,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);

  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestHit[]>([]);
  const [typeId, setTypeId] = useState("");
  const [side, setSide] = useState<"buy" | "sell">("sell");
  const [quantity, setQuantity] = useState("1");
  const [unitPrice, setUnitPrice] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const selectedLabelRef = useRef("");

  useEffect(() => {
    if (!open) return;
    selectedLabelRef.current = "";
    setQuery("");
    setHits([]);
    setTypeId("");
    setSide("sell");
    setQuantity("1");
    setUnitPrice("");
    setError("");
  }, [open]);

  useEffect(() => {
    const kw = query.trim();
    if (!open || !kw || kw.length < 2 || kw === selectedLabelRef.current) {
      setHits([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void apiGet<SuggestHit[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=8`)
        .then((res) => {
          if (!cancelled) setHits(Array.isArray(res) ? res : []);
        })
        .catch(() => {
          if (!cancelled) setHits([]);
        });
    }, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, query]);

  const handleSubmit = async () => {
    if (saving) return;
    const tid = Number(typeId);
    const qty = Number(quantity);
    const price = Number(unitPrice);
    if (
      !Number.isInteger(tid) ||
      tid <= 0 ||
      tid > 2_147_483_647 ||
      !Number.isInteger(qty) ||
      qty <= 0 ||
      qty > 1_000_000_000 ||
      !Number.isFinite(price) ||
      price <= 0 ||
      price > 1e15
    ) {
      setError(t("dashboard.manual.invalidInput"));
      return;
    }
    setSaving(true);
    setError("");
    try {
      await apiSend("POST", "/api/financial/manual-entry", {
        type_id: tid,
        side,
        quantity: qty,
        unit_price: price,
      });
      pushToast(t("dashboard.manual.savedTitle"), t("dashboard.manual.savedBody"), "success");
      setQuery("");
      setTypeId("");
      setQuantity("1");
      setUnitPrice("");
      onSaved();
      onOpenChange(false);
    } catch (err) {
      setError(String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dashboard.manual.title")}
      subtitle={t("dashboard.manual.subtitle")}
      width={440}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("dashboard.manual.cancel")}</RhineButton>
          <RhineButton variant="primary" disabled={saving} onClick={() => void handleSubmit()}>
            {saving ? t("dashboard.manual.saving") : t("dashboard.manual.save")}
          </RhineButton>
        </>
      }
    >
      <div
        className="space-y-3 text-[12px]"
        onKeyDown={(e) => {
          if (isImeEnter(e)) return;
          if (e.key === "Enter" && (e.target as HTMLElement)?.tagName === "INPUT") {
            e.preventDefault();
            void handleSubmit();
          }
        }}
      >
        <div className="relative space-y-1">
          <label className="text-[11px] text-[var(--text-secondary)]">{t("dashboard.manual.itemSearch")}</label>
          <input
            type="text"
            value={query}
            onChange={(e) => {
              selectedLabelRef.current = "";
              setQuery(e.target.value);
            }}
            placeholder={t("dashboard.manual.itemPlaceholder")}
            className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] outline-none focus:border-[var(--primary)]"
          />
          {hits.length > 0 && (
            <div className="absolute left-0 right-0 top-full mt-0.5 z-40 max-h-40 overflow-auto rounded-[2px] border border-[var(--border)] bg-[var(--bg-elevated)] shadow-xl">
              {hits.map((h) => {
                const label = h.zh_name || h.name || h.en_name || `#${h.type_id}`;
                return (
                  <button
                    key={h.type_id}
                    type="button"
                    onClick={() => {
                      selectedLabelRef.current = label;
                      setTypeId(String(h.type_id));
                      setQuery(label);
                      setHits([]);
                    }}
                    className="w-full text-left px-2 py-1 text-[11px] hover:bg-[var(--bg-hover)] flex justify-between gap-2 cursor-pointer"
                  >
                    <span className="truncate">{label}</span>
                    <span className="text-[var(--text-secondary)] font-mono shrink-0">#{h.type_id}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="grid grid-cols-2 gap-2">
          <label className="space-y-1">
            <span className="text-[11px] text-[var(--text-secondary)]">{t("dashboard.manual.typeId")}</span>
            <input
              type="number"
              min={1}
              value={typeId}
              onChange={(e) => setTypeId(e.target.value)}
              className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums outline-none focus:border-[var(--primary)]"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11px] text-[var(--text-secondary)]">{t("dashboard.manual.side")}</span>
            <RhineSelect
              size="compact"
              value={side}
              onChange={(v) => setSide(v === "buy" ? "buy" : "sell")}
              options={[
                { value: "sell", label: t("dashboard.manual.sideSell") },
                { value: "buy", label: t("dashboard.manual.sideBuy") },
              ]}
              className="w-full"
            />
          </label>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <label className="space-y-1">
            <span className="text-[11px] text-[var(--text-secondary)]">{t("dashboard.manual.quantity")}</span>
            <input
              type="number"
              min={1}
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums outline-none focus:border-[var(--primary)]"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11px] text-[var(--text-secondary)]">{t("dashboard.manual.unitPrice")}</span>
            <input
              type="number"
              min={0.01}
              step="any"
              value={unitPrice}
              onChange={(e) => setUnitPrice(e.target.value)}
              className="w-full h-7 px-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] tabular-nums outline-none focus:border-[var(--primary)]"
            />
          </label>
        </div>
      </div>
    </RhineDialog>
  );
};
