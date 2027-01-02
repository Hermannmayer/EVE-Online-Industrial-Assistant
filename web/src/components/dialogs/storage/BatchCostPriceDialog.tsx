/**
 * 批量设置库存单位成本价的弹窗。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend, fmtIsk } from "../../../lib/api";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput, RhineSelect } from "../../ui/RhineControls";
import { useShellStore } from "../../../stores/useShellStore";

const HUB_LABEL_KEYS: Record<string, string> = {
  Jita: "dialogs.storage.batchCostPrice.hubs.jita",
  Amarr: "dialogs.storage.batchCostPrice.hubs.amarr",
  Dodixie: "dialogs.storage.batchCostPrice.hubs.dodixie",
  Rens: "dialogs.storage.batchCostPrice.hubs.rens",
  Hek: "dialogs.storage.batchCostPrice.hubs.hek",
};

interface BatchCostPriceDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  items: { id: number; type_id?: number; name: string; cost_price: number }[];
  onUpdated: () => void;
}

export const BatchCostPriceDialog: React.FC<BatchCostPriceDialogProps> = ({
  open,
  onOpenChange,
  items,
  onUpdated,
}) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const [mode, setMode] = useState<"market" | "manual">("market");
  const [hub, setHub] = useState<string>("Jita");
  const [priceType, setPriceType] = useState<"sell" | "buy" | "avg">("sell");
  const [multiplierDraft, setMultiplierDraft] = useState<string>("1.0");
  const [costValue, setCostValue] = useState("0");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setError("");
    setMode("market");
    setCostValue(items.length === 1 ? String(items[0].cost_price ?? 0) : "0");
    void apiGet<{ price_settings?: { mat_hub?: string; mat_mult?: number } }>("/api/system/settings")
      .then((res) => {
        const ps = res.price_settings;
        if (ps?.mat_hub) setHub(ps.mat_hub);
        if (typeof ps?.mat_mult === "number" && ps.mat_mult > 0) setMultiplierDraft(String(ps.mat_mult));
      })
      .catch(() => {});
  }, [open, items]);

  const handleSave = async () => {
    setError("");
    const itemIds = items.map((i) => i.id);
    if (!itemIds.length) return;

    if (mode === "manual") {
      const trimmed = costValue.trim();
      const cost = Number(trimmed);
      if (!trimmed || !Number.isFinite(cost) || cost < 0) {
        setError(t("dialogs.storage.batchCostPrice.errorInvalidCost"));
        return;
      }
      const parsedMult = Number(multiplierDraft.trim());
    if (!multiplierDraft.trim() || !Number.isFinite(parsedMult) || parsedMult < 0.1 || parsedMult > 10) {
      setError(t("dialogs.storage.batchCostPrice.errorInvalidCost"));
      return;
    }
    const multiplier = parsedMult;
    setSaving(true);
      try {
        const res = await apiSend<{ updated?: number }>("POST", "/api/inventory/items/batch-cost", {
          mode: "manual",
          item_ids: itemIds,
          cost_price: cost,
        });
        pushToast(
          t("dialogs.storage.batchCostPrice.manualSuccessTitle"),
          t("dialogs.storage.batchCostPrice.manualSuccessMessage", {
            count: res.updated ?? itemIds.length,
            price: fmtIsk(cost, 2),
          }),
          "success"
        );
        onUpdated();
        onOpenChange(false);
      } catch (err) {
        setError(t("dialogs.storage.batchCostPrice.updateFailed", { error: String(err) }));
      } finally {
        setSaving(false);
      }
      return;
    }

    const parsedMult = Number(multiplierDraft.trim());
    if (!multiplierDraft.trim() || !Number.isFinite(parsedMult) || parsedMult < 0.1 || parsedMult > 10) {
      setError(t("dialogs.storage.batchCostPrice.errorInvalidCost"));
      return;
    }
    const multiplier = parsedMult;
    setSaving(true);
    try {
      const res = await apiSend<{ updated?: number; skipped?: number | string[]; skipped_names?: string[] }>(
        "POST",
        "/api/inventory/items/batch-cost",
        {
          mode: "market",
          item_ids: itemIds,
          hub,
          price_type: priceType,
          multiplier,
        }
      );
      const skipped = Array.isArray(res.skipped_names)
        ? res.skipped_names
        : Array.isArray(res.skipped)
        ? res.skipped
        : [];
      const skipCount = skipped.length > 0 ? skipped.length : typeof res.skipped === "number" ? res.skipped : 0;
      const skipMsg =
        skipCount > 0
          ? t("dialogs.storage.batchCostPrice.skippedSuffix", {
              count: skipCount,
              details:
                skipped.length > 0
                  ? t("dialogs.storage.batchCostPrice.skippedDetails", {
                      names: skipped.slice(0, 3).join(t("dialogs.storage.batchCostPrice.nameSeparator")),
                    })
                  : "",
            })
          : "";
      pushToast(
        t("dialogs.storage.batchCostPrice.marketSuccessTitle"),
        t("dialogs.storage.batchCostPrice.marketSuccessMessage", {
          count: res.updated ?? itemIds.length,
          hub,
          priceType,
          multiplier: multiplier.toFixed(2),
          skipped: skipMsg,
        }),
        "success"
      );
      onUpdated();
      onOpenChange(false);
    } catch (err) {
      setError(t("dialogs.storage.batchCostPrice.marketUpdateFailed", { error: String(err) }));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.storage.batchCostPrice.title")}
      subtitle={t("dialogs.storage.batchCostPrice.subtitle", { count: items.length })}
      width={500}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>
            {t("dialogs.storage.batchCostPrice.cancel")}
          </RhineButton>
          <RhineButton variant="primary" disabled={saving || items.length === 0} onClick={() => void handleSave()}>
            {saving
              ? t("dialogs.storage.batchCostPrice.saving")
              : t("dialogs.storage.batchCostPrice.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden w-fit">
          <button
            type="button"
            onClick={() => setMode("market")}
            className={`px-3 py-1 cursor-pointer ${
              mode === "market"
                ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
            }`}
          >
            {t("dialogs.storage.batchCostPrice.marketTab")}
          </button>
          <button
            type="button"
            onClick={() => setMode("manual")}
            className={`px-3 py-1 cursor-pointer ${
              mode === "manual"
                ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
            }`}
          >
            {t("dialogs.storage.batchCostPrice.manualTab")}
          </button>
        </div>

        <div className="max-h-28 overflow-auto border border-[var(--border)] rounded-[2px] p-2 bg-[var(--bg-surface)]" style={{ fontSize: "var(--fs-sm)" }}>
          {items.slice(0, 20).map((it) => (
            <div key={it.id} className="flex justify-between py-0.5">
              <span className="truncate">{it.name}</span>
              <span className="text-[var(--text-secondary)] tabular-nums ml-2">
                {t("dialogs.storage.batchCostPrice.originalPrice", { price: fmtIsk(it.cost_price, 2) })}
              </span>
            </div>
          ))}
          {items.length > 20 && (
            <div className="text-[var(--text-secondary)] mt-1">
              {t("dialogs.storage.batchCostPrice.moreItems", { count: items.length })}
            </div>
          )}
        </div>

        {mode === "market" ? (
          <div className="space-y-2.5">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">
                {t("dialogs.storage.batchCostPrice.tradeHub")}
              </span>
              <RhineSelect
                value={hub}
                onChange={setHub}
                options={TRADE_HUBS.map((h) => ({
                  value: h.name,
                  label: t(HUB_LABEL_KEYS[h.name] ?? "dialogs.storage.batchCostPrice.tradeHub"),
                }))}
                className="flex-1"
              />
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">
                {t("dialogs.storage.batchCostPrice.priceSource")}
              </span>
              <RhineSelect
                value={priceType}
                onChange={(val) => setPriceType(val as "sell" | "buy" | "avg")}
                options={[
                  { value: "sell", label: t("dialogs.storage.batchCostPrice.priceSell") },
                  { value: "buy", label: t("dialogs.storage.batchCostPrice.priceBuy") },
                  { value: "avg", label: t("dialogs.storage.batchCostPrice.priceAvg") },
                ]}
                className="flex-1"
              />
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">
                {t("dialogs.storage.batchCostPrice.materialMultiplier")}
              </span>
              <RhineInput
                type="number"
                min={0.1}
                max={10}
                step={0.05}
                value={multiplierDraft}
                onChange={(e) => setMultiplierDraft(e.target.value)}
                className="w-32 text-right tabular-nums"
              />
              <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                {t("dialogs.storage.batchCostPrice.marketPriceSuffix")}
              </span>
            </div>
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              {t("dialogs.storage.batchCostPrice.multiplierNote")}
            </div>
          </div>
        ) : (
          <RhineInput
            label={t("dialogs.storage.batchCostPrice.uniformCostLabel")}
            type="number"
            min={0}
            step={0.01}
            value={costValue}
            onChange={(e) => setCostValue(e.target.value)}
            className="w-44 text-right tabular-nums"
          />
        )}
      </div>
    </RhineDialog>
  );
};
