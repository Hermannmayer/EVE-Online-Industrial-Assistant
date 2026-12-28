/**
 * 批量对比查看窗口（/window/compare）。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { useSearchParams } from "react-router-dom";
import { apiGet, apiSend, fmtIsk } from "../../../lib/api";
import { TRADE_HUBS } from "../../../theme/tokens";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../../../components/ui/RhineContextMenu";
import { useTableVirtualizer } from "../../../components/table/useTableVirtualizer";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { INPUT_CLS } from "./helpers";
import type { SuggestItem } from "./types";

/* ============================================================================
 * 3. CompareItemsWindow (/window/compare?items=&mode=&hub=)
 * ========================================================================== */
type CompareMode = "manufacturing" | "trade" | "reaction";

interface CompareInputItem {
  type_id: number;
  name?: string;
}

interface CompareColumn {
  title: string;
  width: number;
  key: string;
}

interface CompareResultRow {
  type_id: number;
  name: string;
  icon_url?: string;
  status?: string;
  [key: string]: unknown;
}

interface CompareResponse {
  mode: CompareMode;
  hub: string;
  columns: CompareColumn[];
  rows: CompareResultRow[];
  valid_count: number;
  best: CompareResultRow | null;
  csv_text?: string;
}

const COMPARE_MODE_LABEL_KEYS: { key: CompareMode; labelKey: string }[] = [
  { key: "manufacturing", labelKey: "windows.viewer.compare.modes.manufacturing" },
  { key: "trade", labelKey: "windows.viewer.compare.modes.trade" },
  { key: "reaction", labelKey: "windows.viewer.compare.modes.reaction" },
];

const COMPARE_STATUS_KEYS: Record<string, string> = {
  no_blueprint: "windows.viewer.compare.status.noBlueprint",
  no_price: "windows.viewer.compare.status.noPrice",
  no_materials: "windows.viewer.compare.status.noMaterial",
  no_depth: "windows.viewer.compare.status.noDepth",
};

function formatCompareCell(key: string, value: unknown, t: TFunction): string {
  if (value === null || value === undefined || value === "") {
    return key === "status" ? t("windows.common.statusOk") : "—";
  }
  if (key === "status") {
    const statusKey = COMPARE_STATUS_KEYS[String(value)];
    return statusKey ? t(statusKey) : String(value);
  }
  if (key === "name") return String(value);
  if (typeof value === "number") {
    if (key === "margin") return `${value.toFixed(2)}%`;
    if (key === "score" || key === "runs_per_day") return value.toFixed(2);
    return fmtIsk(value, 2);
  }
  return String(value);
}

function parseCompareItemsParam(raw: string | null): CompareInputItem[] {
  if (!raw) return [];
  const trimmed = raw.trim();
  if (!trimmed) return [];
  try {
    const parsed = JSON.parse(trimmed);
    if (Array.isArray(parsed)) {
      return parsed
        .map((x): CompareInputItem | null => {
          if (typeof x === "number") return { type_id: x, name: `#${x}` };
          if (x && typeof x === "object" && "type_id" in x) {
            const tid = Number((x as { type_id: unknown }).type_id);
            const nm = String((x as { name?: unknown }).name ?? "");
            return Number.isFinite(tid) && tid > 0 ? { type_id: tid, name: nm || `#${tid}` } : null;
          }
          return null;
        })
        .filter((x): x is CompareInputItem => x !== null);
    }
  } catch {
    // fallback to comma-separated IDs
  }
  return trimmed
    .split(",")
    .map((s) => Number(s.trim()))
    .filter((n) => Number.isFinite(n) && n > 0)
    .map((tid) => ({ type_id: tid, name: `#${tid}` }));
}

export const CompareItemsWindow: React.FC = () => {
  const { t } = useTranslation();
  const [sp] = useSearchParams();
  const initialModeRaw = sp.get("mode");
  const initialMode: CompareMode =
    initialModeRaw === "trade" || initialModeRaw === "reaction" ? initialModeRaw : "manufacturing";
  const initialHub = sp.get("hub") || "Jita";
  const [items, setItems] = useState<CompareInputItem[]>(() => parseCompareItemsParam(sp.get("items")));
  const [mode, setMode] = useState<CompareMode>(initialMode);
  const [hub, setHub] = useState<string>(initialHub);
  const [buyHub, setBuyHub] = useState<string>(initialHub);
  const [sellHub, setSellHub] = useState<string>(initialHub);
  const [buySide, setBuySide] = useState<"buy" | "sell">("sell");
  const [sellSide, setSellSide] = useState<"buy" | "sell">("sell");
  const [characters, setCharacters] = useState<string[]>([]);
  const [charName, setCharName] = useState("");
  const [me, setMe] = useState(0);
  const [te, setTe] = useState(0);
  const [tax, setTax] = useState(0);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SuggestItem[]>([]);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState("");
  const [statusText, setStatusText] = useState("");
  const [result, setResult] = useState<CompareResponse | null>(null);
  const [rowMenu, setRowMenu] = useState<{ x: number; y: number; row: CompareResultRow } | null>(null);
  const { copyNotice, copyText } = useCopyFeedback();

  useEffect(() => {
    void apiGet<{ names?: string[] }>("/api/system/characters")
      .then((res) => {
        const names = Array.isArray(res.names) ? res.names : [];
        setCharacters(names);
        setCharName((prev) => (prev && names.includes(prev) ? prev : names[0] ?? ""));
      })
      .catch(() => setCharacters([]));
  }, []);

  const compareReqRef = useRef(0);

  useEffect(() => {
    const kw = query.trim();
    if (!kw) {
      setHits([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=12`)
        .then((res) => {
          if (!cancelled) setHits(Array.isArray(res) ? res : []);
        })
        .catch(() => {
          if (!cancelled) setHits([]);
        });
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query]);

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

  const runCompare = useCallback(async () => {
    if (items.length === 0) return;
    const reqId = ++compareReqRef.current;
    setComparing(true);
    setError("");
    setStatusText(t("windows.viewer.compare.calculating"));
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
      if (reqId !== compareReqRef.current) return;
      setResult(res);
      const bestText = res.best ? t("windows.viewer.compare.bestSuffix", { name: res.best.name }) : "";
      setStatusText(
        t("windows.viewer.compare.complete", { rows: res.rows.length, valid: res.valid_count }) + bestText
      );
    } catch (err) {
      if (reqId !== compareReqRef.current) return;
      setResult(null);
      setError(t("windows.viewer.compare.failed", { error: String(err) }));
      setStatusText("");
    } finally {
      if (reqId === compareReqRef.current) setComparing(false);
    }
  }, [items, mode, hub, buyHub, sellHub, buySide, sellSide, charName, me, te, tax, t]);

  useEffect(() => {
    if (items.length > 0 && !result && !comparing && sp.get("items")) {
      void runCompare();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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
    setStatusText(t("windows.viewer.compare.exported"));
  };

  const bestId = result?.best?.type_id ?? null;
  const activeMode = COMPARE_MODE_LABEL_KEYS.find((m) => m.key === mode);
  const modeLabel = activeMode ? t(activeMode.labelKey) : mode;
  const compareRows = result?.rows ?? [];
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(compareRows.length, { estimateSize: 32 });

  return (
    <StandaloneToolWindowShell
      toolKey="compare"
      title={t("windows.common.compareTitle")}
      subtitle={t("windows.viewer.compare.subtitle", { count: items.length, mode: modeLabel })}
      onRefresh={items.length > 0 ? () => void runCompare() : undefined}
      copyNotice={copyNotice}
      statusText={statusText || t("windows.viewer.compare.added", { count: items.length })}
      footerActions={
        <>
          <RhineButton
            size="compact"
            disabled={!result?.csv_text}
            onClick={() =>
              result?.csv_text && void copyText(result.csv_text, t("windows.viewer.compare.allCsvLabel"))
            }
          >
            {t("windows.common.copyCsv")}
          </RhineButton>
          <RhineButton size="compact" disabled={!result?.csv_text} onClick={handleDownloadCsv}>
            {t("windows.common.exportCsv")}
          </RhineButton>
        </>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2 text-[12px]">
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && hits.length > 0) addItem(hits[0]);
              }}
              placeholder={t("windows.viewer.compare.searchPlaceholder")}
              className={`${INPUT_CLS} w-full`}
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
                    <span className="truncate text-[var(--text-bright)]">
                      {h.zh_name || h.name || h.en_name}
                    </span>
                    <span className="font-mono text-[10px] text-[var(--text-secondary)]">#{h.type_id}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
          <RhineButton size="compact" variant="primary" disabled={hits.length === 0} onClick={() => hits[0] && addItem(hits[0])}>
            {t("windows.common.add")}
          </RhineButton>
          <RhineButton
            size="compact"
            disabled={items.length === 0}
            onClick={() => {
              setItems([]);
              setResult(null);
              setStatusText("");
            }}
          >
            {t("windows.common.clear")}
          </RhineButton>
        </div>

        {items.length > 0 && (
          <div className="flex flex-wrap gap-1.5 p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] max-h-20 overflow-auto">
            {items.map((it, idx) => (
              <span
                key={it.type_id}
                className="inline-flex items-center gap-1 px-2 py-0.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[11px]"
              >
                <span className="text-[var(--text-secondary)]">{idx + 1}.</span>
                <span className="truncate max-w-[160px]">{it.name || `#${it.type_id}`}</span>
                <button
                  type="button"
                  onClick={() => setItems((prev) => prev.filter((x) => x.type_id !== it.type_id))}
                  className="ml-0.5 text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}

        <div className="flex items-center gap-2 flex-wrap p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
            {COMPARE_MODE_LABEL_KEYS.map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => {
                  setMode(m.key);
                  setResult(null);
                }}
                className={`px-2.5 py-1 text-[11px] cursor-pointer ${
                  mode === m.key
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                }`}
              >
                {t(m.labelKey)}
              </button>
            ))}
          </div>

          {mode === "trade" ? (
            <>
              <RhineSelect
                size="compact"
                value={buyHub}
                onChange={setBuyHub}
                options={TRADE_HUBS.map((h) => ({
                  value: h.name,
                  label: t("windows.viewer.compare.buyHub", { hub: h.name }),
                }))}
                className="min-w-[116px]"
              />
              <RhineSelect
                size="compact"
                value={buySide}
                onChange={(val) => setBuySide(val === "buy" ? "buy" : "sell")}
                options={[
                  { value: "sell", label: t("windows.viewer.compare.sellPrice") },
                  { value: "buy", label: t("windows.viewer.compare.buyPrice") },
                ]}
                className="w-[82px]"
              />
              <RhineSelect
                size="compact"
                value={sellHub}
                onChange={setSellHub}
                options={TRADE_HUBS.map((h) => ({
                  value: h.name,
                  label: t("windows.viewer.compare.sellHub", { hub: h.name }),
                }))}
                className="min-w-[116px]"
              />
              <RhineSelect
                size="compact"
                value={sellSide}
                onChange={(val) => setSellSide(val === "buy" ? "buy" : "sell")}
                options={[
                  { value: "sell", label: t("windows.viewer.compare.sellPrice") },
                  { value: "buy", label: t("windows.viewer.compare.buyPrice") },
                ]}
                className="w-[82px]"
              />
            </>
          ) : (
            <RhineSelect
              size="compact"
              value={hub}
              onChange={setHub}
              options={TRADE_HUBS.map((h) => ({
                value: h.name,
                label: t(`windows.common.hubs.${h.name}`, { defaultValue: h.label }),
              }))}
              className="min-w-[116px]"
            />
          )}

          <RhineSelect
            size="compact"
            value={charName}
            onChange={setCharName}
            options={[
              { value: "", label: t("windows.viewer.compare.defaultCharacter") },
              ...characters.map((c) => ({ value: c, label: c })),
            ]}
            className="min-w-[110px] max-w-[140px]"
          />

          {mode === "manufacturing" && (
            <>
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>ME</span>
                <input
                  type="number"
                  min={0}
                  max={10}
                  value={me}
                  onChange={(e) => setMe(Math.min(10, Math.max(0, Number(e.target.value) || 0)))}
                  className={`${INPUT_CLS} w-14 font-mono`}
                />
              </label>
              <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
                <span>TE</span>
                <input
                  type="number"
                  min={0}
                  max={20}
                  value={te}
                  onChange={(e) => setTe(Math.min(20, Math.max(0, Number(e.target.value) || 0)))}
                  className={`${INPUT_CLS} w-14 font-mono`}
                />
              </label>
            </>
          )}

          <label className="inline-flex items-center gap-1 text-[11px] text-[var(--text-secondary)]">
            <span>{t("windows.viewer.compare.tax")}</span>
            <input
              type="number"
              step="0.1"
              min={0}
              max={100}
              value={tax}
              onChange={(e) => setTax(Math.min(100, Math.max(0, Number(e.target.value) || 0)))}
              className={`${INPUT_CLS} w-16 font-mono`}
            />
          </label>

          <div className="ml-auto">
            <RhineButton size="compact" variant="primary" disabled={items.length === 0 || comparing} onClick={() => void runCompare()}>
              {comparing ? t("windows.common.calculating") : t("windows.viewer.compare.start")}
            </RhineButton>
          </div>
        </div>

        {error && (
          <div className="px-2.5 py-1.5 text-[var(--accent-red)] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px]">
            {error}
          </div>
        )}

        <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {!result ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              {items.length === 0
                ? t("windows.viewer.compare.emptyNoItems")
                : t("windows.viewer.compare.emptyPrompt")}
            </div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  {result.columns.map((col) => (
                    <th
                      key={col.key}
                      className={`px-2.5 py-1.5 whitespace-nowrap ${
                        col.key === "name" ? "text-left min-w-[180px]" : "text-right"
                      }`}
                    >
                      {col.title}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {topPad > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={result.columns.length} style={{ height: topPad, padding: 0, border: 0 }} />
                  </tr>
                )}
                {indices.map((idx) => {
                  const row = compareRows[idx];
                  const isBest = bestId !== null && row.type_id === bestId && !row.status;
                  return (
                    <tr
                      key={row.type_id}
                      onContextMenu={(ev) => {
                        ev.preventDefault();
                        setRowMenu({ x: ev.clientX, y: ev.clientY, row });
                      }}
                      className={`border-b border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)] ${
                        isBest ? "bg-[var(--accent-green)]/12" : idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""
                      }`}
                    >
                      {result.columns.map((col) => {
                        const rawVal = row[col.key];
                        const formatted = formatCompareCell(col.key, rawVal, t);
                        if (col.key === "name") {
                          return (
                            <td
                              key={col.key}
                              className="px-2.5 py-1.5 cursor-pointer"
                              onDoubleClick={() => void copyText(row.name)}
                            >
                              <div className="flex items-center gap-2 min-w-0">
                                <ItemIcon typeId={row.type_id} url={row.icon_url} size={18} />
                                <span className="truncate text-[var(--text-bright)] font-medium">{row.name}</span>
                                {isBest && (
                                  <span className="px-1.5 py-0.5 text-[10px] rounded-[2px] bg-[var(--accent-green)]/20 text-[var(--accent-green)]">
                                    {t("windows.viewer.compare.bestBadge")}
                                  </span>
                                )}
                              </div>
                            </td>
                          );
                        }
                        const isProfitCol = col.key === "profit" || col.key === "gross_profit" || col.key === "margin";
                        const numVal = typeof rawVal === "number" ? rawVal : null;
                        const colorCls =
                          isProfitCol && numVal !== null
                            ? numVal > 0
                              ? "text-[var(--accent-green)]"
                              : numVal < 0
                              ? "text-[var(--accent-red)]"
                              : "text-[var(--text-primary)]"
                            : col.key === "status" && rawVal
                            ? "text-[var(--accent-yellow)]"
                            : "text-[var(--text-primary)]";
                        return (
                          <td
                            key={col.key}
                            className={`px-2.5 py-1.5 text-right font-mono tabular-nums whitespace-nowrap cursor-pointer ${colorCls}`}
                            onDoubleClick={() => void copyText(formatted)}
                          >
                            {formatted}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
                {bottomPad > 0 && (
                  <tr aria-hidden="true">
                    <td colSpan={result.columns.length} style={{ height: bottomPad, padding: 0, border: 0 }} />
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </div>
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
                  label: t("windows.common.copyName"),
                  icon: "copy",
                  onClick: () => void copyText(rowMenu.row.name),
                },
                {
                  key: "copy-id",
                  label: t("windows.viewer.compare.copyTypeId", { id: rowMenu.row.type_id }),
                  icon: "copy",
                  onClick: () => void copyText(String(rowMenu.row.type_id)),
                },
                {
                  key: "copy-row",
                  label: t("windows.viewer.compare.copyRowTsv"),
                  icon: "file-text",
                  disabled: !result,
                  onClick: () => {
                    if (!result) return;
                    const line = result.columns
                      .map((c) => formatCompareCell(c.key, rowMenu.row[c.key], t))
                      .join("\t");
                    void copyText(line, t("windows.viewer.compare.rowTsvLabel", { name: rowMenu.row.name }));
                  },
                },
                {
                  key: "copy-csv",
                  label: t("windows.viewer.compare.copyAllCsv"),
                  icon: "copy",
                  disabled: !result?.csv_text,
                  onClick: () =>
                    result?.csv_text &&
                    void copyText(result.csv_text, t("windows.viewer.compare.allCsvLabel")),
                },
                { key: "div", divider: true },
                {
                  key: "remove",
                  label: t("windows.common.remove"),
                  danger: true,
                  onClick: () => {
                    const tid = rowMenu.row.type_id;
                    setItems((prev) => prev.filter((x) => x.type_id !== tid));
                    setResult((prev) => {
                      if (!prev) return null;
                      const nextRows = prev.rows.filter((r) => r.type_id !== tid);
                      const validRows = nextRows.filter((r) => !r.status);
                      const metricKey = prev.mode === "trade" ? "gross_profit" : "profit";
                      const nextBest =
                        validRows.length > 0
                          ? validRows.reduce((a, b) => (Number(b[metricKey] ?? 0) > Number(a[metricKey] ?? 0) ? b : a))
                          : null;
                      const csvEscape = (v: unknown) => {
                        const s = v === null || v === undefined ? "" : typeof v === "number" ? v.toFixed(2) : String(v);
                        return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
                      };
                      const nextCsvRows = nextRows.map((r) => prev.columns.map((c) => csvEscape(r[c.key])));
                      const nextCsvText = [
                        prev.columns.map((c) => csvEscape(c.title)).join(","),
                        ...nextCsvRows.map((line) => line.join(",")),
                      ].join("\r\n");
                      return {
                        ...prev,
                        rows: nextRows,
                        valid_count: validRows.length,
                        best: nextBest,
                        csv_text: nextCsvText,
                      };
                    });
                  },
                },
              ] satisfies RhineMenuItem[])
            : []
        }
      />
    </StandaloneToolWindowShell>
  );
};
