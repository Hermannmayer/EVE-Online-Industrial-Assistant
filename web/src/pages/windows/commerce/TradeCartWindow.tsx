/**
 * TradeCartWindow — 贸易购物车独立窗口（1:1 复刻 TradeCartWindow.qml，6 列）。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import {
  copyToClipboard,
  dispatchAskAiFromToolWindow,
  getToolOnTop,
  setToolOnTop,
  subscribeDesktopReady,
} from "../../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard, WindowPinButton } from "../../../components/ui/RhineControls";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineContextMenu, type RhineMenuItem } from "../../../components/ui/RhineContextMenu";
import { useShellStore } from "../../../stores/useShellStore";
import type { CartGroup, CartRow, CartSummary } from "./types";

export const TradeCartWindow: React.FC = () => {
  const pushToast = useShellStore((s) => s.pushToast);
  const hydrate = useShellStore((s) => s.hydrate);
  const cartEventTick = useShellStore(
    (s) => (s.eventVersion.trade_cart_changed || 0) + (s.eventVersion.prices_updated || 0)
  );
  const settingsTick = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const prevCartTick = useRef(cartEventTick);
  const prevSettingsTick = useRef(settingsTick);

  const [groups, setGroups] = useState<CartGroup[]>([]);
  const [summary, setSummary] = useState<CartSummary>({ count: 0, amount: 0, volume: 0, profit: 0 });
  const [onTop, setOnTop] = useState(false);

  useEffect(() => {
    let active = true;
    const syncOnTop = () => {
      void getToolOnTop("trade-cart").then((val) => {
        if (active && typeof val === "boolean") setOnTop(val);
      });
    };
    syncOnTop();
    const unsub = subscribeDesktopReady(syncOnTop);
    return () => {
      active = false;
      unsub();
    };
  }, []);
  const [loading, setLoading] = useState(false);
  const [hintText, setHintText] = useState("");
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; row: CartRow } | null>(null);

  const applyCart = (res: { groups?: CartGroup[]; summary?: CartSummary }) => {
    setGroups(res.groups || []);
    setSummary(res.summary || { count: 0, amount: 0, volume: 0, profit: 0 });
  };

  const loadCart = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<{ groups: CartGroup[]; summary: CartSummary }>("/api/commerce/trade/cart");
      applyCart(res);
    } catch (err) {
      pushToast("读取购物车失败", String(err), "error");
    } finally {
      setLoading(false);
    }
  }, [pushToast]);

  useEffect(() => {
    void loadCart();
  }, [loadCart]);

  useEffect(() => {
    if (prevCartTick.current === cartEventTick) return;
    prevCartTick.current = cartEventTick;
    void loadCart();
  }, [cartEventTick, loadCart]);

  useEffect(() => {
    if (prevSettingsTick.current === settingsTick) return;
    prevSettingsTick.current = settingsTick;
    void hydrate();
  }, [settingsTick, hydrate]);

  useEffect(() => {
    if (!ctxMenu) return;
    const onDown = () => setCtxMenu(null);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setCtxMenu(null);
    };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", onDown);
      window.removeEventListener("keydown", onKey);
    };
  }, [ctxMenu]);

  const toggleTop = async (next: boolean) => {
    setOnTop(next);
    await setToolOnTop("trade-cart", next);
  };

  const updateRow = async (row: CartRow, patch: { qty?: number; toggle_purchased?: boolean }) => {
    try {
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>(
        "PATCH",
        "/api/commerce/trade/cart/items",
        { group_index: row.group_index, row_index: row.row_index, ...patch }
      );
      applyCart(res);
    } catch (err) {
      pushToast("更新失败", String(err), "error");
    }
  };

  const deleteRow = async (row: CartRow) => {
    try {
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary }>(
        "DELETE",
        `/api/commerce/trade/cart/items?group_index=${row.group_index}&row_index=${row.row_index}`
      );
      applyCart(res);
      setHintText(`已移除：${row.name}`);
      pushToast("已移除", row.name, "info");
    } catch (err) {
      pushToast("移除失败", String(err), "error");
    }
  };

  const clearPurchased = async () => {
    try {
      const res = await apiSend<{ groups: CartGroup[]; summary: CartSummary; removed_count?: number }>(
        "DELETE",
        "/api/commerce/trade/cart/purchased"
      );
      applyCart(res);
      setHintText(`已清理 ${res.removed_count ?? 0} 条已购买项`);
      pushToast("清理完成", `已清理 ${res.removed_count ?? 0} 条已购项`, "success");
    } catch (err) {
      pushToast("清理失败", String(err), "error");
    }
  };

  const copyMultibuy = () => {
    const lines: string[] = [];
    for (const grp of groups) {
      for (const row of grp.rows) {
        if (row.purchased) continue;
        lines.push(`${row.name}\t${row.qty}`);
      }
    }
    if (lines.length === 0) {
      pushToast("无可复制条目", "当前没有未购买的条目", "info");
      return;
    }
    void copyToClipboard(lines.join("\n"));
    setHintText(`已复制 Multibuy 清单（${lines.length} 项）`);
    pushToast("已复制 Multibuy", `共 ${lines.length} 项未购买条目`, "success");
  };

  return (
    <div className="flex flex-col w-full h-screen p-3 gap-2.5 bg-[var(--bg-dark)] text-[var(--text-primary)]">
      {/* 顶栏 */}
      <div className="flex items-center justify-between gap-2 shrink-0 flex-wrap">
        <div className="flex items-center gap-2">
          <img src="/assets/app.png" alt="" className="w-4 h-4 object-contain shrink-0" draggable={false} />
          <h1 className="text-[14px] font-semibold">贸易购物车</h1>
          <RhineBadge tone="cyan">{summary.count} 项</RhineBadge>
        </div>
        <div className="flex items-center gap-2">
          <RhineButton
            size="compact"
            icon="star"
            disabled={groups.length === 0}
            onClick={() =>
              dispatchAskAiFromToolWindow(
                `请复检当前贸易购物车（共 ${summary.count} 项，总金额 ${fmtNum(summary.amount, 0)} ISK，总体积 ${fmtNum(
                  summary.volume,
                  2
                )} m³，预计利润 ${fmtNum(summary.profit, 0)} ISK），排查装船体积、深度滑点与流动性风险。`
              )
            }
          >
            AI 装船与滑点复检
          </RhineButton>
          <RhineButton size="compact" onClick={copyMultibuy} disabled={groups.length === 0}>
            复制 Multibuy
          </RhineButton>
          <RhineButton size="compact" onClick={() => void loadCart()} disabled={loading}>
            刷新
          </RhineButton>
          <RhineButton size="compact" variant="danger" disabled={groups.length === 0} onClick={() => void clearPurchased()}>
            清理已购买
          </RhineButton>
          <WindowPinButton pinned={onTop} onToggle={() => void toggleTop(!onTop)} className="ml-1" />
        </div>
      </div>

      {/* 方向分组列表（精确 6 列：图标 / 名称 / 价差 / 数量 / 总计金额 / 操作） */}
      <div className="flex-1 min-h-0 overflow-auto flex flex-col gap-3">
        {groups.length === 0 ? (
          <div className="flex-1 flex items-center justify-center border border-[var(--border)] rounded-[2px] text-[12px] text-[var(--text-secondary)] px-4 text-center">
            购物车是空的 — 在「市场贸易」页的排行表里点每行的「加入购物车」
          </div>
        ) : (
          groups.map((grp) => (
            <RhineCard key={grp.key} title={grp.label} rhineFrame>
              <div className="border border-[var(--border)]/60 rounded-[2px] overflow-hidden">
                <table className="w-full text-[12px] border-collapse">
                  <thead className="bg-[var(--bg-surface-light)] text-[var(--text-secondary)] text-[11px]">
                    <tr>
                      <th className="p-1.5 w-[38px] text-center" aria-label="图标" />
                      <th className="p-1.5 text-left">名称</th>
                      <th className="p-1.5 text-right w-[105px]">价差</th>
                      <th className="p-1.5 text-right w-[104px]">数量</th>
                      <th className="p-1.5 text-right w-[122px]">总计金额</th>
                      <th className="p-1.5 text-center w-[124px]">操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {grp.rows.map((row) => {
                      const iconSrc = row.icon_url || (row.type_id ? `/api/icons/${row.type_id}.png` : "");
                      const amountVal = row.amount ?? row.price_a * row.qty;
                      const spreadCls =
                        row.spread > 0
                          ? "text-[var(--accent-green)]"
                          : row.spread < 0
                          ? "text-[var(--accent-red)]"
                          : "text-[var(--text-primary)]";
                      return (
                        <tr
                          key={`${grp.key}-${row.row_index}-${row.type_id}`}
                          className={`border-t border-[var(--border)]/40 hover:bg-[var(--row-hover-bg)] ${
                            row.purchased ? "text-[var(--text-secondary)]" : ""
                          }`}
                          onDoubleClick={() => {
                            void copyToClipboard(row.name);
                            setHintText(`已复制：${row.name}`);
                            pushToast("已复制", row.name, "success");
                          }}
                          onContextMenu={(e) => {
                            e.preventDefault();
                            setCtxMenu({ x: e.clientX, y: e.clientY, row });
                          }}
                        >
                          <td className="p-1 text-center">
                            <ItemIcon typeId={row.type_id} url={iconSrc} size={24} className="mx-auto" />
                          </td>
                          <td
                            className={`p-1.5 truncate max-w-[260px] ${row.purchased ? "line-through" : ""}`}
                            title={row.en_name || row.name}
                          >
                            {row.name}
                          </td>
                          <td className={`p-1.5 text-right tabular-nums ${row.purchased ? "opacity-60" : spreadCls}`}>
                            {row.spread_text || fmtNum(row.spread, 2)}
                          </td>
                          <td className="p-1.5 text-right">
                            <input
                              type="number"
                              min={1}
                              max={100000000}
                              defaultValue={row.qty}
                              key={`qty-${row.group_index}-${row.row_index}-${row.qty}`}
                              onBlur={(e) => {
                                const next = Math.max(1, Number(e.target.value) || 1);
                                if (next !== row.qty) void updateRow(row, { qty: next });
                              }}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                              }}
                              className="w-20 text-right bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 tabular-nums outline-none focus:border-[var(--primary)]"
                            />
                          </td>
                          <td className="p-1.5 text-right tabular-nums">
                            {row.amount_text || fmtNum(amountVal, 2)}
                          </td>
                          <td className="p-1.5 text-center">
                            <div className="flex items-center justify-center gap-1.5">
                              <RhineButton
                                size="compact"
                                variant={row.purchased ? "default" : "primary"}
                                onClick={() => void updateRow(row, { toggle_purchased: true })}
                              >
                                {row.purchased ? "已购买" : "标记购买"}
                              </RhineButton>
                              <button
                                type="button"
                                title="移除"
                                onClick={() => void deleteRow(row)}
                                className="text-[11px] text-[var(--accent-red)] hover:underline cursor-pointer"
                              >
                                移除
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {grp.summary && (
                <div className="text-[11px] text-[var(--text-secondary)] mt-1.5 px-1">{grp.summary}</div>
              )}
            </RhineCard>
          ))
        )}
      </div>

      {/* 底部汇总 */}
      <div className="shrink-0 space-y-1">
        <div className="text-[12px] font-semibold tabular-nums text-[var(--text-primary)] px-2 py-1.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px]">
          合计 {summary.count} 项 · 金额 {fmtNum(summary.amount, 0)} · 体积 {fmtNum(summary.volume, 2)} m³ · 预计利润{" "}
          <span
            className={
              summary.profit > 0
                ? "text-[var(--accent-green)]"
                : summary.profit < 0
                ? "text-[var(--accent-red)]"
                : ""
            }
          >
            {fmtNum(summary.profit, 0)}
          </span>
        </div>
        {hintText && <div className="text-[11px] text-[var(--text-secondary)] truncate px-1">{hintText}</div>}
      </div>

      <RhineContextMenu
        open={Boolean(ctxMenu)}
        x={ctxMenu?.x ?? 0}
        y={ctxMenu?.y ?? 0}
        items={
          ctxMenu
            ? ([
                {
                  key: "copy-name",
                  label: `复制名称: ${ctxMenu.row.name}`,
                  onClick: () => {
                    const name = ctxMenu.row.name;
                    void copyToClipboard(name);
                    pushToast("已复制名称", name, "success");
                  },
                },
                {
                  key: "copy-multibuy",
                  label: "复制 Multibuy 行",
                  onClick: () => {
                    const line = `${ctxMenu.row.name}\t${ctxMenu.row.qty}`;
                    void copyToClipboard(line);
                    pushToast("已复制 Multibuy", line, "success");
                  },
                },
                {
                  key: "toggle-purchased",
                  label: ctxMenu.row.purchased ? "取消已购标记" : "标记为已购买",
                  onClick: () => void updateRow(ctxMenu.row, { toggle_purchased: true }),
                },
                { key: "sep-del", divider: true },
                {
                  key: "delete-row",
                  label: "从购物车移除",
                  danger: true,
                  onClick: () => void deleteRow(ctxMenu.row),
                },
              ] as RhineMenuItem[])
            : []
        }
        onClose={() => setCtxMenu(null)}
      />
    </div>
  );
};
