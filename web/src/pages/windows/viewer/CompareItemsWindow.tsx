/**
 * 批量对比查看窗口（/window/compare）。
 */

import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiGet, apiSend, fmtIsk } from "../../../lib/api";
import { TRADE_HUBS } from "../../../theme/tokens";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton } from "../../../components/ui/RhineControls";
import { RhineContextMenu, type RhineMenuItem } from "../../../components/ui/RhineContextMenu";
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

const COMPARE_MODE_LABELS: { key: CompareMode; label: string }[] = [
  { key: "manufacturing", label: "制造" },
  { key: "trade", label: "贸易" },
  { key: "reaction", label: "反应" },
];

const COMPARE_STATUS_TEXT: Record<string, string> = {
  no_blueprint: "无蓝图",
  no_price: "无价格",
  no_materials: "无材料",
  no_depth: "市场无买单",
};

function formatCompareCell(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return key === "status" ? "正常" : "—";
  if (key === "status") return COMPARE_STATUS_TEXT[String(value)] ?? String(value);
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

  useEffect(() => {
    const kw = query.trim();
    if (!kw) {
      setHits([]);
      return;
    }
    const t = window.setTimeout(() => {
      void apiGet<SuggestItem[]>(`/api/query/suggest?q=${encodeURIComponent(kw)}&limit=12`)
        .then((res) => setHits(Array.isArray(res) ? res : []))
        .catch(() => setHits([]));
    }, 220);
    return () => window.clearTimeout(t);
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
    setComparing(true);
    setError("");
    setStatusText("正在计算对比结果...");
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
      setResult(res);
      const bestText = res.best ? ` · 最优项：${res.best.name}` : "";
      setStatusText(`对比完成：共 ${res.rows.length} 项（有效 ${res.valid_count} 项）${bestText}`);
    } catch (err) {
      setResult(null);
      setError(`对比计算失败：${String(err)}`);
      setStatusText("");
    } finally {
      setComparing(false);
    }
  }, [items, mode, hub, buyHub, sellHub, buySide, sellSide, charName, me, te, tax]);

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
    setStatusText("已导出 CSV 文件");
  };

  const bestId = result?.best?.type_id ?? null;

  return (
    <StandaloneToolWindowShell
      toolKey="compare"
      title="批量对比"
      subtitle={`${items.length} 项物品 · ${COMPARE_MODE_LABELS.find((m) => m.key === mode)?.label ?? mode}`}
      onRefresh={items.length > 0 ? () => void runCompare() : undefined}
      copyNotice={copyNotice}
      statusText={statusText || `已添加 ${items.length} 项物品`}
      footerActions={
        <>
          <RhineButton
            size="compact"
            disabled={!result?.csv_text}
            onClick={() => result?.csv_text && void copyText(result.csv_text, "全部 CSV")}
          >
            复制 CSV
          </RhineButton>
          <RhineButton size="compact" disabled={!result?.csv_text} onClick={handleDownloadCsv}>
            导出 CSV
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
              placeholder="搜索物品名称或 Type ID 加入对比..."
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
            添加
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
            清空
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
            {COMPARE_MODE_LABELS.map((m) => (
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
                {m.label}
              </button>
            ))}
          </div>

          {mode === "trade" ? (
            <>
              <select value={buyHub} onChange={(e) => setBuyHub(e.target.value)} className={INPUT_CLS}>
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>买: {h.name}</option>
                ))}
              </select>
              <select
                value={buySide}
                onChange={(e) => setBuySide(e.target.value === "buy" ? "buy" : "sell")}
                className={INPUT_CLS}
              >
                <option value="sell">卖单价</option>
                <option value="buy">买单价</option>
              </select>
              <select value={sellHub} onChange={(e) => setSellHub(e.target.value)} className={INPUT_CLS}>
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>卖: {h.name}</option>
                ))}
              </select>
              <select
                value={sellSide}
                onChange={(e) => setSellSide(e.target.value === "buy" ? "buy" : "sell")}
                className={INPUT_CLS}
              >
                <option value="sell">卖单价</option>
                <option value="buy">买单价</option>
              </select>
            </>
          ) : (
            <select value={hub} onChange={(e) => setHub(e.target.value)} className={INPUT_CLS}>
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>{h.label}</option>
              ))}
            </select>
          )}

          <select
            value={charName}
            onChange={(e) => setCharName(e.target.value)}
            className={`${INPUT_CLS} max-w-[140px]`}
          >
            <option value="">（默认角色）</option>
            {characters.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>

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
            <span>税%</span>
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
              {comparing ? "计算中..." : "开始对比"}
            </RhineButton>
          </div>
        </div>

        {error && (
          <div className="px-2.5 py-1.5 text-[var(--accent-red)] bg-[var(--accent-red)]/10 border border-[var(--accent-red)]/40 rounded-[2px]">
            {error}
          </div>
        )}

        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {!result ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              {items.length === 0 ? "添加物品后点击「开始对比」" : "点击「开始对比」生成横向对比矩阵"}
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
                {result.rows.map((row, idx) => {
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
                        const formatted = formatCompareCell(col.key, rawVal);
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
                                    最优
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
                  label: "复制名称",
                  icon: "copy",
                  onClick: () => void copyText(rowMenu.row.name),
                },
                {
                  key: "copy-id",
                  label: `复制 Type ID (${rowMenu.row.type_id})`,
                  icon: "copy",
                  onClick: () => void copyText(String(rowMenu.row.type_id)),
                },
                {
                  key: "copy-row",
                  label: "复制本行 TSV",
                  icon: "file-text",
                  disabled: !result,
                  onClick: () => {
                    if (!result) return;
                    const line = result.columns
                      .map((c) => formatCompareCell(c.key, rowMenu.row[c.key]))
                      .join("\t");
                    void copyText(line, `行 TSV: ${rowMenu.row.name}`);
                  },
                },
                {
                  key: "copy-csv",
                  label: "复制全部 CSV",
                  icon: "copy",
                  disabled: !result?.csv_text,
                  onClick: () => result?.csv_text && void copyText(result.csv_text, "全部 CSV"),
                },
                { key: "div", divider: true },
                {
                  key: "remove",
                  label: "移除",
                  danger: true,
                  onClick: () => {
                    const tid = rowMenu.row.type_id;
                    setItems((prev) => prev.filter((x) => x.type_id !== tid));
                    setResult((prev) =>
                      prev ? { ...prev, rows: prev.rows.filter((r) => r.type_id !== tid) } : null
                    );
                  },
                },
              ] satisfies RhineMenuItem[])
            : []
        }
      />
    </StandaloneToolWindowShell>
  );
};
