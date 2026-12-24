/**
 * 估价页 EstimatePage：对照 ui_qml/qml/pages/EstimatePage.qml 4 段布局与精确 8 列复刻，
 * 对接 /api/estimate/{parse,recalc,add-to-hangar}，按 row_index 定位行内编辑并默认买价入库。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { apiGet, apiSend } from "../../lib/api";
import { copyToClipboard, readFromClipboard } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineBadge, RhineButton, RhineCard, RhineInput } from "../../components/ui/RhineControls";
import { RhineDialog } from "../../components/ui/RhineDialog";
import { RhineDataTable } from "../../components/table/RhineDataTable";
import { useShellStore } from "../../stores/useShellStore";

interface EstimateRow {
  row_index: number;
  matched: boolean;
  selected: boolean;
  type_id: number | null;
  name: string;
  raw_name: string;
  en_name: string;
  qty: number;
  unit_volume: number;
  volume: number;
  portion_size: number;
  refine_batches: number;
  sell_price: number;
  buy_price: number;
  unit_price: number;
  sell_unit: number;
  buy_unit: number;
  avg_unit: number;
  sell_total: number;
  buy_total: number;
  avg_total: number;
  custom_price: number | null;
  custom_total: number | null;
  refine_value: number | null;
  refine_yield: number | null;
  is_ore: boolean;
  ore_skill_name: string;
  me: number;
  te: number;
}

interface EstimateTotals {
  volume: number;
  sell: number;
  buy: number;
  avg: number;
  refine: number;
  row_count: number;
  matched_count: number;
  unmatched_count: number;
  refinable_count: number;
}

interface EstimateApiResp {
  hub: string;
  region: string;
  region_id: number;
  discount: number;
  char_name: string;
  characters: string[];
  refine_mode: string;
  is_player_facility: boolean;
  refine_failed: number;
  items: EstimateRow[];
  unmatched: string[];
  totals: EstimateTotals;
  selected_totals: EstimateTotals;
}

interface HangarOption {
  id: number;
  name: string;
}

interface CharactersResp {
  names?: string[];
  data?: { current?: string };
}

const REFINE_MODES = [
  { label: "空间站", isPlayer: false },
  { label: "玩家设施", isPlayer: true },
] as const;

const EMPTY_TOTALS: EstimateTotals = {
  volume: 0,
  sell: 0,
  buy: 0,
  avg: 0,
  refine: 0,
  row_count: 0,
  matched_count: 0,
  unmatched_count: 0,
  refinable_count: 0,
};

const PENDING_QUERY_KEY = "eve_pending_query_item";

function fmtExact(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return Number(value).toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function fmtInt(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return Math.round(Number(value)).toLocaleString("zh-CN");
}

function EstimateIconCell({
  typeId,
  matched,
  selected,
  onToggleSelect,
}: {
  typeId: number | null;
  matched: boolean;
  selected: boolean;
  onToggleSelect: () => void;
}) {
  const [broken, setBroken] = useState(false);

  return (
    <div className="relative flex items-center justify-center w-full h-full group">
      {matched && typeId && !broken ? (
        <img
          src={`/api/icons/${typeId}.png`}
          alt=""
          className={`w-7 h-7 object-contain select-none ${selected ? "" : "opacity-40 grayscale"}`}
          onError={() => setBroken(true)}
        />
      ) : (
        <span
          className={`w-6 h-6 inline-flex items-center justify-center rounded-[2px] border text-[11px] font-mono ${
            matched
              ? "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface-light)]"
              : "border-[var(--accent-yellow)]/70 text-[var(--accent-yellow)] bg-[var(--accent-yellow)]/15"
          }`}
        >
          {matched ? "•" : "?"}
        </span>
      )}
      {matched && (
        <input
          type="checkbox"
          checked={selected}
          onChange={onToggleSelect}
          onClick={(e) => e.stopPropagation()}
          title={selected ? "取消勾选（不入库/不计入已选汇总）" : "勾选此行"}
          className={`absolute left-0.5 top-0.5 w-3 h-3 accent-[var(--primary)] cursor-pointer transition-opacity ${
            selected ? "opacity-0 group-hover:opacity-100" : "opacity-100"
          }`}
        />
      )}
    </div>
  );
}

export const EstimatePage: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const setNav = useShellStore((s) => s.setNav);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);
  const askAi = useShellStore((s) => s.askAi);
  const cfgEventTick = useShellStore(
    (s) => (s.eventVersion.hangar_config_changed || 0) + (s.eventVersion.char_config_changed || 0)
  );
  const pricesTick = useShellStore((s) => s.eventVersion.prices_updated || 0);
  const prevCfgTick = useRef(cfgEventTick);
  const prevPricesTick = useRef(pricesTick);

  const [hub, setHub] = useState("Jita");
  const [discount, setDiscount] = useState(1.0);
  const [characters, setCharacters] = useState<string[]>([]);
  const [charName, setCharName] = useState("");
  const [isPlayerFacility, setIsPlayerFacility] = useState(false);

  const [pasteOpen, setPasteOpen] = useState(false);
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<EstimateRow[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [totals, setTotals] = useState<EstimateTotals>(EMPTY_TOTALS);
  const [selectedTotals, setSelectedTotals] = useState<EstimateTotals>(EMPTY_TOTALS);
  const [refineFailed, setRefineFailed] = useState(0);
  const [loading, setLoading] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");

  const [editingRowIndex, setEditingRowIndex] = useState<number | null>(null);
  const [editingQty, setEditingQty] = useState("");

  const [bpDialogRow, setBpDialogRow] = useState<EstimateRow | null>(null);
  const [bpMe, setBpMe] = useState(0);
  const [bpTe, setBpTe] = useState(0);

  const [priceDialogRow, setPriceDialogRow] = useState<EstimateRow | null>(null);
  const [customPriceInput, setCustomPriceInput] = useState("");

  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [targetHangarId, setTargetHangarId] = useState<number>(0);
  const [priceBasis, setPriceBasis] = useState<"buy" | "sell" | "avg">("buy");
  const [hangarModalOpen, setHangarModalOpen] = useState(false);
  const [addingToHangar, setAddingToHangar] = useState(false);

  const rowsRef = useRef(rows);
  rowsRef.current = rows;
  const paramsRef = useRef({ hub, discount, charName, isPlayerFacility });
  paramsRef.current = { hub, discount, charName, isPlayerFacility };

  const applyResponse = useCallback((res: EstimateApiResp) => {
    setRows(res.items || []);
    setUnmatched(res.unmatched || []);
    setTotals(res.totals || EMPTY_TOTALS);
    setSelectedTotals(res.selected_totals || res.totals || EMPTY_TOTALS);
    setRefineFailed(Number(res.refine_failed || 0));
    if (Array.isArray(res.characters) && res.characters.length > 0) {
      setCharacters(res.characters);
    }
    if (res.char_name) {
      setCharName(res.char_name);
    }
  }, []);

  const loadHangars = useCallback(() => {
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => {
        const list = res.items || [];
        setHangars(list);
        setTargetHangarId((cur) => (list.some((h) => h.id === cur) ? cur : list[0]?.id ?? 0));
      })
      .catch(() => {});
  }, []);

  const loadCharacters = useCallback(() => {
    void apiGet<CharactersResp>("/api/system/characters")
      .then((res) => {
        const names = Array.isArray(res.names) ? res.names : [];
        if (names.length > 0) {
          setCharacters(names);
          const cur = res.data?.current;
          setCharName((prev) => (prev && names.includes(prev) ? prev : cur && names.includes(cur) ? cur : names[0]));
        }
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadHangars();
    loadCharacters();
  }, [loadHangars, loadCharacters]);

  useEffect(() => {
    if (prevCfgTick.current === cfgEventTick) return;
    prevCfgTick.current = cfgEventTick;
    loadHangars();
    loadCharacters();
  }, [cfgEventTick, loadHangars, loadCharacters]);

  const recalcRows = useCallback(
    async (
      nextRows: EstimateRow[],
      overrides?: {
        hub?: string;
        discount?: number;
        charName?: string;
        isPlayerFacility?: boolean;
        refreshPrices?: boolean;
        quiet?: boolean;
      }
    ) => {
      if (nextRows.length === 0) {
        setRows([]);
        setUnmatched([]);
        setTotals(EMPTY_TOTALS);
        setSelectedTotals(EMPTY_TOTALS);
        setRefineFailed(0);
        return;
      }
      const cur = paramsRef.current;
      const nextHub = overrides?.hub ?? cur.hub;
      const nextDiscount = overrides?.discount ?? cur.discount;
      const nextChar = overrides?.charName ?? cur.charName;
      const nextFacility = overrides?.isPlayerFacility ?? cur.isPlayerFacility;
      const refreshPrices = overrides?.refreshPrices ?? true;

      setLoading(true);
      try {
        const res = await apiSend<EstimateApiResp>("POST", "/api/estimate/recalc", {
          items: nextRows,
          hub: nextHub,
          discount: nextDiscount,
          char_name: nextChar,
          is_player_facility: nextFacility,
          refresh_prices: refreshPrices,
        });
        applyResponse(res);
        if (!overrides?.quiet) {
          setStatusMsg(
            `已按 ${res.hub} · 折扣 ${res.discount.toFixed(2)} · ${res.refine_mode} 重算 ${res.totals.row_count} 行`
          );
        }
      } catch (err) {
        pushToast("重算失败", String(err), "error");
      } finally {
        setLoading(false);
      }
    },
    [applyResponse, pushToast]
  );

  useEffect(() => {
    if (prevPricesTick.current === pricesTick) return;
    prevPricesTick.current = pricesTick;
    if (rowsRef.current.length === 0) return;
    void recalcRows(rowsRef.current, { refreshPrices: true, quiet: true });
  }, [pricesTick, recalcRows]);

  const runParse = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) {
      setPasteOpen(true);
      pushToast("剪贴板为空", "请在展开的粘贴框中输入游戏物品清单", "warning");
      return;
    }
    setLoading(true);
    try {
      const res = await apiSend<EstimateApiResp>("POST", "/api/estimate/parse", {
        text: trimmed,
        hub,
        discount,
        char_name: charName,
        is_player_facility: isPlayerFacility,
      });
      applyResponse(res);
      setPasteOpen(false);
      setStatusMsg(
        `已识别 ${res.totals.matched_count} 项` +
          (res.unmatched.length > 0 ? `，未匹配 ${res.unmatched.length} 项` : "") +
          (res.refine_failed > 0 ? `，精炼计算失败 ${res.refine_failed} 项` : "")
      );
      pushToast("估价完成", `共 ${res.items.length} 行（已匹配 ${res.totals.matched_count} 行）`, "success");
    } catch (err) {
      pushToast("估价失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  };

  const handlePasteFromClipboard = async () => {
    const clip = await readFromClipboard();
    if (clip && clip.trim()) {
      setRawText(clip);
      await runParse(clip);
    } else if (rawText.trim()) {
      await runParse(rawText);
    } else {
      setPasteOpen(true);
      pushToast("无法读取剪贴板", "请在展开的粘贴框中按 Ctrl+V 手动粘贴", "info");
    }
  };

  const clearAll = () => {
    setRows([]);
    setUnmatched([]);
    setTotals(EMPTY_TOTALS);
    setSelectedTotals(EMPTY_TOTALS);
    setRefineFailed(0);
    setRawText("");
    setEditingRowIndex(null);
    setStatusMsg("");
  };

  const updateRowAndRecalc = (rowIndex: number, updater: (r: EstimateRow) => EstimateRow, refreshPrices = false) => {
    const nextRows = rowsRef.current.map((r) => (r.row_index === rowIndex ? updater(r) : r));
    setRows(nextRows);
    void recalcRows(nextRows, { refreshPrices, quiet: true });
  };

  const commitQtyEdit = (rowIndex: number) => {
    const parsed = Math.floor(Number(String(editingQty).replace(/,/g, "")));
    const safeQty = Number.isFinite(parsed) && parsed >= 1 ? parsed : 1;
    setEditingRowIndex(null);
    const target = rowsRef.current.find((r) => r.row_index === rowIndex);
    if (!target || target.qty === safeQty) return;
    updateRowAndRecalc(rowIndex, (r) => ({ ...r, qty: safeQty }), false);
  };

  const removeRowByIndex = (rowIndex: number) => {
    const nextRows = rowsRef.current.filter((r) => r.row_index !== rowIndex);
    if (editingRowIndex === rowIndex) setEditingRowIndex(null);
    setRows(nextRows);
    void recalcRows(nextRows, { refreshPrices: false, quiet: true });
  };

  const handleToggleSelectAll = () => {
    const matchedRows = rows.filter((r) => r.matched);
    if (matchedRows.length === 0) return;
    const allSelected = matchedRows.every((r) => r.selected);
    const nextRows = rows.map((r) => (r.matched ? { ...r, selected: !allSelected } : r));
    setRows(nextRows);
    void recalcRows(nextRows, { refreshPrices: false, quiet: true });
  };

  const handleAddToWatchlist = async (row: EstimateRow) => {
    if (!row.matched || !row.type_id) return;
    try {
      await apiSend("POST", "/api/pulse/watchlist", {
        type_id: row.type_id,
        region: hub,
        note: "来自估价页",
      });
      pushToast("已加入关注", `${row.name} (${hub})`, "success");
    } catch (err) {
      pushToast("加入关注失败", String(err), "error");
    }
  };

  const handleJumpDetail = (row: EstimateRow) => {
    if (!row.matched || !row.type_id) return;
    try {
      sessionStorage.setItem(PENDING_QUERY_KEY, String(row.type_id));
    } catch {
      // ignore storage failure
    }
    setNav("query");
  };

  const handleConfirmAddToHangar = async () => {
    if (!targetHangarId) {
      pushToast("未选择机库", "请先选择目标机库", "warning");
      return;
    }
    const eligible = rows.filter((r) => r.matched && r.selected);
    if (eligible.length === 0) {
      pushToast("无可入库物品", "请至少勾选一条已匹配的物品行", "warning");
      return;
    }
    setAddingToHangar(true);
    try {
      const res = await apiSend<{ added: number; skipped: number; price_basis: string }>(
        "POST",
        "/api/estimate/add-to-hangar",
        {
          hangar_id: targetHangarId,
          price_basis: priceBasis,
          discount,
          items: rows,
        }
      );
      const hName = hangars.find((h) => h.id === targetHangarId)?.name ?? String(targetHangarId);
      const basisLabel = priceBasis === "buy" ? "买价" : priceBasis === "sell" ? "卖价" : "均价";
      pushToast(
        "入库成功",
        `按${basisLabel}写入 ${res.added} 项至「${hName}」` + (res.skipped > 0 ? `（跳过 ${res.skipped} 项）` : ""),
        "success"
      );
      setHangarModalOpen(false);
    } catch (err) {
      pushToast("入库失败", String(err), "error");
    } finally {
      setAddingToHangar(false);
    }
  };

  const matchedCount = useMemo(() => rows.filter((r) => r.matched).length, [rows]);
  const selectedCount = useMemo(() => rows.filter((r) => r.matched && r.selected).length, [rows]);
  const displayTotals = selectedCount > 0 && selectedCount < matchedCount ? selectedTotals : totals;

  const columns = useMemo<ColumnDef<EstimateRow, unknown>[]>(
    () => [
      {
        id: "icon",
        header: "图标",
        size: 50,
        enableSorting: false,
        meta: { align: "center" },
        cell: (c) => {
          const row = c.row.original;
          return (
            <EstimateIconCell
              typeId={row.type_id}
              matched={row.matched}
              selected={row.selected}
              onToggleSelect={() =>
                updateRowAndRecalc(row.row_index, (r) => ({ ...r, selected: !r.selected }), false)
              }
            />
          );
        },
      },
      {
        id: "name",
        header: "名字",
        accessorKey: "name",
        size: 160,
        meta: {
          stretch: true,
          tooltip: (row) => {
            if (!row.matched) return `未匹配原始文本：${row.raw_name}`;
            const parts = [row.name];
            if (row.en_name && row.en_name !== row.name) parts.push(row.en_name);
            if (row.type_id) parts.push(`#${row.type_id}`);
            if (row.me || row.te) parts.push(`ME${row.me}/TE${row.te}`);
            if (row.custom_price !== null) parts.push(`自定义单价 ${fmtExact(row.custom_price)}`);
            return parts.join(" · ");
          },
        },
        cell: (c) => {
          const row = c.row.original;
          return (
            <div className={`flex items-center gap-1.5 min-w-0 ${!row.selected && row.matched ? "opacity-55" : ""}`}>
              <span
                className={`truncate ${
                  !row.matched
                    ? "text-[var(--accent-yellow)]"
                    : !row.selected
                    ? "line-through text-[var(--text-secondary)]"
                    : "text-[var(--text-primary)]"
                }`}
              >
                {row.name}
              </span>
              {!row.matched && (
                <span className="shrink-0 px-1 py-0 text-[10px] rounded-[2px] border border-[var(--accent-yellow)]/60 text-[var(--accent-yellow)] bg-[var(--accent-yellow)]/10">
                  未匹配
                </span>
              )}
              {(row.me > 0 || row.te > 0) && (
                <span className="shrink-0 px-1 py-0 text-[10px] rounded-[2px] border border-[var(--accent-cyan)]/50 text-[var(--accent-cyan)] bg-[var(--accent-cyan)]/10 tabular-nums">
                  {row.me}/{row.te}
                </span>
              )}
              {row.custom_price !== null && (
                <span className="shrink-0 px-1 py-0 text-[10px] rounded-[2px] border border-[var(--primary)]/60 text-[var(--primary)] bg-[var(--primary)]/10">
                  改价
                </span>
              )}
            </div>
          );
        },
      },
      {
        id: "qty",
        header: "数量",
        accessorKey: "qty",
        size: 70,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const row = c.row.original;
          if (editingRowIndex === row.row_index) {
            return (
              <input
                type="number"
                min={1}
                autoFocus
                value={editingQty}
                onChange={(e) => setEditingQty(e.target.value)}
                onBlur={() => commitQtyEdit(row.row_index)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") commitQtyEdit(row.row_index);
                  if (e.key === "Escape") setEditingRowIndex(null);
                }}
                onClick={(e) => e.stopPropagation()}
                className="w-full max-w-[66px] bg-[var(--bg-dark)] border border-[var(--primary)] rounded-[2px] px-1 text-[12px] text-right tabular-nums outline-none"
              />
            );
          }
          return (
            <span
              className="inline-block w-full text-right tabular-nums cursor-text hover:text-[var(--primary)]"
              onDoubleClick={(e) => {
                e.stopPropagation();
                setEditingRowIndex(row.row_index);
                setEditingQty(String(row.qty));
              }}
              title="双击编辑数量"
            >
              {fmtInt(row.qty)}
            </span>
          );
        },
      },
      {
        id: "unit_price",
        header: "单价",
        accessorKey: "unit_price",
        size: 110,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (row) =>
            !row.matched
              ? "未匹配物品无报价"
              : row.custom_price !== null
              ? `自定义单价：${fmtExact(row.custom_price)}（原卖单价 ${fmtExact(row.sell_unit)}）`
              : `卖单价：${fmtExact(row.sell_unit)} / 买单价：${fmtExact(row.buy_unit)}`,
        },
        cell: (c) => {
          const row = c.row.original;
          if (!row.matched) return <span className="text-[var(--text-secondary)]">—</span>;
          return (
            <span className={`tabular-nums ${row.custom_price !== null ? "text-[var(--accent-yellow)] font-medium" : "text-[var(--accent-green)]"}`}>
              {fmtExact(row.unit_price)}
            </span>
          );
        },
      },
      {
        id: "sell_total",
        header: "卖价合计",
        accessorKey: "sell_total",
        size: 120,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const row = c.row.original;
          if (!row.matched) return <span className="text-[var(--text-secondary)]">—</span>;
          return <span className="tabular-nums text-[var(--accent-green)]">{fmtExact(row.sell_total)}</span>;
        },
      },
      {
        id: "buy_total",
        header: "买价合计",
        accessorKey: "buy_total",
        size: 120,
        meta: { align: "right", numeric: true },
        cell: (c) => {
          const row = c.row.original;
          if (!row.matched) return <span className="text-[var(--text-secondary)]">—</span>;
          return <span className="tabular-nums text-[var(--accent-red)]">{fmtExact(row.buy_total)}</span>;
        },
      },
      {
        id: "volume",
        header: "体积 m³",
        accessorKey: "volume",
        size: 80,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (row) => `单件体积 ${fmtExact(row.unit_volume)} m³`,
        },
        cell: (c) => <span className="tabular-nums">{fmtExact(c.getValue() as number)}</span>,
      },
      {
        id: "refine_value",
        header: "精炼价值",
        accessorKey: "refine_value",
        size: 120,
        meta: {
          align: "right",
          numeric: true,
          tooltip: (row) => {
            if (!row.matched || row.refine_value === null) return "该物品不可精炼";
            const bits = [`精炼批次 ${fmtInt(row.refine_batches)} (每批 ${fmtInt(row.portion_size)})`];
            if (row.refine_yield !== null) bits.push(`产率 ${(row.refine_yield * 100).toFixed(2)}%`);
            if (row.is_ore && row.ore_skill_name) bits.push(`矿石技能：${row.ore_skill_name}`);
            return bits.join(" · ");
          },
        },
        cell: (c) => {
          const row = c.row.original;
          if (!row.matched || row.refine_value === null) {
            return <span className="text-[var(--text-secondary)]">—</span>;
          }
          return <span className="tabular-nums text-[var(--text-primary)]">{fmtExact(row.refine_value)}</span>;
        },
      },
    ],
    [editingRowIndex, editingQty, recalcRows]
  );

  const copyTotalValue = (mode: "sell" | "buy") => {
    const val = mode === "sell" ? displayTotals.sell : displayTotals.buy;
    const text = fmtExact(val);
    void copyToClipboard(text);
    pushToast("已复制合计", `${mode === "sell" ? "卖价合计" : "买价合计"}：${text} ISK`, "success");
  };

  const handleAskAiEstimate = () => {
    const matchedRows = rows.filter((r) => r.matched);
    const checkedMatched = matchedRows.filter((r) => r.selected);
    const targetRows = checkedMatched.length > 0 ? checkedMatched : matchedRows;
    if (targetRows.length === 0) {
      pushToast("提示", "当前没有已匹配的估价条目", "info");
      return;
    }
    const itemsSummary = targetRows.slice(0, 25).map((r) => ({
      type_id: r.type_id,
      name: r.name,
      qty: r.qty,
      sell_total: r.sell_total,
      buy_total: r.buy_total,
      refine_value: r.refine_value,
      volume: r.volume,
    }));
    const previewNames = targetRows
      .slice(0, 5)
      .map((r) => `${r.name}×${r.qty}`)
      .join("、");
    addAiContextPill({
      id: `estimate:${hub}:${targetRows.length}`,
      label: `估价：${targetRows.length} 项 (${hub})`,
      type: "estimate",
      data: {
        hub,
        discount,
        char_name: charName,
        is_player_facility: isPlayerFacility,
        item_count: targetRows.length,
        sell_total: displayTotals.sell,
        buy_total: displayTotals.buy,
        volume: displayTotals.volume,
        items: itemsSummary,
      },
    });
    askAi(
      `请调用 estimate.analyze 分析当前估价列表（价格中心 ${hub}，折扣 ${discount}，共 ${targetRows.length} 项${
        previewNames ? `：${previewNames}${targetRows.length > 5 ? " 等" : ""}` : ""
      }），按直卖/化矿/自制/跨区运卖给出分流处置建议，并在合适时生成 plan_create_custom 或 trade_cart_apply 提案。`
    );
  };

  return (
    <div className="flex flex-col w-full h-full p-2.5 gap-2 min-h-0">
      {/* ── 段 1：工具栏（两行三组，1:1 对齐 EstimatePage.qml）── */}
      <div className="shrink-0 flex flex-col gap-1.5">
        {/* 行 1：数据进出 + 取价口径 */}
        <div className="flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <RhineButton
              size="large"
              variant="primary"
              disabled={loading}
              onClick={() => void handlePasteFromClipboard()}
            >
              {loading ? "计算中..." : "粘贴剪贴板"}
            </RhineButton>
            <RhineButton
              disabled={rows.length === 0}
              onClick={clearAll}
            >
              清空
            </RhineButton>
            <RhineButton
              size="compact"
              variant={pasteOpen ? "primary" : "ghost"}
              onClick={() => setPasteOpen((v) => !v)}
            >
              {pasteOpen ? "收起粘贴框" : "手动粘贴"}
            </RhineButton>
            <span
              className="text-[12px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-help select-none"
              title={"从游戏内复制物品列表（Ctrl+C）\n然后点击「粘贴剪贴板」即可自动估价\n「精炼价值」列按下方人物与场地的技能/设施计算"}
            >
              怎么用
            </span>
          </div>

          <div className="flex-1" />

          <div className="flex items-center gap-4 flex-wrap">
            <label className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
              <span>价格中心</span>
              <select
                value={hub}
                onChange={(e) => {
                  const next = e.target.value;
                  setHub(next);
                  if (rowsRef.current.length > 0) {
                    void recalcRows(rowsRef.current, { hub: next, refreshPrices: true });
                  }
                }}
                className="w-[132px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {h.label}
                  </option>
                ))}
              </select>
            </label>

            <RhineInput
              label="折扣"
              type="number"
              step={0.01}
              min={0.01}
              max={10}
              value={discount}
              onChange={(e) => {
                const raw = Number(e.target.value);
                if (!Number.isFinite(raw)) return;
                setDiscount(raw);
              }}
              onBlur={() => {
                const clamped = Math.max(0.01, Math.min(10, Number(discount) || 1));
                setDiscount(clamped);
                if (rowsRef.current.length > 0) {
                  void recalcRows(rowsRef.current, { discount: clamped, refreshPrices: false });
                }
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  const clamped = Math.max(0.01, Math.min(10, Number(discount) || 1));
                  setDiscount(clamped);
                  if (rowsRef.current.length > 0) {
                    void recalcRows(rowsRef.current, { discount: clamped, refreshPrices: false });
                  }
                }
              }}
              className="w-[84px] tabular-nums"
            />

            <RhineButton
              disabled={loading || rows.length === 0}
              onClick={() => void recalcRows(rowsRef.current, { refreshPrices: true })}
            >
              更新价格
            </RhineButton>
            <RhineButton
              icon="star"
              disabled={rows.length === 0}
              onClick={handleAskAiEstimate}
            >
              AI 处置建议
            </RhineButton>
          </div>
        </div>

        {/* 行 2：精炼口径 + 行勾选快捷状态 */}
        <div className="flex items-center gap-4 flex-wrap text-[12px]">
          <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span>人物</span>
            <select
              value={charName}
              onChange={(e) => {
                const next = e.target.value;
                setCharName(next);
                if (rowsRef.current.length > 0) {
                  void recalcRows(rowsRef.current, { charName: next, refreshPrices: false });
                }
              }}
              className="w-[140px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            >
              {characters.length === 0 ? (
                <option value="">默认（技能 0 级）</option>
              ) : (
                characters.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
            <span>精炼场地</span>
            <select
              value={isPlayerFacility ? "player" : "station"}
              onChange={(e) => {
                const next = e.target.value === "player";
                setIsPlayerFacility(next);
                if (rowsRef.current.length > 0) {
                  void recalcRows(rowsRef.current, { isPlayerFacility: next, refreshPrices: false });
                }
              }}
              className="w-[104px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            >
              {REFINE_MODES.map((m) => (
                <option key={m.label} value={m.isPlayer ? "player" : "station"}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>

          {matchedCount > 0 && (
            <button
              type="button"
              onClick={handleToggleSelectAll}
              className="px-1.5 py-0.5 text-[11px] rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:border-[var(--primary)]/50 cursor-pointer"
            >
              {selectedCount === matchedCount ? "取消全选" : "全选已匹配"} ({selectedCount}/{matchedCount})
            </button>
          )}

          {unmatched.length > 0 && <RhineBadge tone="yellow">未匹配 {unmatched.length} 行</RhineBadge>}
          {refineFailed > 0 && <RhineBadge tone="red">精炼计算异常 {refineFailed} 行</RhineBadge>}

          <div className="flex-1" />
          {statusMsg && <span className="text-[11px] text-[var(--text-secondary)] truncate">{statusMsg}</span>}
        </div>
      </div>

      {/* ── 段 2：折叠式粘贴触发与提示区（默认不常驻占高）── */}
      {pasteOpen && (
        <div className="shrink-0 p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex flex-col gap-1.5">
          <textarea
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                void runParse(rawText);
              }
            }}
            placeholder="在此粘贴 EVE 游戏物品清单（支持 Tab / 多空格 / 数量×名称，Ctrl+Enter 立即估价）..."
            className="h-20 w-full bg-[var(--bg-dark)] border border-[var(--border)] rounded-[2px] p-2 text-[12px] outline-none focus:border-[var(--primary)] selectable resize-none"
          />
          <div className="flex items-center justify-end gap-2">
            <RhineButton size="compact" onClick={() => setPasteOpen(false)}>
              取消
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={loading || !rawText.trim()} onClick={() => void runParse(rawText)}>
              解析估价
            </RhineButton>
          </div>
        </div>
      )}

      {/* ── 段 3：主工作区 — 精确 8 列表格 ── */}
      <RhineCard className="flex-1 min-h-0" rhineFrame>
        <RhineDataTable
          data={rows}
          columns={columns}
          persistKey="estimate_table_v3"
          rowHeight={36}
          getRowId={(r) => String(r.row_index)}
          emptyText="从游戏内复制物品列表后点击「粘贴剪贴板」，或点击「手动粘贴」输入"
          onRowDoubleClick={(row, _index, columnId) => {
            if (columnId === "qty") {
              setEditingRowIndex(row.row_index);
              setEditingQty(String(row.qty));
            }
          }}
          getContextMenu={(row) => [
            {
              label: "查看物品详情",
              disabled: !row.matched || !row.type_id,
              onClick: () => handleJumpDetail(row),
            },
            {
              label: "加入市场关注",
              disabled: !row.matched || !row.type_id,
              onClick: () => void handleAddToWatchlist(row),
            },
            { separator: true, label: "" },
            {
              label: "修改数量",
              onClick: () => {
                setEditingRowIndex(row.row_index);
                setEditingQty(String(row.qty));
              },
            },
            {
              label: "数量翻倍 (×2)",
              onClick: () => updateRowAndRecalc(row.row_index, (r) => ({ ...r, qty: r.qty * 2 }), false),
            },
            {
              label: "修改蓝图 (ME/TE)",
              disabled: !row.matched,
              onClick: () => {
                setBpDialogRow(row);
                setBpMe(row.me || 0);
                setBpTe(row.te || 0);
              },
            },
            {
              label: row.custom_price !== null ? "修改自定义单价" : "设置自定义单价",
              disabled: !row.matched,
              onClick: () => {
                setPriceDialogRow(row);
                setCustomPriceInput(row.custom_price !== null ? String(row.custom_price) : String(row.sell_unit || ""));
              },
            },
            ...(row.custom_price !== null
              ? [
                  {
                    label: "恢复市场单价",
                    onClick: () => updateRowAndRecalc(row.row_index, (r) => ({ ...r, custom_price: null }), false),
                  },
                ]
              : []),
            {
              label: row.selected ? "取消勾选（不入库）" : "勾选此行（纳入入库）",
              disabled: !row.matched,
              onClick: () => updateRowAndRecalc(row.row_index, (r) => ({ ...r, selected: !r.selected }), false),
            },
            { separator: true, label: "" },
            { label: "复制名称", onClick: () => void copyToClipboard(row.name) },
            ...(row.type_id ? [{ label: "复制 Type ID", onClick: () => void copyToClipboard(String(row.type_id)) }] : []),
            {
              label: "复制单行明细",
              onClick: () => {
                const line = `${row.name}\t${row.qty}\t卖:${fmtExact(row.sell_total)}\t买:${fmtExact(row.buy_total)}\t精炼:${row.refine_value !== null ? fmtExact(row.refine_value) : "—"}`;
                void copyToClipboard(line);
                pushToast("已复制单行", row.name, "success");
              },
            },
            { separator: true, label: "" },
            {
              label: "删除条目",
              danger: true,
              onClick: () => removeRowByIndex(row.row_index),
            },
            {
              label: "清空表格",
              danger: true,
              onClick: clearAll,
            },
          ]}
        />
      </RhineCard>

      {/* ── 段 4：底部精确千分位总计栏（对齐 EstimatePage.qml）── */}
      <div className="shrink-0 px-3 py-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] flex items-center justify-between gap-4 flex-wrap rhine-frame">
        <div className="flex flex-col gap-0.5 min-w-[140px]">
          <span className="text-[11px] text-[var(--text-secondary)]">
            体积（精炼前）
            {selectedCount > 0 && selectedCount < matchedCount ? ` · 已选 ${selectedCount}/${matchedCount}` : ""}
          </span>
          <span className="text-[18px] font-semibold text-[var(--text-primary)] tabular-nums leading-tight">
            {rows.length > 0 ? `${fmtExact(displayTotals.volume)} m³` : "—"}
          </span>
          {displayTotals.refine > 0 && (
            <span className="text-[11px] text-[var(--text-secondary)] tabular-nums">
              精炼合计：<b className="text-[var(--primary)]">{fmtExact(displayTotals.refine)}</b>
            </span>
          )}
        </div>

        <div className="grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5 items-baseline tabular-nums">
          <span className="text-[11px] text-[var(--text-secondary)]">卖价合计</span>
          <span className="text-[15px] font-semibold text-[var(--accent-green)] text-right">
            {rows.length > 0 ? fmtExact(displayTotals.sell) : "—"}
          </span>
          <span className="text-[11px] text-[var(--text-secondary)]">买价合计</span>
          <span className="text-[15px] font-semibold text-[var(--accent-red)] text-right">
            {rows.length > 0 ? fmtExact(displayTotals.buy) : "—"}
          </span>
          <span className="text-[11px] text-[var(--text-secondary)]">买卖均价</span>
          <span className="text-[15px] font-semibold text-[var(--text-primary)] text-right">
            {rows.length > 0 ? fmtExact(displayTotals.avg) : "—"}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 items-center">
          <RhineButton
            className="w-[128px]"
            disabled={rows.length === 0}
            onClick={() => copyTotalValue("sell")}
          >
            卖价到剪贴板
          </RhineButton>
          <RhineButton
            className="w-[128px]"
            disabled={rows.length === 0}
            onClick={() => copyTotalValue("buy")}
          >
            买价到剪贴板
          </RhineButton>

          <div className="w-[128px] flex items-center gap-1 min-w-0">
            <span className="text-[11px] text-[var(--text-secondary)] shrink-0">机库</span>
            <select
              value={targetHangarId}
              onChange={(e) => setTargetHangarId(Number(e.target.value))}
              className="flex-1 min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-1 text-[12px] text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
            >
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
          </div>
          <RhineButton
            className="w-[128px]"
            variant="primary"
            disabled={selectedCount === 0}
            onClick={() => {
              setPriceBasis("buy");
              setHangarModalOpen(true);
            }}
          >
            添加到机库
          </RhineButton>
        </div>
      </div>

      {/* ── 蓝图 ME/TE 编辑弹窗 ── */}
      <RhineDialog
        open={bpDialogRow !== null}
        onOpenChange={(open) => {
          if (!open) setBpDialogRow(null);
        }}
        title={bpDialogRow ? `蓝图属性 — ${bpDialogRow.name}` : "蓝图属性"}
        width={320}
        footer={
          <>
            <RhineButton onClick={() => setBpDialogRow(null)}>取消</RhineButton>
            <RhineButton
              variant="primary"
              onClick={() => {
                if (bpDialogRow) {
                  updateRowAndRecalc(
                    bpDialogRow.row_index,
                    (r) => ({ ...r, me: Math.max(0, Math.min(10, bpMe)), te: Math.max(0, Math.min(20, bpTe)) }),
                    false
                  );
                }
                setBpDialogRow(null);
              }}
            >
              确定
            </RhineButton>
          </>
        }
      >
        <div className="grid grid-cols-[auto_1fr] gap-3 items-center text-[12px]">
          <span className="text-[var(--text-secondary)]">材料效率 (ME 0–10)</span>
          <input
            type="number"
            min={0}
            max={10}
            value={bpMe}
            onChange={(e) => setBpMe(Number(e.target.value) || 0)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] tabular-nums"
          />
          <span className="text-[var(--text-secondary)]">时间效率 (TE 0–20)</span>
          <input
            type="number"
            min={0}
            max={20}
            value={bpTe}
            onChange={(e) => setBpTe(Number(e.target.value) || 0)}
            className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[12px] tabular-nums"
          />
        </div>
      </RhineDialog>

      {/* ── 自定义单价编辑弹窗 ── */}
      <RhineDialog
        open={priceDialogRow !== null}
        onOpenChange={(open) => {
          if (!open) setPriceDialogRow(null);
        }}
        title={priceDialogRow ? `自定义单价 — ${priceDialogRow.name}` : "自定义单价"}
        width={340}
        footer={
          <>
            {priceDialogRow?.custom_price !== null && (
              <RhineButton
                onClick={() => {
                  if (priceDialogRow) {
                    updateRowAndRecalc(priceDialogRow.row_index, (r) => ({ ...r, custom_price: null }), false);
                  }
                  setPriceDialogRow(null);
                }}
              >
                恢复市价
              </RhineButton>
            )}
            <RhineButton onClick={() => setPriceDialogRow(null)}>取消</RhineButton>
            <RhineButton
              variant="primary"
              onClick={() => {
                if (priceDialogRow) {
                  const trimmed = customPriceInput.replace(/,/g, "").trim();
                  const val = trimmed === "" ? null : Number(trimmed);
                  if (val !== null && (!Number.isFinite(val) || val < 0)) {
                    pushToast("无效单价", "请输入大于等于 0 的数字", "warning");
                    return;
                  }
                  updateRowAndRecalc(priceDialogRow.row_index, (r) => ({ ...r, custom_price: val }), false);
                }
                setPriceDialogRow(null);
              }}
            >
              确定
            </RhineButton>
          </>
        }
      >
        <div className="space-y-2 text-[12px]">
          <p className="text-[var(--text-secondary)]">
            留空并确定可恢复为 {hub} 市场单价（当前卖价：{fmtExact(priceDialogRow?.sell_unit)}，买价：
            {fmtExact(priceDialogRow?.buy_unit)}）。
          </p>
          <input
            type="number"
            min={0}
            step={0.01}
            autoFocus
            value={customPriceInput}
            onChange={(e) => setCustomPriceInput(e.target.value)}
            className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[12px] tabular-nums"
          />
        </div>
      </RhineDialog>

      {/* ── 入库确认弹窗（默认买价入库）── */}
      <RhineDialog
        open={hangarModalOpen}
        onOpenChange={setHangarModalOpen}
        title="添加到机库"
        subtitle={`已勾选 ${selectedCount} 项，将自动跳过 ${rows.length - selectedCount} 项未匹配/未勾选行`}
        width={380}
        footer={
          <>
            <RhineButton onClick={() => setHangarModalOpen(false)}>取消</RhineButton>
            <RhineButton variant="primary" disabled={addingToHangar || selectedCount === 0} onClick={() => void handleConfirmAddToHangar()}>
              {addingToHangar ? "入库中..." : "确认入库"}
            </RhineButton>
          </>
        }
      >
        <div className="space-y-3 text-[12px]">
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">目标机库</span>
            <select
              value={targetHangarId}
              onChange={(e) => setTargetHangarId(Number(e.target.value))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[12px]"
            >
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">记账单价基准（对齐 QML 默认买价）</span>
            <select
              value={priceBasis}
              onChange={(e) => setPriceBasis(e.target.value as "buy" | "sell" | "avg")}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[12px]"
            >
              <option value="buy">买价 × 折扣（默认）</option>
              <option value="sell">卖价 × 折扣</option>
              <option value="avg">均价 × 折扣</option>
            </select>
          </label>
          <div className="p-2 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] text-[var(--text-secondary)] tabular-nums">
            预计入库估值：
            <b className="text-[var(--text-primary)] ml-1">
              {fmtExact(
                priceBasis === "buy"
                  ? selectedTotals.buy
                  : priceBasis === "sell"
                  ? selectedTotals.sell
                  : selectedTotals.avg
              )}{" "}
              ISK
            </b>
          </div>
        </div>
      </RhineDialog>
    </div>
  );
};
