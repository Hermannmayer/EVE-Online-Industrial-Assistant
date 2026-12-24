/**
 * 仓库管理域对话框集合：剪贴板库存导入审阅、跨机库选物、核账变动表（物品/蓝图）、
 * 钱包交易记录粘贴、批量市价/手动设成本价与科研/制造蓝图规划录入。
 */

import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { readFromClipboard } from "../../lib/desktop";
import { TRADE_HUBS } from "../../theme/tokens";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineBadge, RhineButton, RhineInput } from "../ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";

export interface HangarOption {
  id: number;
  name: string;
  solar_system_id?: number | null;
  display_label?: string;
  label?: string;
}

export function getHangarDisplayLabel(h: HangarOption): string {
  return h.display_label || h.label || h.name;
}

interface DecryptorOption {
  type_id: number | null;
  name: string;
  prob_mult: number;
  runs_mod: number;
  me_mod: number;
  te_mod: number;
}

const DECRYPTOR_OPTIONS: DecryptorOption[] = [
  { type_id: null, name: "不使用", prob_mult: 1.0, runs_mod: 0, me_mod: 0, te_mod: 0 },
  { type_id: 34201, name: "加速装置解码器", prob_mult: 1.2, runs_mod: 1, me_mod: 2, te_mod: 10 },
  { type_id: 34202, name: "获取装置解码器", prob_mult: 1.8, runs_mod: 4, me_mod: -1, te_mod: 4 },
  { type_id: 34203, name: "放大装置解码器", prob_mult: 0.6, runs_mod: 9, me_mod: -2, te_mod: 2 },
  { type_id: 34204, name: "等价装置解码器", prob_mult: 1.5, runs_mod: 3, me_mod: 1, te_mod: -2 },
  { type_id: 34205, name: "处理装置解码器", prob_mult: 1.1, runs_mod: 0, me_mod: 3, te_mod: 6 },
  { type_id: 34206, name: "对称装置解码器", prob_mult: 1.0, runs_mod: 2, me_mod: 1, te_mod: 8 },
  { type_id: 34207, name: "优化的获取装置解码器", prob_mult: 1.9, runs_mod: 2, me_mod: 1, te_mod: -2 },
  { type_id: 34208, name: "优化的放大装置解码器", prob_mult: 0.9, runs_mod: 7, me_mod: 2, te_mod: 0 },
];

/* ============================================================================
 * 1. 物品导入完成核账变动表 (ImportChangeDialog)
 * ========================================================================== */
export interface ImportChangeItem {
  name: string;
  qty_before: number;
  qty_after: number;
  qty_delta: number;
  cost_before: number;
  cost_after: number;
}

export const ImportChangeDialog: React.FC<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  changes: ImportChangeItem[];
  addedCount?: number;
  movedCount?: number;
  title?: string;
}> = ({ open, onOpenChange, changes, addedCount = 0, movedCount = 0, title = "库存导入变动汇总" }) => {
  const headerText = useMemo(() => {
    if (!changes.length) {
      return `成功导入 ${addedCount} 条，数量/成本均无变化`;
    }
    const inc = changes.filter((c) => c.qty_delta > 0).length;
    const dec = changes.filter((c) => c.qty_delta < 0).length;
    const parts = [`共 ${changes.length} 项变化`];
    if (inc) parts.push(`增加 ${inc}`);
    if (dec) parts.push(`减少 ${dec}`);
    if (addedCount) parts.push(`成功导入 ${addedCount} 条`);
    if (movedCount) parts.push(`跨机库移动 ${movedCount} 条`);
    return parts.join("，");
  }, [changes, addedCount, movedCount]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      subtitle="RECONCILIATION SUMMARY"
      width={720}
      height={460}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          关闭
        </RhineButton>
      }
    >
      <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
        <div
          className="text-[var(--text-secondary)] px-1"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {headerText}
        </div>
        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
              <tr>
                <th className="px-2.5 py-1.5 text-left font-medium">名称</th>
                <th className="px-2.5 py-1.5 text-right font-medium w-44">数量 前 → 后</th>
                <th className="px-2.5 py-1.5 text-right font-medium w-48">成本 前 → 后</th>
              </tr>
            </thead>
            <tbody>
              {changes.length === 0 ? (
                <tr>
                  <td colSpan={3} className="p-8 text-center text-[var(--text-secondary)]">
                    无数量或成本变动记录
                  </td>
                </tr>
              ) : (
                changes.map((ch, idx) => {
                  const deltaCls =
                    ch.qty_delta > 0
                      ? "text-[var(--accent-green)]"
                      : ch.qty_delta < 0
                      ? "text-[var(--accent-red)]"
                      : "text-[var(--text-primary)]";
                  return (
                    <tr
                      key={`${ch.name}-${idx}`}
                      className={`border-b border-[var(--border)]/40 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                    >
                      <td className="px-2.5 py-1.5 truncate max-w-[260px]" title={ch.name}>
                        {ch.name}
                      </td>
                      <td className={`px-2.5 py-1.5 text-right tabular-nums ${deltaCls}`}>
                        {fmtNum(ch.qty_before)} → {fmtNum(ch.qty_after)}
                      </td>
                      <td className="px-2.5 py-1.5 text-right tabular-nums text-[var(--text-secondary)]">
                        {fmtNum(ch.cost_before, 2)} → {fmtNum(ch.cost_after, 2)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 2. 蓝图导入完成核账变动表 (BlueprintImportChangeDialog)
 * ========================================================================== */
export interface BlueprintImportChangeItem {
  name: string;
  attr?: string;
  is_bpo?: boolean;
  me_level?: number;
  te_level?: number;
  qty_before: number;
  qty_after: number;
  qty_delta: number;
  action?: "new" | "update" | "delete" | "same";
}

export const BlueprintImportChangeDialog: React.FC<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  changes: BlueprintImportChangeItem[];
  statusText?: string;
}> = ({ open, onOpenChange, changes, statusText = "" }) => {
  const headerText = useMemo(() => {
    if (!changes.length) return "蓝图库无变动";
    const inc = changes.filter((c) => c.qty_delta > 0 && c.action !== "new").length;
    const dec = changes.filter((c) => c.qty_delta < 0 && c.action !== "delete").length;
    const added = changes.filter((c) => c.action === "new").length;
    const removed = changes.filter((c) => c.action === "delete").length;
    const parts = [`共 ${changes.length} 项变化`];
    if (added) parts.push(`新增 ${added}`);
    if (removed) parts.push(`删除 ${removed}`);
    if (inc) parts.push(`增加 ${inc}`);
    if (dec) parts.push(`减少 ${dec}`);
    return parts.join("，");
  }, [changes]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="蓝图导入完成 — 变动汇总"
      subtitle="BLUEPRINT RECONCILIATION"
      width={720}
      height={460}
      footer={
        <RhineButton variant="primary" onClick={() => onOpenChange(false)}>
          关闭
        </RhineButton>
      }
    >
      <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
        <div
          className="text-[var(--text-secondary)] px-1"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {headerText}
        </div>
        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
              <tr>
                <th className="px-2.5 py-1.5 text-left font-medium">蓝图</th>
                <th className="px-2.5 py-1.5 text-left font-medium w-44">属性</th>
                <th className="px-2.5 py-1.5 text-right font-medium w-40">数量 前 → 后</th>
              </tr>
            </thead>
            <tbody>
              {changes.length === 0 ? (
                <tr>
                  <td colSpan={3} className="p-8 text-center text-[var(--text-secondary)]">
                    无蓝图数量变动记录
                  </td>
                </tr>
              ) : (
                changes.map((ch, idx) => {
                  const attr =
                    ch.attr ||
                    `${ch.is_bpo === false ? "BPC" : "BPO"} · ME${ch.me_level ?? 0} / TE${ch.te_level ?? 0}`;
                  const deltaCls =
                    ch.action === "new" || ch.qty_delta > 0
                      ? "text-[var(--accent-green)]"
                      : ch.action === "delete" || ch.qty_delta < 0
                      ? "text-[var(--accent-red)]"
                      : "text-[var(--text-primary)]";
                  return (
                    <tr
                      key={`${ch.name}-${attr}-${idx}`}
                      className={`border-b border-[var(--border)]/40 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                    >
                      <td className="px-2.5 py-1.5 truncate max-w-[260px]" title={ch.name}>
                        {ch.name}
                      </td>
                      <td className="px-2.5 py-1.5 text-[var(--text-secondary)] truncate">{attr}</td>
                      <td className={`px-2.5 py-1.5 text-right tabular-nums ${deltaCls}`}>
                        {fmtNum(ch.qty_before)} → {fmtNum(ch.qty_after)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        {statusText && (
          <div
            className="text-[var(--text-secondary)] truncate px-1"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {statusText}
          </div>
        )}
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 3. 从其他机库挑选物品跨库移入 (HangarPickDialog)
 * ========================================================================== */
export interface HangarPickItem {
  id: number;
  type_id: number;
  name: string;
  quantity: number;
  cost_price: number;
  source_hangar_id: number;
}

export const HangarPickDialog: React.FC<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sourceHangar: HangarOption | null;
  onConfirm: (items: HangarPickItem[]) => void;
}> = ({ open, onOpenChange, sourceHangar, onConfirm }) => {
  const [items, setItems] = useState<HangarPickItem[]>([]);
  const [checkedIds, setCheckedIds] = useState<Set<number>>(new Set());
  const [filter, setFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open || !sourceHangar) return;
    setLoading(true);
    setError("");
    setFilter("");
    void apiGet<{ items?: Record<string, unknown>[] }>(
      `/api/inventory/items?hangar_id=${sourceHangar.id}&limit=2000`
    )
      .then((res) => {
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
        setError(`读取机库库存失败：${String(err)}`);
        setItems([]);
      })
      .finally(() => setLoading(false));
  }, [open, sourceHangar]);

  const visibleItems = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return items;
    return items.filter((it) => it.name.toLowerCase().includes(q) || String(it.type_id).includes(q));
  }, [items, filter]);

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
      title="选择要移动的物品"
      subtitle={sourceHangar ? `来自：${getHangarDisplayLabel(sourceHangar)}` : ""}
      width={560}
      height={480}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={loading || checkedIds.size === 0}
            onClick={handleConfirm}
          >
            确定 ({items.filter((x) => checkedIds.has(x.type_id)).length})
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-2" style={{ fontSize: "var(--fs-base)" }}>
        <div className="flex items-center gap-2 shrink-0">
          <RhineInput
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="筛选物品名称或 Type ID..."
            className="flex-1"
          />
          <RhineButton size="compact" onClick={() => toggleAll(true)}>
            全选
          </RhineButton>
          <RhineButton size="compact" onClick={() => toggleAll(false)}>
            取消全选
          </RhineButton>
        </div>

        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          {loading ? (
            <div className="p-8 text-center text-[var(--text-secondary)]">正在加载来源机库物品...</div>
          ) : visibleItems.length === 0 ? (
            <div className="p-8 text-center text-[var(--text-secondary)]">该机库暂无可选物品</div>
          ) : (
            <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
              <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
                <tr>
                  <th className="w-9 p-1.5 text-center" />
                  <th className="p-1.5 text-left font-medium">物品名称</th>
                  <th className="p-1.5 text-right font-medium w-28">数量</th>
                </tr>
              </thead>
              <tbody>
                {visibleItems.map((it, idx) => {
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
              </tbody>
            </table>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};

/* ============================================================================
 * 4. 剪贴板库存导入审查对话框 (ImportReviewDialog)
 * ========================================================================== */
interface PreviewRow {
  type_id: number;
  name: string;
  en_name?: string;
  import_qty: number;
  old_qty: number;
  new_qty: number;
  delta: number;
  cost_price: number;
  action: "new" | "update" | "same" | "missing";
  checked: boolean;
  missing?: boolean;
  unmatched?: boolean;
  merged_note?: string;
  source_hangar_id?: number;
  source_hangar_label?: string;
}

interface ImportReviewDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  hangars: HangarOption[];
  defaultHangarId: number | null;
  initialMode?: "full" | "incremental";
  onApplied: () => void;
}

export const ImportReviewDialog: React.FC<ImportReviewDialogProps> = ({
  open,
  onOpenChange,
  hangars,
  defaultHangarId,
  initialMode = "incremental",
  onApplied,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [hangarId, setHangarId] = useState<number>(defaultHangarId ?? hangars[0]?.id ?? 0);
  const [mode, setMode] = useState<"full" | "incremental">(initialMode);
  const [hub, setHub] = useState<string>("Jita");
  const [discount, setDiscount] = useState<number>(1.0);
  const [onlyChanged, setOnlyChanged] = useState<boolean>(true);
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<PreviewRow[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState("");

  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const lastSelIdxRef = useRef<number | null>(null);
  const [menuPos, setMenuPos] = useState<{ x: number; y: number } | null>(null);
  const [clampedPos, setClampedPos] = useState<{ left: number; top: number } | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const [pickSourceHangar, setPickSourceHangar] = useState<HangarOption | null>(null);
  const [confirmClearOpen, setConfirmClearOpen] = useState(false);
  const [changeDialogState, setChangeDialogState] = useState<{
    open: boolean;
    changes: ImportChangeItem[];
    added: number;
    moved: number;
  }>({ open: false, changes: [], added: 0, moved: 0 });

  useEffect(() => {
    if (!open) return;
    setHangarId(defaultHangarId ?? hangars[0]?.id ?? 0);
    setMode(initialMode);
    setError("");
    setMenuPos(null);
    setSelectedIds(new Set());
    lastSelIdxRef.current = null;
    void apiGet<{ price_settings?: { mat_mult?: number; mat_hub?: string } }>("/api/system/settings")
      .then((res) => {
        const ps = res.price_settings;
        if (typeof ps?.mat_mult === "number" && ps.mat_mult > 0) setDiscount(ps.mat_mult);
        if (ps?.mat_hub) setHub(ps.mat_hub);
      })
      .catch(() => {});
  }, [open, defaultHangarId, hangars, initialMode]);

  useEffect(() => {
    if (!menuPos) return;
    const close = () => setMenuPos(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [menuPos]);

  useLayoutEffect(() => {
    if (!menuPos) {
      setClampedPos(null);
      return;
    }
    const el = menuRef.current;
    const w = el ? el.getBoundingClientRect().width : 210;
    const h = el ? el.getBoundingClientRect().height : 320;
    setClampedPos({
      left: Math.min(Math.max(8, menuPos.x), Math.max(8, window.innerWidth - w - 8)),
      top: Math.min(Math.max(8, menuPos.y), Math.max(8, window.innerHeight - h - 8)),
    });
  }, [menuPos]);

  const runPreview = useCallback(
    async (textOverride?: string, modeOverride?: "full" | "incremental", hubOverride?: string) => {
      const text = textOverride ?? rawText;
      const activeMode = modeOverride ?? mode;
      const activeHub = hubOverride ?? hub;
      if (!text.trim()) {
        setRows([]);
        setUnmatched([]);
        return;
      }
      setLoading(true);
      setError("");
      setSelectedIds(new Set());
      lastSelIdxRef.current = null;
      try {
        const apiMode = activeMode === "full" ? "overwrite" : "add";
        const [res, hangarItemsRes] = await Promise.all([
          apiSend<{
            items?: Array<Record<string, unknown>>;
            missing_rows?: Array<Record<string, unknown>>;
            unmatched?: string[];
          }>("POST", "/api/inventory/items/import-preview", {
            hangar_id: hangarId,
            text,
            mode: apiMode,
            region: activeHub,
            hub: activeHub,
          }),
          activeMode === "full" && hangarId
            ? apiGet<{ items?: Array<Record<string, unknown>> }>(
                `/api/inventory/items?hangar_id=${hangarId}&limit=5000`
              ).catch(() => ({ items: [] }))
            : Promise.resolve({ items: [] }),
        ]);

        const mapped: PreviewRow[] = (res.items || []).map((r) => {
          const oldQty = Number(r.old_qty ?? 0);
          const importQty = Number(r.import_qty ?? r.quantity ?? 0);
          const newQty = Number(r.new_qty ?? (activeMode === "full" ? importQty : oldQty + importQty));
          const delta = Number(r.delta ?? newQty - oldQty);
          const isMissing = Boolean(r.missing || r.missing_row);
          return {
            type_id: Number(r.type_id ?? 0),
            name: String(r.name ?? r.zh_name ?? r.en_name ?? `ID:${r.type_id}`),
            en_name: String(r.en_name ?? ""),
            import_qty: importQty,
            old_qty: oldQty,
            new_qty: newQty,
            delta,
            cost_price: Number(r.cost_price ?? r.price ?? 0),
            action: isMissing ? "missing" : oldQty === 0 && newQty > 0 ? "new" : delta !== 0 ? "update" : "same",
            checked: r.checked !== false,
            missing: isMissing,
            merged_note: r.merged_text ? String(r.merged_text) : undefined,
          };
        });

        const seenIds = new Set(mapped.map((m) => m.type_id));
        if (activeMode === "full") {
          const backendMissing = res.missing_rows || [];
          if (backendMissing.length > 0) {
            for (const mr of backendMissing) {
              const tid = Number(mr.type_id ?? 0);
              if (tid <= 0 || seenIds.has(tid)) continue;
              const cur = Number(mr.current ?? mr.old_qty ?? mr.quantity ?? 0);
              if (cur <= 0) continue;
              seenIds.add(tid);
              mapped.push({
                type_id: tid,
                name: String(mr.name ?? mr.zh_name ?? `ID:${tid}`),
                import_qty: 0,
                old_qty: cur,
                new_qty: 0,
                delta: -cur,
                cost_price: Number(mr.cost_price ?? mr.sell_price ?? 0),
                action: "missing",
                checked: true,
                missing: true,
              });
            }
          } else {
            for (const hi of hangarItemsRes.items || []) {
              const tid = Number(hi.type_id ?? 0);
              const cur = Number(hi.quantity ?? 0);
              if (tid <= 0 || cur <= 0 || seenIds.has(tid)) continue;
              seenIds.add(tid);
              mapped.push({
                type_id: tid,
                name: String(hi.display_name ?? hi.zh_name ?? hi.name ?? hi.en_name ?? `ID:${tid}`),
                import_qty: 0,
                old_qty: cur,
                new_qty: 0,
                delta: -cur,
                cost_price: Number(hi.cost_price ?? 0),
                action: "missing",
                checked: true,
                missing: true,
              });
            }
          }
        }

        setRows(mapped);
        setUnmatched(res.unmatched || []);
      } catch (err) {
        setError(`导入预览失败：${String(err)}`);
      } finally {
        setLoading(false);
      }
    },
    [rawText, mode, hub, hangarId]
  );

  const visibleRows = useMemo(() => {
    if (!onlyChanged) return rows;
    return rows.filter((r) => r.missing || r.source_hangar_id || r.unmatched || r.delta !== 0);
  }, [rows, onlyChanged]);

  const checkedCount = useMemo(() => rows.filter((r) => r.checked).length, [rows]);
  const missingCheckedCount = useMemo(
    () => rows.filter((r) => r.checked && r.missing && r.new_qty === 0).length,
    [rows]
  );

  const summaryText = useMemo(() => {
    const newCnt = rows.filter((r) => r.action === "new").length;
    const updCnt = rows.filter((r) => r.action === "update").length;
    const missCnt = rows.filter((r) => r.missing).length;
    const moveCnt = rows.filter((r) => r.source_hangar_id).length;
    const parts = [`共 ${rows.length} 行（已勾选 ${checkedCount} 行）`];
    if (newCnt) parts.push(`新增 ${newCnt}`);
    if (updCnt) parts.push(`变更 ${updCnt}`);
    if (missCnt) parts.push(`待清零 ${missCnt}`);
    if (moveCnt) parts.push(`跨机库移入 ${moveCnt}`);
    if (onlyChanged && visibleRows.length !== rows.length) {
      parts.push(`当前隐藏 ${rows.length - visibleRows.length} 行无变更`);
    }
    return parts.join(" · ");
  }, [rows, checkedCount, onlyChanged, visibleRows.length]);

  const applyMarketPricesToSelected = async (priceType: "sell" | "buy" | "avg", mult: number) => {
    const targetIds = Array.from(selectedIds);
    if (!targetIds.length) return;
    try {
      const res = await apiGet<{ items?: Array<{ type_id: number; sell_price?: number; buy_price?: number }> }>(
        `/api/market/prices?hub=${encodeURIComponent(hub)}&type_ids=${targetIds.join(",")}`
      );
      const map = new Map<number, { sell: number; buy: number }>();
      for (const it of res.items || []) {
        map.set(Number(it.type_id), {
          sell: Number(it.sell_price ?? 0),
          buy: Number(it.buy_price ?? 0),
        });
      }
      let updated = 0;
      setRows((prev) =>
        prev.map((r) => {
          if (!selectedIds.has(r.type_id)) return r;
          const p = map.get(r.type_id);
          if (!p) return r;
          const base =
            priceType === "sell"
              ? p.sell
              : priceType === "buy"
              ? p.buy
              : p.sell > 0 && p.buy > 0
              ? (p.sell + p.buy) / 2
              : p.sell || p.buy;
          if (!base || base <= 0) return r;
          updated++;
          return { ...r, cost_price: Number((base * mult).toFixed(2)) };
        })
      );
      pushToast("已更新预览成本价", `已按 ${hub} ${priceType} ×${mult} 更新 ${updated} 行`, "info");
    } catch (err) {
      pushToast("取价失败", String(err), "error");
    }
  };

  const deleteSelectedRows = () => {
    if (!selectedIds.size) return;
    setRows((prev) => prev.filter((r) => !selectedIds.has(r.type_id)));
    setSelectedIds(new Set());
    lastSelIdxRef.current = null;
  };

  const filterNoChangeRows = () => {
    setRows((prev) =>
      prev.map((r) =>
        !r.missing && !r.source_hangar_id && r.delta === 0 ? { ...r, checked: false } : r
      )
    );
    pushToast("已过滤无变化项", "已取消勾选所有数量无变化的条目", "info");
  };

  const handlePickedFromHangar = (picked: HangarPickItem[]) => {
    if (!picked.length || !pickSourceHangar) return;
    const label = getHangarDisplayLabel(pickSourceHangar);
    setRows((prev) => {
      const next = [...prev];
      const byTid = new Map(next.map((r, i) => [r.type_id, i]));
      for (const it of picked) {
        const idx = byTid.get(it.type_id);
        if (idx !== undefined) {
          const old = next[idx];
          const targetQty = mode === "full" ? it.quantity : old.new_qty + it.quantity;
          next[idx] = {
            ...old,
            import_qty: mode === "full" ? it.quantity : old.import_qty + it.quantity,
            new_qty: targetQty,
            delta: targetQty - old.old_qty,
            cost_price: old.cost_price > 0 ? old.cost_price : it.cost_price,
            checked: true,
            source_hangar_id: it.source_hangar_id,
            source_hangar_label: label,
            action: targetQty - old.old_qty !== 0 ? "update" : "same",
          };
        } else {
          next.push({
            type_id: it.type_id,
            name: it.name,
            import_qty: it.quantity,
            old_qty: 0,
            new_qty: it.quantity,
            delta: it.quantity,
            cost_price: it.cost_price,
            action: "new",
            checked: true,
            source_hangar_id: it.source_hangar_id,
            source_hangar_label: label,
          });
        }
      }
      return next;
    });
    pushToast("已加入跨库移入清单", `来自「${label}」共 ${picked.length} 项`, "info");
  };

  const executeApply = async () => {
    if (!hangarId) {
      setError("请先选择目标机库");
      return;
    }
    const selected = rows.filter((r) => r.checked);
    if (!selected.length) {
      setError("请至少勾选一项要导入的物品");
      return;
    }
    setApplying(true);
    setError("");
    try {
      const apiMode = mode === "full" ? "overwrite" : "add";
      const payloadItems = selected.map((r) => ({
        type_id: r.type_id,
        name: r.name,
        import_qty: mode === "full" ? Math.max(0, r.new_qty) : Math.max(0, r.new_qty - r.old_qty),
        quantity: mode === "full" ? Math.max(0, r.new_qty) : Math.max(0, r.new_qty - r.old_qty),
        old_qty: r.old_qty,
        new_qty: r.new_qty,
        cost_price: Math.max(0, r.cost_price),
        checked: true,
        missing: Boolean(r.missing),
        source_hangar_id: r.source_hangar_id,
      }));

      const res = await apiSend<{
        applied?: number;
        changes?: ImportChangeItem[];
        moved?: number;
      }>("POST", "/api/inventory/items/import-apply", {
        hangar_id: hangarId,
        mode: apiMode,
        items: payloadItems,
      });

      const localChanges: ImportChangeItem[] =
        Array.isArray(res.changes) && res.changes.length > 0
          ? res.changes
          : selected
              .filter((r) => r.new_qty !== r.old_qty || r.cost_price > 0)
              .map((r) => ({
                name: r.name,
                qty_before: r.old_qty,
                qty_after: r.new_qty,
                qty_delta: r.new_qty - r.old_qty,
                cost_before: 0,
                cost_after: r.cost_price,
              }));

      const movedCount =
        typeof res.moved === "number"
          ? res.moved
          : selected.filter((r) => Boolean(r.source_hangar_id)).length;

      pushToast(
        "导入完成",
        `已写入 ${res.applied ?? selected.length} 项物品（${mode === "full" ? "库存修正全量" : "增量累加"}）`,
        "success"
      );
      onApplied();
      onOpenChange(false);
      setChangeDialogState({
        open: true,
        changes: localChanges,
        added: Number(res.applied ?? selected.length),
        moved: movedCount,
      });
    } catch (err) {
      setError(`导入落库失败：${String(err)}`);
    } finally {
      setApplying(false);
    }
  };

  const handleApplyClick = () => {
    if (mode === "full" && missingCheckedCount > 0) {
      setConfirmClearOpen(true);
      return;
    }
    void executeApply();
  };

  const otherHangars = useMemo(() => hangars.filter((h) => h.id !== hangarId), [hangars, hangarId]);

  const handleRowSelect = (ev: React.MouseEvent, row: PreviewRow, idx: number) => {
    if (ev.shiftKey && lastSelIdxRef.current !== null) {
      const start = Math.min(lastSelIdxRef.current, idx);
      const end = Math.max(lastSelIdxRef.current, idx);
      const next = new Set<number>();
      for (let i = start; i <= end; i++) {
        const target = visibleRows[i];
        if (target) next.add(target.type_id);
      }
      setSelectedIds(next);
    } else if (ev.ctrlKey || ev.metaKey) {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        if (next.has(row.type_id)) next.delete(row.type_id);
        else next.add(row.type_id);
        return next;
      });
      lastSelIdxRef.current = idx;
    } else {
      setSelectedIds(new Set([row.type_id]));
      lastSelIdxRef.current = idx;
    }
  };

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={onOpenChange}
        title={mode === "full" ? "库存修正（全量同步审查）" : "增量粘贴导入审查"}
        subtitle={
          mode === "full"
            ? "库里有但剪贴板未出现的物品将列为待清零（默认勾选，可取消）"
            : "读取剪贴板物品清单，按增量累加加入当前机库"
        }
        width={940}
        height={640}
        error={error}
        footer={
          <>
            <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
            <RhineButton
              variant="primary"
              disabled={applying || checkedCount === 0}
              onClick={handleApplyClick}
            >
              {applying ? "写入中..." : `确定导入 (${checkedCount})`}
            </RhineButton>
          </>
        }
      >
        <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
          {/* 工具栏第 1 行 */}
          <div className="flex items-center gap-2 flex-wrap shrink-0">
            <select
              value={hangarId}
              onChange={(e) => setHangarId(Number(e.target.value))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              style={{ fontSize: "var(--fs-base)" }}
            >
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  机库：{getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>

            <div className="inline-flex border border-[var(--border)] rounded-[2px] overflow-hidden">
              <button
                type="button"
                onClick={() => {
                  setMode("incremental");
                  if (rawText.trim()) void runPreview(rawText, "incremental");
                }}
                style={{ fontSize: "var(--fs-sm)" }}
                className={`px-2.5 py-1 cursor-pointer ${
                  mode === "incremental"
                    ? "bg-[var(--primary)] text-[var(--text-on-primary)] font-medium"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
                }`}
              >
                增量粘贴
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("full");
                  if (rawText.trim()) void runPreview(rawText, "full");
                }}
                style={{ fontSize: "var(--fs-sm)" }}
                className={`px-2.5 py-1 cursor-pointer ${
                  mode === "full"
                    ? "bg-[var(--accent-yellow)] text-[#0d1015] font-medium"
                    : "bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
                }`}
              >
                库存修正（全量）
              </button>
            </div>

            <select
              value={hub}
              onChange={(e) => {
                setHub(e.target.value);
                if (rawText.trim()) void runPreview(rawText, mode, e.target.value);
              }}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              style={{ fontSize: "var(--fs-base)" }}
            >
              {TRADE_HUBS.map((h) => (
                <option key={h.name} value={h.name}>
                  贸易中心：{h.label}
                </option>
              ))}
            </select>

            <RhineButton
              size="compact"
              onClick={async () => {
                const clip = (await readFromClipboard()) || rawText;
                setRawText(clip);
                await runPreview(clip);
              }}
            >
              读取剪贴板并预览
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={loading} onClick={() => void runPreview()}>
              {loading ? "解析中..." : "刷新预览"}
            </RhineButton>
            {unmatched.length > 0 && <RhineBadge tone="yellow">未识别 {unmatched.length} 项</RhineBadge>}
          </div>

          {/* 工具栏第 2 行 */}
          <div className="flex items-center gap-2 flex-wrap shrink-0">
            <RhineButton
              size="compact"
              onClick={() => setRows((prev) => prev.map((r) => ({ ...r, checked: true })))}
            >
              全选
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() => setRows((prev) => prev.map((r) => ({ ...r, checked: false })))}
            >
              取消全选
            </RhineButton>
            <label className="inline-flex items-center gap-1.5 cursor-pointer text-[var(--text-primary)] ml-1">
              <input
                type="checkbox"
                checked={onlyChanged}
                onChange={(e) => setOnlyChanged(e.target.checked)}
                className="accent-[var(--primary)]"
              />
              <span style={{ fontSize: "var(--fs-sm)" }}>只看有变更的行</span>
            </label>
            <div className="flex-1" />
            <RhineInput
              label="材料倍率:"
              type="number"
              min={0.1}
              max={10}
              step={0.05}
              value={discount}
              onChange={(e) => setDiscount(Math.min(10, Math.max(0.1, Number(e.target.value) || 1.0)))}
              className="w-20 text-right tabular-nums"
            />
          </div>

          <textarea
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
            placeholder="粘贴物品清单（例如：三钛合金 10000 或 Tritanium\t10000）..."
            style={{ fontSize: "var(--fs-base)" }}
            className="h-20 shrink-0 w-full bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 outline-none focus:border-[var(--primary)] resize-none selectable"
          />

          <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
            <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
              <thead className="sticky top-0 z-10 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
                <tr>
                  <th className="p-1.5 w-9 text-center">选</th>
                  <th className="p-1.5 w-10 text-center">图</th>
                  <th className="p-1.5 text-left font-medium">名称</th>
                  <th className="p-1.5 text-right font-medium w-24">现有数量</th>
                  <th className="p-1.5 text-right font-medium w-24">比原纪录</th>
                  <th className="p-1.5 text-right font-medium w-28">变化（最终）</th>
                  <th className="p-1.5 text-right font-medium w-32">成本价 (ISK)</th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="p-8 text-center text-[var(--text-secondary)]">
                      {rows.length > 0 ? "当前过滤条件下无变更行，可取消「只看有变更的行」查看" : "没有可导入的物品"}
                    </td>
                  </tr>
                ) : (
                  visibleRows.map((r, idx) => {
                    const isSelected = selectedIds.has(r.type_id);
                    const deltaCls =
                      r.delta > 0
                        ? "text-[var(--accent-green)]"
                        : r.delta < 0
                        ? "text-[var(--accent-red)]"
                        : "text-[var(--text-secondary)]";
                    return (
                      <tr
                        key={r.type_id}
                        onClick={(ev) => handleRowSelect(ev, r, idx)}
                        onContextMenu={(ev) => {
                          ev.preventDefault();
                          if (!selectedIds.has(r.type_id)) {
                            setSelectedIds(new Set([r.type_id]));
                            lastSelIdxRef.current = idx;
                          }
                          setMenuPos({ x: ev.clientX, y: ev.clientY });
                        }}
                        style={{
                          backgroundColor: isSelected
                            ? "var(--row-selected-bg)"
                            : idx % 2 === 1
                            ? "var(--row-stripe-bg)"
                            : undefined,
                        }}
                        className="border-b border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)]"
                      >
                        <td className="p-1 text-center" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            checked={r.checked}
                            className="accent-[var(--primary)]"
                            onChange={(e) =>
                              setRows((prev) =>
                                prev.map((it) =>
                                  it.type_id === r.type_id ? { ...it, checked: e.target.checked } : it
                                )
                              )
                            }
                          />
                        </td>
                        <td className="p-1 text-center">
                          <img
                            src={`/api/icons/${r.type_id}.png`}
                            alt=""
                            className="w-6 h-6 mx-auto object-contain"
                            loading="lazy"
                            onError={(e) => {
                              (e.currentTarget as HTMLImageElement).style.visibility = "hidden";
                            }}
                          />
                        </td>
                        <td className="p-1.5 max-w-[300px]">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <span className="truncate">{r.name}</span>
                            {r.missing && <RhineBadge tone="red">待清零</RhineBadge>}
                            {r.source_hangar_id && (
                              <RhineBadge tone="cyan">跨库:{r.source_hangar_label}</RhineBadge>
                            )}
                            {r.merged_note && (
                              <span
                                className="text-[var(--text-secondary)] truncate"
                                style={{ fontSize: "var(--fs-xs)" }}
                              >
                                {r.merged_note}
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="p-1.5 text-right tabular-nums text-[var(--text-secondary)]">
                          {fmtNum(r.old_qty)}
                        </td>
                        <td className={`p-1.5 text-right tabular-nums font-medium ${deltaCls}`}>
                          {r.delta > 0 ? `+${fmtNum(r.delta)}` : fmtNum(r.delta)}
                        </td>
                        <td className="p-1 text-right" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="number"
                            min={0}
                            value={r.new_qty}
                            onChange={(e) => {
                              const val = Math.max(0, Math.round(Number(e.target.value) || 0));
                              setRows((prev) =>
                                prev.map((it) =>
                                  it.type_id === r.type_id
                                    ? {
                                        ...it,
                                        new_qty: val,
                                        import_qty: mode === "full" ? val : Math.max(0, val - it.old_qty),
                                        delta: val - it.old_qty,
                                      }
                                    : it
                                )
                              );
                            }}
                            className="w-24 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums"
                          />
                        </td>
                        <td className="p-1 text-right" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="number"
                            min={0}
                            step={0.01}
                            value={r.cost_price}
                            onChange={(e) => {
                              const val = Math.max(0, Number(e.target.value) || 0);
                              setRows((prev) =>
                                prev.map((it) => (it.type_id === r.type_id ? { ...it, cost_price: val } : it))
                              );
                            }}
                            className="w-28 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums"
                          />
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          <div
            className="shrink-0 flex items-center justify-between gap-2 text-[var(--text-secondary)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            <span className="truncate">{summaryText}</span>
            <span className="shrink-0">右键行可批量设卖/买/均价、×倍率、跨机库调拨</span>
          </div>
          {unmatched.length > 0 && (
            <div className="shrink-0 text-[var(--accent-yellow)] truncate" style={{ fontSize: "var(--fs-xs)" }}>
              未匹配行：{unmatched.slice(0, 8).join("、")}
              {unmatched.length > 8 ? ` 等 ${unmatched.length} 项` : ""}
            </div>
          )}
        </div>
      </RhineDialog>

      {/* 导入审阅表右键菜单 */}
      {menuPos && (
        <div
          ref={menuRef}
          style={{
            left: clampedPos?.left ?? menuPos.x,
            top: clampedPos?.top ?? menuPos.y,
            fontSize: "var(--fs-base)",
          }}
          className="fixed z-[120] min-w-[200px] bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl py-1 rhine-frame"
          onMouseDown={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              setMenuPos(null);
              void applyMarketPricesToSelected("sell", 1);
            }}
          >
            设置为卖单价
          </button>
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              setMenuPos(null);
              void applyMarketPricesToSelected("buy", 1);
            }}
          >
            设置为买单价
          </button>
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              setMenuPos(null);
              void applyMarketPricesToSelected("avg", 1);
            }}
          >
            设置为均价
          </button>
          <div className="my-1 border-t border-[var(--border)]" />
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 text-[var(--accent-red)] hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              setMenuPos(null);
              deleteSelectedRows();
            }}
          >
            {selectedIds.size > 1 ? `删除选中行 (${selectedIds.size})` : "删除该行"}
          </button>
          <div className="my-1 border-t border-[var(--border)]" />
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              setMenuPos(null);
              void applyMarketPricesToSelected("sell", discount);
            }}
          >
            卖价 × {discount.toFixed(2)}
          </button>
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              setMenuPos(null);
              void applyMarketPricesToSelected("buy", discount);
            }}
          >
            买价 × {discount.toFixed(2)}
          </button>
          {otherHangars.length > 0 && (
            <>
              <div className="my-1 border-t border-[var(--border)]" />
              <div
                className="px-3 py-1 text-[var(--text-secondary)] font-medium"
                style={{ fontSize: "var(--fs-xs)" }}
              >
                来自其他机库
              </div>
              {otherHangars.map((h) => (
                <button
                  key={h.id}
                  type="button"
                  className="w-full text-left pl-5 pr-3 py-1 hover:bg-[var(--bg-hover)] cursor-pointer truncate"
                  onClick={() => {
                    setMenuPos(null);
                    setPickSourceHangar(h);
                  }}
                >
                  {getHangarDisplayLabel(h)}
                </button>
              ))}
            </>
          )}
          <div className="my-1 border-t border-[var(--border)]" />
          <button
            type="button"
            className="w-full text-left px-3 py-1.5 hover:bg-[var(--bg-hover)] cursor-pointer"
            onClick={() => {
              setMenuPos(null);
              filterNoChangeRows();
            }}
          >
            过滤无变化项
          </button>
        </div>
      )}

      {/* 跨机库选物弹窗 */}
      <HangarPickDialog
        open={Boolean(pickSourceHangar)}
        onOpenChange={(o) => !o && setPickSourceHangar(null)}
        sourceHangar={pickSourceHangar}
        onConfirm={handlePickedFromHangar}
      />

      {/* 全量同步清零二次确认 */}
      <RhineDialog
        open={confirmClearOpen}
        onOpenChange={setConfirmClearOpen}
        title="确认清零缺失物品"
        subtitle="全量库存修正保护"
        width={440}
        defaultReject
        footer={
          <>
            <RhineButton data-rhine-cancel="" onClick={() => setConfirmClearOpen(false)}>
              取消
            </RhineButton>
            <RhineButton
              variant="danger"
              onClick={() => {
                setConfirmClearOpen(false);
                void executeApply();
              }}
            >
              确认清零并落库
            </RhineButton>
          </>
        }
      >
        <div className="space-y-2" style={{ fontSize: "var(--fs-base)" }}>
          <p className="text-[var(--text-primary)]">
            当前全量修正已勾选 <b className="text-[var(--accent-red)]">{missingCheckedCount}</b>{" "}
            项「待清零」物品（机库现有、剪贴板中未出现），提交后将从目标机库中清空/删除。
          </p>
          <p className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
            如仅想补充新物品而不清零现有库存，请改用「增量粘贴」或取消勾选对应行。
          </p>
        </div>
      </RhineDialog>

      {/* 导入完成核账变动表 */}
      <ImportChangeDialog
        open={changeDialogState.open}
        onOpenChange={(o) => setChangeDialogState((prev) => ({ ...prev, open: o }))}
        changes={changeDialogState.changes}
        addedCount={changeDialogState.added}
        movedCount={changeDialogState.moved}
      />
    </>
  );
};

/* ============================================================================
 * 5. 从钱包交易记录粘贴导入对话框 (WalletPurchaseImportDialog)
 * ========================================================================== */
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
  const pushToast = useShellStore((s) => s.pushToast);
  const [hangarId, setHangarId] = useState<number>(defaultHangarId ?? hangars[0]?.id ?? 0);
  const [rawText, setRawText] = useState("");
  const [rows, setRows] = useState<WalletPreviewRow[]>([]);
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

  const runPreview = async (textOverride?: string) => {
    const text = textOverride ?? rawText;
    if (!text.trim()) {
      setRows([]);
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
      }>("POST", "/api/inventory/items/wallet-import-preview", {
        hangar_id: hangarId,
        text,
      });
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
      setError(`解析钱包交易记录失败：${String(err)}`);
    } finally {
      setLoading(false);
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
        "/api/inventory/items/wallet-import-apply",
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
      pushToast("钱包交易入库完成", `已按加权成本入库 ${res.applied ?? selected.length} 条买入记录`, "success");
      onApplied();
      onOpenChange(false);
      setChangeState({ open: true, changes, added: Number(res.applied ?? selected.length) });
    } catch (err) {
      setError(`入库失败：${String(err)}`);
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
        title="从钱包交易记录粘贴"
        subtitle="解析「钱包 → 交易记录」负 ISK 买入行并按成交单价加权入库"
        width={860}
        height={600}
        error={error}
        footer={
          <>
            <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
            <RhineButton
              variant="primary"
              disabled={applying || checkedRows.length === 0}
              onClick={() => void applyImport()}
            >
              {applying ? "入库中..." : `确认加权入库 (${checkedRows.length})`}
            </RhineButton>
          </>
        }
      >
        <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
          <div className="flex items-center gap-2 flex-wrap shrink-0">
            <select
              value={hangarId}
              onChange={(e) => setHangarId(Number(e.target.value))}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            >
              {hangars.map((h) => (
                <option key={h.id} value={h.id}>
                  入库机库：{getHangarDisplayLabel(h)}
                </option>
              ))}
            </select>
            <RhineButton
              size="compact"
              onClick={async () => {
                const clip = (await readFromClipboard()) || rawText;
                setRawText(clip);
                await runPreview(clip);
              }}
            >
              读取剪贴板并解析
            </RhineButton>
            <RhineButton size="compact" variant="primary" disabled={loading} onClick={() => void runPreview()}>
              {loading ? "解析中..." : "刷新预览"}
            </RhineButton>
            {(stats.sales ?? 0) > 0 && <RhineBadge tone="neutral">已忽略卖出 {stats.sales} 行</RhineBadge>}
            {(stats.unparsed ?? 0) > 0 && <RhineBadge tone="yellow">无法解析 {stats.unparsed} 行</RhineBadge>}
          </div>

          <textarea
            value={rawText}
            onChange={(e) => setRawText(e.target.value)}
            placeholder="在游戏「钱包 → 交易记录」中 Ctrl+A / Ctrl+C 后粘贴到这里..."
            className="h-24 shrink-0 w-full bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] p-2 outline-none focus:border-[var(--primary)] resize-none selectable"
          />

          <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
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
                  <th className="p-1.5 text-left font-medium">物品名称</th>
                  <th className="p-1.5 text-right font-medium w-24">买入数量</th>
                  <th className="p-1.5 text-right font-medium w-28">成交单价</th>
                  <th className="p-1.5 text-right font-medium w-28">小计 (ISK)</th>
                  <th className="p-1.5 text-left font-medium w-36">交易时间</th>
                </tr>
              </thead>
              <tbody>
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="p-8 text-center text-[var(--text-secondary)]">
                      粘贴钱包交易记录后点击「刷新预览」查看买入明细
                    </td>
                  </tr>
                ) : (
                  rows.map((r, idx) => (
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
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div
            className="shrink-0 flex items-center justify-between text-[var(--text-secondary)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            <span>
              已勾选 <b className="text-[var(--text-bright)]">{checkedRows.length}</b> 条买入记录
              {unmatched.length > 0 ? ` · 未匹配 ${unmatched.length} 项` : ""}
            </span>
            <span className="tabular-nums">
              入库总金额：<b className="text-[var(--primary)]">{fmtIsk(totalSpend, 2)} ISK</b>
            </span>
          </div>
        </div>
      </RhineDialog>

      <ImportChangeDialog
        open={changeState.open}
        onOpenChange={(o) => setChangeState((prev) => ({ ...prev, open: o }))}
        changes={changeState.changes}
        addedCount={changeState.added}
        title="钱包买入记录入库汇总"
      />
    </>
  );
};

/* ============================================================================
 * 6. 批量设置成本价对话框 (BatchCostPriceDialog)
 * ========================================================================== */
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
  const pushToast = useShellStore((s) => s.pushToast);
  const [mode, setMode] = useState<"market" | "manual">("market");
  const [hub, setHub] = useState<string>("Jita");
  const [priceType, setPriceType] = useState<"sell" | "buy" | "avg">("sell");
  const [multiplier, setMultiplier] = useState<number>(1.0);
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
        if (typeof ps?.mat_mult === "number" && ps.mat_mult > 0) setMultiplier(ps.mat_mult);
      })
      .catch(() => {});
  }, [open, items]);

  const handleSave = async () => {
    setError("");
    const itemIds = items.map((i) => i.id);
    if (!itemIds.length) return;

    if (mode === "manual") {
      const cost = Number(costValue);
      if (Number.isNaN(cost) || cost < 0) {
        setError("请输入不小于 0 的成本价");
        return;
      }
      setSaving(true);
      try {
        const res = await apiSend<{ updated?: number }>("POST", "/api/inventory/items/batch-cost", {
          mode: "manual",
          item_ids: itemIds,
          cost_price: cost,
        });
        pushToast("批量更新成功", `已更新 ${res.updated ?? itemIds.length} 项成本价为 ${fmtIsk(cost, 2)} ISK`, "success");
        onUpdated();
        onOpenChange(false);
      } catch (err) {
        setError(`更新失败：${String(err)}`);
      } finally {
        setSaving(false);
      }
      return;
    }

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
          ? `；${skipCount} 项无市场价未更新${skipped.length > 0 ? `（${skipped.slice(0, 3).join("、")}）` : ""}`
          : "";
      pushToast(
        "已按市价批量定价",
        `已更新 ${res.updated ?? itemIds.length} 项（${hub} ${priceType} ×${multiplier.toFixed(2)}）${skipMsg}`,
        "success"
      );
      onUpdated();
      onOpenChange(false);
    } catch (err) {
      setError(`按市场价批量更新失败：${String(err)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="批量修改单位成本价"
      subtitle={`已选 ${items.length} 条库存记录`}
      width={500}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || items.length === 0} onClick={() => void handleSave()}>
            {saving ? "保存中..." : "确定"}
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
            按市场价批量定价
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
            手动统一设价
          </button>
        </div>

        <div className="max-h-28 overflow-auto border border-[var(--border)] rounded-[2px] p-2 bg-[var(--bg-surface)]" style={{ fontSize: "var(--fs-sm)" }}>
          {items.slice(0, 20).map((it) => (
            <div key={it.id} className="flex justify-between py-0.5">
              <span className="truncate">{it.name}</span>
              <span className="text-[var(--text-secondary)] tabular-nums ml-2">原：{fmtIsk(it.cost_price, 2)}</span>
            </div>
          ))}
          {items.length > 20 && <div className="text-[var(--text-secondary)] mt-1">...共 {items.length} 项</div>}
        </div>

        {mode === "market" ? (
          <div className="space-y-2.5">
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">贸易中心</span>
              <select
                value={hub}
                onChange={(e) => setHub(e.target.value)}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {TRADE_HUBS.map((h) => (
                  <option key={h.name} value={h.name}>
                    {h.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">价格来源</span>
              <select
                value={priceType}
                onChange={(e) => setPriceType(e.target.value as "sell" | "buy" | "avg")}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                <option value="sell">卖单价 (Sell)</option>
                <option value="buy">买单价 (Buy)</option>
                <option value="avg">均价 (Avg)</option>
              </select>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0">材料倍率</span>
              <RhineInput
                type="number"
                min={0.1}
                max={10}
                step={0.05}
                value={multiplier}
                onChange={(e) => setMultiplier(Math.min(10, Math.max(0.1, Number(e.target.value) || 1.0)))}
                className="w-32 text-right tabular-nums"
              />
              <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                × 市场价
              </span>
            </div>
            <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
              材料倍率与工业规划页共用同一设置，确定后同步写回。
            </div>
          </div>
        ) : (
          <RhineInput
            label="统一成本价 (ISK)"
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

/* ============================================================================
 * 7. 蓝图规划录入对话框 (BlueprintPlanDialog)
 * ========================================================================== */
export type BlueprintPlanActivity =
  | "manufacturing"
  | "copying"
  | "invention"
  | "research_material"
  | "research_time";

interface BlueprintPlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  blueprint: Record<string, unknown> | null;
  initialActivity?: BlueprintPlanActivity;
  hangars?: HangarOption[];
  onCreated?: () => void;
}

function isBlueprintBpo(bp: Record<string, unknown> | null): boolean {
  if (!bp) return true;
  if (bp.is_bpo !== undefined) return Boolean(bp.is_bpo);
  if (bp.is_copy !== undefined) return !Boolean(bp.is_copy);
  return true;
}

export const BlueprintPlanDialog: React.FC<BlueprintPlanDialogProps> = ({
  open,
  onOpenChange,
  blueprint,
  initialActivity,
  hangars: hangarsProp,
  onCreated,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const [activity, setActivity] = useState<BlueprintPlanActivity>("copying");
  const [copies, setCopies] = useState(1);
  const [runsPerCopy, setRunsPerCopy] = useState(1);
  const [runs, setRuns] = useState(1);
  const [parallels, setParallels] = useState(1);
  const [currentLevel, setCurrentLevel] = useState(0);
  const [targetLevel, setTargetLevel] = useState(10);
  const [decryptorId, setDecryptorId] = useState<number | null>(null);
  const [hangars, setHangars] = useState<HangarOption[]>(hangarsProp || []);
  const [matHangarId, setMatHangarId] = useState<number>(0);
  const [outHangarId, setOutHangarId] = useState<number>(0);
  const [outTouched, setOutTouched] = useState(false);
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const isBpo = useMemo(() => isBlueprintBpo(blueprint), [blueprint]);

  useEffect(() => {
    if (!open) return;
    setError("");
    setOutTouched(false);
    if (hangarsProp && hangarsProp.length > 0) {
      setHangars(hangarsProp);
    } else {
      void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
        .then((res) => setHangars(res.items || []))
        .catch(() => {});
    }
  }, [open, hangarsProp]);

  useEffect(() => {
    if (!open || !blueprint) return;
    const bpo = isBlueprintBpo(blueprint);
    const defaultAct: BlueprintPlanActivity = initialActivity ?? (bpo ? "copying" : "invention");
    setActivity(defaultAct);
    setCopies(1);
    setRunsPerCopy(Math.max(1, Number(blueprint.max_production_limit ?? blueprint.runs ?? 1)));
    setRuns(Math.max(1, bpo ? 1 : Number(blueprint.runs ?? 1)));
    setParallels(1);
    setDecryptorId(null);
    const curMe = Number(blueprint.me_level ?? blueprint.me ?? 0);
    const curTe = Number(blueprint.te_level ?? blueprint.te ?? 0);
    if (defaultAct === "research_time") {
      setCurrentLevel(curTe);
      setTargetLevel(Math.min(20, Math.max(curTe + 2, 20)));
    } else {
      setCurrentLevel(curMe);
      setTargetLevel(Math.min(10, Math.max(curMe + 1, 10)));
    }
    const hid = Number(blueprint.hangar_id ?? hangarsProp?.[0]?.id ?? 0);
    setMatHangarId(hid);
    setOutHangarId(hid);
    setNotes("");
  }, [open, blueprint, initialActivity, hangarsProp]);

  useEffect(() => {
    if (!blueprint) return;
    if (activity === "research_material") {
      const cur = Number(blueprint.me_level ?? blueprint.me ?? 0);
      setCurrentLevel(cur);
      setTargetLevel(Math.min(10, Math.max(cur + 1, 10)));
    } else if (activity === "research_time") {
      const cur = Number(blueprint.te_level ?? blueprint.te ?? 0);
      setCurrentLevel(cur);
      setTargetLevel(Math.min(20, Math.max(cur + 2, 20)));
    }
  }, [activity, blueprint]);

  const restrictionMessage = useMemo(() => {
    if (!blueprint) return "";
    if (activity === "copying" && !isBpo) {
      return "拷贝规划仅限蓝图原图 (BPO)，当前选中为拷贝蓝图 (BPC)。";
    }
    if ((activity === "research_material" || activity === "research_time") && !isBpo) {
      return "效率研究（ME/TE）仅限蓝图原图 (BPO)，当前选中为拷贝蓝图 (BPC)。";
    }
    if (activity === "invention" && isBpo) {
      return "发明规划仅限蓝图拷贝 (BPC)，当前选中为蓝图原图 (BPO)。";
    }
    return "";
  }, [blueprint, activity, isBpo]);

  const selectedDecryptor = useMemo(
    () => DECRYPTOR_OPTIONS.find((d) => d.type_id === decryptorId) || DECRYPTOR_OPTIONS[0],
    [decryptorId]
  );

  const submitPlan = async () => {
    if (!blueprint || restrictionMessage) return;
    if (
      (activity === "research_material" || activity === "research_time") &&
      targetLevel <= currentLevel
    ) {
      setError("目标等级必须高于当前等级");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const bpTypeId = Number(blueprint.blueprint_type_id ?? blueprint.type_id ?? 0);
      const bpName = String(blueprint.display_name ?? blueprint.zh_name ?? blueprint.name ?? bpTypeId);
      const payload: Record<string, unknown> = {
        blueprint_id: Number(blueprint.id ?? 0) || undefined,
        blueprint_type_id: bpTypeId,
        product_type_id: Number(blueprint.product_type_id ?? bpTypeId),
        product_name: String(blueprint.product_name ?? bpName),
        activity,
        parallels: Math.max(1, parallels),
        hangar_id: outHangarId || undefined,
        mat_hangar_id: matHangarId || undefined,
        out_hangar_id: outHangarId || undefined,
        notes: notes.trim() || `来自蓝图库：${bpName}`,
      };

      if (activity === "copying") {
        payload.copies = Math.max(1, copies);
        payload.runs = Math.max(1, runsPerCopy);
        payload.runs_per_copy = Math.max(1, runsPerCopy);
      } else if (activity === "invention") {
        payload.runs = Math.max(1, runs);
        payload.attempts = Math.max(1, runs);
        payload.decryptor_type_id = decryptorId;
      } else if (activity === "research_material") {
        payload.runs = 1;
        payload.current_level = currentLevel;
        payload.target_level = targetLevel;
        payload.me_level = targetLevel;
        payload.research_kind = "me";
      } else if (activity === "research_time") {
        payload.runs = 1;
        payload.current_level = currentLevel;
        payload.target_level = targetLevel;
        payload.te_level = targetLevel;
        payload.research_kind = "te";
      } else {
        payload.runs = Math.max(1, runs);
        payload.me_level = Number(blueprint.me_level ?? blueprint.me ?? 0);
        payload.te_level = Number(blueprint.te_level ?? blueprint.te ?? 0);
      }

      await apiSend("POST", "/api/industry/plans", payload);
      pushToast("已创建规划", `${bpName} (${activity})`, "success");
      onCreated?.();
      onOpenChange(false);
    } catch (err) {
      setError(`创建规划失败：${String(err)}`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="蓝图规划录入"
      subtitle={
        blueprint
          ? `${String(blueprint.display_name ?? blueprint.zh_name ?? blueprint.name ?? "")} · ${isBpo ? "原图 BPO" : "拷贝 BPC"}`
          : ""
      }
      width={520}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton
            variant="primary"
            disabled={submitting || !blueprint || Boolean(restrictionMessage)}
            onClick={() => void submitPlan()}
          >
            {submitting ? "提交中..." : "加入工业规划"}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col gap-3" style={{ fontSize: "var(--fs-base)" }}>
        <div className="flex items-center gap-2">
          <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">活动类型</span>
          <select
            value={activity}
            onChange={(e) => setActivity(e.target.value as BlueprintPlanActivity)}
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
          >
            <option value="copying">蓝图拷贝 (Copying · 仅 BPO)</option>
            <option value="invention">蓝图发明 (Invention · 仅 BPC)</option>
            <option value="research_material">材料效率研究 (ME · 仅 BPO)</option>
            <option value="research_time">时间效率研究 (TE · 仅 BPO)</option>
            <option value="manufacturing">直接制造 (Manufacturing)</option>
          </select>
        </div>

        {restrictionMessage && (
          <div
            className="px-2.5 py-2 rounded-[2px] border border-[var(--accent-yellow)]/60 bg-[var(--accent-yellow)]/10 text-[var(--accent-yellow)]"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {restrictionMessage}
          </div>
        )}

        {activity === "copying" && (
          <div className="grid grid-cols-2 gap-3">
            <RhineInput
              label="产出份数"
              type="number"
              min={1}
              max={1000}
              value={copies}
              onChange={(e) => setCopies(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label="每份流程"
              type="number"
              min={1}
              max={10000}
              value={runsPerCopy}
              onChange={(e) => setRunsPerCopy(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
          </div>
        )}

        {activity === "invention" && (
          <>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">解码器</span>
              <select
                value={decryptorId ?? ""}
                onChange={(e) => setDecryptorId(e.target.value ? Number(e.target.value) : null)}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {DECRYPTOR_OPTIONS.map((d) => (
                  <option key={d.type_id ?? "none"} value={d.type_id ?? ""}>
                    {d.type_id === null
                      ? d.name
                      : `${d.name}（成功率 ×${d.prob_mult}，流程 ${d.runs_mod >= 0 ? "+" : ""}${d.runs_mod}，ME ${d.me_mod >= 0 ? "+" : ""}${d.me_mod}，TE ${d.te_mod >= 0 ? "+" : ""}${d.te_mod}）`}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <RhineInput
                label="尝试次数"
                type="number"
                min={1}
                max={10000}
                value={runs}
                onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
                className="w-full text-right tabular-nums"
              />
              <RhineInput
                label="并行作业"
                type="number"
                min={1}
                max={100}
                value={parallels}
                onChange={(e) => setParallels(Math.max(1, Number(e.target.value) || 1))}
                className="w-full text-right tabular-nums"
              />
            </div>
            <div className="text-[var(--text-secondary)] pl-22" style={{ fontSize: "var(--fs-xs)" }}>
              共需尝试 {runs * parallels} 次 · 解码器：{selectedDecryptor.name}
            </div>
          </>
        )}

        {(activity === "research_material" || activity === "research_time") && (
          <div className="grid grid-cols-2 gap-3">
            <RhineInput
              label={activity === "research_material" ? "当前 ME" : "当前 TE"}
              type="number"
              min={0}
              max={activity === "research_material" ? 10 : 20}
              step={activity === "research_material" ? 1 : 2}
              value={currentLevel}
              onChange={(e) => setCurrentLevel(Math.max(0, Number(e.target.value) || 0))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label={activity === "research_material" ? "目标 ME" : "目标 TE"}
              type="number"
              min={activity === "research_material" ? 1 : 2}
              max={activity === "research_material" ? 10 : 20}
              step={activity === "research_material" ? 1 : 2}
              value={targetLevel}
              onChange={(e) =>
                setTargetLevel(
                  Math.min(activity === "research_material" ? 10 : 20, Math.max(0, Number(e.target.value) || 0))
                )
              }
              className="w-full text-right tabular-nums"
            />
          </div>
        )}

        {activity === "manufacturing" && (
          <div className="grid grid-cols-2 gap-3">
            <RhineInput
              label="流程数"
              type="number"
              min={1}
              value={runs}
              onChange={(e) => setRuns(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
            <RhineInput
              label="并行数"
              type="number"
              min={1}
              value={parallels}
              onChange={(e) => setParallels(Math.max(1, Number(e.target.value) || 1))}
              className="w-full text-right tabular-nums"
            />
          </div>
        )}

        {hangars.length > 0 && (
          <div className="space-y-2 pt-1 border-t border-[var(--border)]/60">
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">材料机库</span>
              <select
                value={matHangarId}
                onChange={(e) => {
                  const v = Number(e.target.value);
                  setMatHangarId(v);
                  if (!outTouched) setOutHangarId(v);
                }}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {hangars.map((h) => (
                  <option key={h.id} value={h.id}>
                    {getHangarDisplayLabel(h)}
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">输出机库</span>
              <select
                value={outHangarId}
                onChange={(e) => {
                  setOutTouched(true);
                  setOutHangarId(Number(e.target.value));
                }}
                className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
              >
                {hangars.map((h) => (
                  <option key={h.id} value={h.id}>
                    {getHangarDisplayLabel(h)}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        <div className="flex items-center gap-2">
          <span className="text-[var(--text-secondary)] w-20 shrink-0 text-right">备注</span>
          <input
            type="text"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="可选备注信息..."
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
          />
        </div>
      </div>
    </RhineDialog>
  );
};
