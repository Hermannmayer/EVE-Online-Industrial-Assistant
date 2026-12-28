/** 多物品 3 模式横向对比弹窗。 */
import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { TRADE_HUBS } from "../../../theme/tokens";
import { RhineButton, RhineInput, RhineSearchField } from "../../ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../../ui/RhineContextMenu";
import { RhineDialog } from "../../ui/RhineDialog";
import { COMPARE_MODE_LABELS, formatCompareCell } from "./compareModel";
import type { CompareInputItem, CompareMode, CompareResponse, CompareResultRow } from "./compareModel";
import type { SuggestItem } from "./shared";
import { CompareResultTable } from "./CompareResultTable";
export const CompareItemsDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  initialItems?: CompareInputItem[];
  initialMode?: CompareMode;
  defaultHub?: string;
}> = ({ open, onOpenChange, initialItems, initialMode = "manufacturing", defaultHub = "Jita" }) => {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestItem[]>([]);
  const [items, setItems] = useState<CompareInputItem[]>([]);
  const [mode, setMode] = useState<CompareMode>(initialMode);
  const [hub, setHub] = useState<string>(defaultHub);
  const [buyHub, setBuyHub] = useState<string>(defaultHub);
  const [sellHub, setSellHub] = useState<string>(defaultHub);
  const [buySide, setBuySide] = useState<"buy" | "sell">("sell");
  const [sellSide, setSellSide] = useState<"buy" | "sell">("sell");
  const [characters, setCharacters] = useState<string[]>([]);
  const [charName, setCharName] = useState<string>("");
  const [me, setMe] = useState<number>(0);
  const [te, setTe] = useState<number>(0);
  const [tax, setTax] = useState<number>(0);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState("");
  const [statusText, setStatusText] = useState("");
  const [result, setResult] = useState<CompareResponse | null>(null);
  const [rowMenu, setRowMenu] = useState<{ x: number; y: number; row: CompareResultRow } | null>(null);

  useEffect(() => {
    if (!open) return;
    setMode(initialMode);
    setHub(defaultHub || "Jita");
    setBuyHub(defaultHub || "Jita");
    setSellHub(defaultHub || "Jita");
    setError("");
    setStatusText("");
    if (initialItems && initialItems.length > 0) {
      setItems(initialItems);
    }
    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((res) => {
        const names = Array.isArray(res.names) ? res.names : [];
        setCharacters(names);
        setCharName((prev) => (prev && names.includes(prev) ? prev : names[0] ?? ""));
      })
      .catch(() => {
        setCharacters([]);
      });
  }, [open, initialItems, initialMode, defaultHub]);

  const addItem = (hit: SuggestItem) => {
    if (items.some((x) => x.type_id === hit.type_id)) {
      setQuery("");
      setHits([]);
      return;
    }
    const name = hit.zh_name || hit.name || hit.en_name || `#${hit.type_id}`;
    setItems((prev) => [...prev, { type_id: hit.type_id, name }]);
    setQuery("");
    setHits([]);
  };

  const suggestReqIdRef = useRef(0);
  const compareReqIdRef = useRef(0);

  useEffect(() => {
    return () => {
      suggestReqIdRef.current += 1;
      compareReqIdRef.current += 1;
    };
  }, []);

  const runCompare = async () => {
    if (items.length === 0) return;
    const reqId = ++compareReqIdRef.current;
    setComparing(true);
    setError("");
    setStatusText(t("dialogs.advanced.compareItems.computing"));
    try {
      const res = await apiSend<CompareResponse>("POST", "/api/query/compare", {
        items,
        mode,
        hub,
        buy_hub: mode === "trade" ? buyHub : hub,
        sell_hub: mode === "trade" ? sellHub : hub,
        buy_side: buySide,
        sell_side: sellSide,
        char_name: charName,
        me,
        te,
        tax,
      });
      if (reqId !== compareReqIdRef.current) return;
      setResult(res);
      const bestText = res.best
        ? t("dialogs.advanced.compareItems.bestSuffix", { name: res.best.name })
        : "";
      setStatusText(
        t("dialogs.advanced.compareItems.compareDone", {
          count: res.rows.length,
          valid: res.valid_count,
          best: bestText,
        })
      );
    } catch (err) {
      if (reqId !== compareReqIdRef.current) return;
      setResult(null);
      setError(t("dialogs.advanced.compareItems.compareFailed", { error: String(err) }));
      setStatusText("");
    } finally {
      if (reqId === compareReqIdRef.current) {
        setComparing(false);
      }
    }
  };

  const handleDownloadCsv = () => {
    const csvText = result?.csv_text;
    if (!csvText) return;
    const blob = new Blob([`\uFEFF${csvText}`], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `compare_${mode}_${hub}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    setStatusText(t("dialogs.advanced.compareItems.csvExported"));
  };

  const handleCopyCsv = async () => {
    const csvText = result?.csv_text;
    if (!csvText) return;
    await copyToClipboard(csvText);
    setStatusText(t("dialogs.advanced.compareItems.csvCopied"));
  };

  const bestId = result?.best?.type_id ?? null;

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("dialogs.advanced.compareItems.title")}
      subtitle={t("dialogs.advanced.compareItems.subtitle")}
      width={900}
      height={640}
      error={error}
      footer={
        <div className="flex items-center justify-between w-full gap-2 flex-wrap">
          <span className="text-[var(--text-secondary)] truncate" style={{ fontSize: "var(--fs-sm)" }}>
            {statusText || t("dialogs.advanced.compareItems.addedCount", { count: items.length })}
          </span>
          <div className="flex items-center gap-2">
            <RhineButton
              size="compact"
              disabled={!result?.csv_text}
              onClick={() => void handleCopyCsv()}
            >
              {t("dialogs.advanced.compareItems.copyCsv")}
            </RhineButton>
            <RhineButton
              size="compact"
              disabled={!result?.csv_text}
              onClick={handleDownloadCsv}
            >
              {t("dialogs.advanced.compareItems.exportCsv")}
            </RhineButton>
            <RhineButton onClick={() => onOpenChange(false)}>
              {t("dialogs.advanced.compareItems.close")}
            </RhineButton>
          </div>
        </div>
      }
    >
      <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
        {/* 1. 搜索添加 */}
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <RhineSearchField
              value={query}
              onChange={setQuery}
              onDebouncedChange={async (q) => {
                const reqId = ++suggestReqIdRef.current;
                if (!q.trim()) {
                  setHits([]);
                  return;
                }
                try {
                  const res = await apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(q.trim())}&limit=12`);
                  if (reqId === suggestReqIdRef.current) {
                    setHits(Array.isArray(res) ? res : []);
                  }
                } catch {
                  if (reqId === suggestReqIdRef.current) {
                    setHits([]);
                  }
                }
              }}
              onSubmit={() => {
                if (hits.length > 0) addItem(hits[0]);
              }}
              placeholder={t("dialogs.advanced.compareItems.searchPlaceholder")}
              className="w-full"
            />
            {hits.length > 0 && (
              <div className="absolute left-0 right-0 top-full mt-1 z-30 max-h-48 overflow-auto bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-xl">
                {hits.map((h) => (
                  <button
                    key={h.type_id}
                    type="button"
                    onClick={() => addItem(h)}
                    className="w-full text-left px-2.5 py-1.5 hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 cursor-pointer"
                  >
                    <span className="truncate text-[var(--text-bright)]">{h.zh_name || h.name || h.en_name}</span>
                    <span className="font-mono text-[var(--text-secondary)] shrink-0" style={{ fontSize: "var(--fs-xs)" }}>
                      #{h.type_id}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <RhineButton
            variant="primary"
            disabled={hits.length === 0}
            onClick={() => {
              if (hits.length > 0) addItem(hits[0]);
            }}
          >
            {t("dialogs.advanced.compareItems.add")}
          </RhineButton>
          <RhineButton
            disabled={items.length === 0}
            onClick={() => {
              setItems([]);
              setResult(null);
              setStatusText("");
            }}
          >
            {t("dialogs.advanced.compareItems.clear")}
          </RhineButton>
        </div>

        {/* 2. 已添加列表 */}
        {items.length > 0 && (
          <div className="flex flex-wrap gap-1.5 p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] max-h-24 overflow-auto">
            {items.map((it, idx) => (
              <span
                key={it.type_id}
                className="inline-flex items-center gap-1 px-2 py-0.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-primary)]"
                style={{ fontSize: "var(--fs-sm)" }}
              >
                <span className="text-[var(--text-secondary)]">{idx + 1}.</span>
                <span className="truncate max-w-[160px]">{it.name || `#${it.type_id}`}</span>
                <button
                  type="button"
                  onClick={() => setItems((prev) => prev.filter((x) => x.type_id !== it.type_id))}
                  className="ml-0.5 text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
                  aria-label={t("dialogs.advanced.compareItems.removeAria")}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}

        {/* 3. 参数行 */}
        <div className="flex items-center gap-2 flex-wrap p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            {COMPARE_MODE_LABELS.map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => {
                  compareReqIdRef.current += 1;
                  setComparing(false);
                  setMode(m.key);
                  setResult(null);
                }}
                className={`px-2.5 py-1 cursor-pointer transition-colors ${
                  mode === m.key
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                }`}
                style={{ fontSize: "var(--fs-sm)" }}
              >
                {t(m.labelKey)}
              </button>
            ))}
          </div>

          {mode === "trade" ? (
            <>
              <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                <span>{t("dialogs.advanced.compareItems.buyHubLabel")}</span>
                <select
                  value={buyHub}
                  onChange={(e) => setBuyHub(e.target.value)}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
                >
                  {TRADE_HUBS.map((h) => (
                    <option key={h.name} value={h.name}>{h.name}</option>
                  ))}
                </select>
                <select
                  value={buySide}
                  onChange={(e) => setBuySide(e.target.value === "buy" ? "buy" : "sell")}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
                >
                  <option value="sell">{t("dialogs.advanced.compareItems.priceSideSell")}</option>
                  <option value="buy">{t("dialogs.advanced.compareItems.priceSideBuy")}</option>
                </select>
              </label>
              <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                <span>{t("dialogs.advanced.compareItems.sellHubLabel")}</span>
                <select
                  value={sellHub}
                  onChange={(e) => setSellHub(e.target.value)}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
                >
                  {TRADE_HUBS.map((h) => (
                    <option key={h.name} value={h.name}>{h.name}</option>
                  ))}
                </select>
                <select
                  value={sellSide}
                  onChange={(e) => setSellSide(e.target.value === "buy" ? "buy" : "sell")}
                  className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
                >
                  <option value="sell">{t("dialogs.advanced.compareItems.priceSideSell")}</option>
                  <option value="buy">{t("dialogs.advanced.compareItems.priceSideBuy")}</option>
                </select>
              </label>
            </>
          ) : (
            <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
              <span>{t("dialogs.advanced.compareItems.region")}</span>
              <select
                value={hub}
                onChange={(e) => setHub(e.target.value)}
                className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)]"
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>{h.label}</option>
                ))}
              </select>
            </label>
          )}

          <label className="inline-flex items-center gap-1 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            <span>{t("dialogs.advanced.compareItems.character")}</span>
            <select
              value={charName}
              onChange={(e) => setCharName(e.target.value)}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[var(--text-primary)] max-w-[140px]"
            >
              <option value="">{t("dialogs.advanced.compareItems.charDefault")}</option>
              {characters.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </label>

          {mode === "manufacturing" && (
            <>
              <RhineInput
                label="ME"
                type="number"
                min={0}
                max={10}
                value={me}
                onChange={(e) => setMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))}
                className="w-14"
              />
              <RhineInput
                label="TE"
                type="number"
                min={0}
                max={20}
                value={te}
                onChange={(e) => setTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))}
                className="w-14"
              />
            </>
          )}

          <RhineInput
            label={t("dialogs.advanced.compareItems.taxPercent")}
            type="number"
            step="0.1"
            min={0}
            max={100}
            value={tax}
            onChange={(e) => setTax(Math.min(100, Math.max(0, Number(e.target.value) || 0)))}
            className="w-16"
          />

          <div className="ml-auto">
            <RhineButton
              variant="primary"
              disabled={items.length === 0 || comparing}
              onClick={() => void runCompare()}
            >
              {comparing
                ? t("dialogs.advanced.compareItems.calculating")
                : t("dialogs.advanced.compareItems.startCompare")}
            </RhineButton>
          </div>
        </div>

        <CompareResultTable
          result={result}
          itemCount={items.length}
          bestId={bestId}
          onOpenRowMenu={setRowMenu}
        />
      </div>

      <RhineContextMenu
        open={Boolean(rowMenu)}
        x={rowMenu?.x ?? 0}
        y={rowMenu?.y ?? 0}
        onClose={() => setRowMenu(null)}
        items={
          rowMenu
            ? ([
                {
                  key: "copy-name",
                  label: t("dialogs.advanced.compareItems.copyNameLabel", {
                    name:
                      rowMenu.row.name.length > 14
                        ? `${rowMenu.row.name.slice(0, 14)}…`
                        : rowMenu.row.name,
                  }),
                  icon: "copy",
                  onClick: () => {
                    void copyToClipboard(rowMenu.row.name).then((ok) => {
                      if (ok) {
                        setStatusText(
                          t("dialogs.advanced.compareItems.nameCopied", { name: rowMenu.row.name })
                        );
                      }
                    });
                  },
                },
                {
                  key: "copy-id",
                  label: t("dialogs.advanced.compareItems.copyTypeIdLabel", {
                    id: rowMenu.row.type_id,
                  }),
                  icon: "copy",
                  onClick: () => {
                    void copyToClipboard(String(rowMenu.row.type_id)).then((ok) => {
                      if (ok) {
                        setStatusText(
                          t("dialogs.advanced.compareItems.typeIdCopied", { id: rowMenu.row.type_id })
                        );
                      }
                    });
                  },
                },
                {
                  key: "copy-row",
                  label: t("dialogs.advanced.compareItems.copyRowTsv"),
                  icon: "file-text",
                  disabled: !result,
                  onClick: () => {
                    if (!result) return;
                    const line = result.columns
                      .map((c) => formatCompareCell(c.key, rowMenu.row[c.key], t))
                      .join("\t");
                    void copyToClipboard(line).then((ok) => {
                      if (ok) {
                        setStatusText(
                          t("dialogs.advanced.compareItems.rowCopied", { name: rowMenu.row.name })
                        );
                      }
                    });
                  },
                },
                { key: "div-1", divider: true },
                {
                  key: "remove",
                  label: t("dialogs.advanced.compareItems.removeFromCompare"),
                  icon: "trash",
                  danger: true,
                  onClick: () => {
                    const tid = rowMenu.row.type_id;
                    setItems((prev) => prev.filter((x) => x.type_id !== tid));
                    setResult((prev) =>
                      prev ? { ...prev, rows: prev.rows.filter((r) => r.type_id !== tid) } : null
                    );
                    setStatusText(
                      t("dialogs.advanced.compareItems.removed", { name: rowMenu.row.name })
                    );
                  },
                },
              ] satisfies RhineMenuItem[])
            : []
        }
      />
    </RhineDialog>
  );
};
