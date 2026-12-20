/**
 * 独立 OS 级置顶工具窗路由页面：产线启动小助手 / 采购小助手 / 贸易购物车 / 可制造物品浏览器。
 */

import React, { useEffect, useState } from "react";
import { apiGet, apiSend, fmtIsk, fmtNum } from "../../lib/api";
import { setToolOnTop } from "../../lib/desktop";
import { RhineBadge, RhineButton, RhineCard } from "../../components/ui/RhineControls";
import { RhineIcon } from "../../components/ui/RhineIcon";

const ToolWindowShell: React.FC<{
  winKey: string;
  title: string;
  children: React.ReactNode;
}> = ({ winKey, title, children }) => {
  const [onTop, setOnTop] = useState(true);

  const toggleTop = async () => {
    const next = !onTop;
    setOnTop(next);
    await setToolOnTop(winKey, next);
  };

  return (
    <div className="flex flex-col w-screen h-screen bg-[var(--bg-dark)] text-[var(--text-primary)] overflow-hidden">
      <div className="rhine-scanbar w-full shrink-0" />
      <header className="h-9 shrink-0 px-3 flex items-center justify-between bg-[var(--bg-surface)] border-b border-[var(--border)]">
        <div className="flex items-center gap-2 text-[12px] font-semibold text-[var(--text-bright)]">
          <span className="w-2 h-2 bg-[var(--primary)]" />
          <span>{title}</span>
          <RhineBadge tone={onTop ? "primary" : "neutral"}>{onTop ? "OS 置顶中" : "普通层"}</RhineBadge>
        </div>
        <RhineButton size="compact" variant={onTop ? "primary" : "default"} icon="push-pin" onClick={() => void toggleTop()}>
          {onTop ? "取消置顶" : "始终置顶"}
        </RhineButton>
      </header>
      <main className="flex-1 min-h-0 p-3 overflow-auto">{children}</main>
    </div>
  );
};

export const LauncherWindow: React.FC = () => {
  const [plans, setPlans] = useState<Record<string, unknown>[]>([]);
  useEffect(() => {
    void apiGet<{ items?: Record<string, unknown>[] }>("/api/industry/plans")
      .then((res) => setPlans(res.items || (Array.isArray(res) ? res : [])))
      .catch(() => {});
  }, []);
  return (
    <ToolWindowShell winKey="launcher" title="产线启动小助手">
      <RhineCard title={`待启动与运行中产线 (${plans.length})`} className="h-full">
        <div className="p-2 space-y-1.5 text-[12px]">
          {plans.length === 0 ? (
            <div className="py-8 text-center text-[var(--text-secondary)]">暂无产线计划</div>
          ) : (
            plans.map((p) => (
              <div key={String(p.id)} className="flex items-center justify-between px-3 py-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <span className="truncate font-medium">{String(p.product_name ?? p.bp_name ?? `#${p.id}`)}</span>
                <RhineBadge tone="cyan">{String(p.status ?? "pending")}</RhineBadge>
              </div>
            ))
          )}
        </div>
      </RhineCard>
    </ToolWindowShell>
  );
};

export const ProcurementWindow: React.FC = () => {
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  useEffect(() => {
    void apiGet<{ items?: Record<string, unknown>[] }>("/api/inventory/items")
      .then((res) => setItems(res.items || (Array.isArray(res) ? res : [])))
      .catch(() => {});
  }, []);
  return (
    <ToolWindowShell winKey="procurement" title="采购小助手">
      <RhineCard title={`当前机库备料参考 (${items.length})`} className="h-full">
        <div className="p-2 space-y-1 text-[12px]">
          {items.length === 0 ? (
            <div className="py-8 text-center text-[var(--text-secondary)]">暂无备料数据</div>
          ) : (
            items.slice(0, 60).map((it, i) => (
              <div key={i} className="flex items-center justify-between px-2.5 py-1.5 border-b border-[var(--border)]/40">
                <span className="truncate">{String(it.name ?? it.type_id ?? "—")}</span>
                <span className="tabular-nums text-[var(--text-secondary)]">{fmtNum(it.quantity as number)}</span>
              </div>
            ))
          )}
        </div>
      </RhineCard>
    </ToolWindowShell>
  );
};

export const TradeCartWindow: React.FC = () => {
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const load = () => {
    void apiGet<{ items: Record<string, unknown>[] }>("/api/commerce/trade/cart")
      .then((res) => setItems(res.items || []))
      .catch(() => {});
  };
  useEffect(() => {
    load();
  }, []);
  return (
    <ToolWindowShell winKey="trade-cart" title="贸易购物车">
      <RhineCard
        title={`待采购清单 (${items.length})`}
        className="h-full"
        extra={
          <RhineButton
            size="compact"
            onClick={async () => {
              await apiSend("DELETE", "/api/commerce/trade/cart/purchased");
              load();
            }}
          >
            清理已购
          </RhineButton>
        }
      >
        <div className="p-2 space-y-1.5 text-[12px]">
          {items.length === 0 ? (
            <div className="py-8 text-center text-[var(--text-secondary)]">购物车为空，可在「市场贸易」页右键加入</div>
          ) : (
            items.map((it, i) => (
              <div key={i} className="flex items-center justify-between px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
                <span className="truncate">{String(it.name ?? it.type_id ?? "—")}</span>
                <span className="tabular-nums text-[var(--accent-green)]">
                  ×{fmtNum(it.qty as number)} · {fmtIsk(it.sell_price as number)}
                </span>
              </div>
            ))
          )}
        </div>
      </RhineCard>
    </ToolWindowShell>
  );
};

export const ManufacturableWindow: React.FC = () => {
  const [items, setItems] = useState<{ type_id: number; zh_name: string; en_name: string }[]>([]);
  useEffect(() => {
    void apiGet<{ items: { type_id: number; zh_name: string; en_name: string }[] }>("/api/query/all-items?limit=120")
      .then((res) => setItems(res.items || []))
      .catch(() => {});
  }, []);
  return (
    <ToolWindowShell winKey="manufacturable" title="可制造物品浏览器">
      <RhineCard title={`可制造物品 (${items.length})`} className="h-full">
        <div className="p-2 grid grid-cols-2 gap-1.5 text-[12px]">
          {items.map((it) => (
            <div key={it.type_id} className="flex items-center gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <RhineIcon name="flask" size={13} className="text-[var(--primary)]" />
              <span className="truncate">{it.zh_name || it.en_name}</span>
            </div>
          ))}
        </div>
      </RhineCard>
    </ToolWindowShell>
  );
};
