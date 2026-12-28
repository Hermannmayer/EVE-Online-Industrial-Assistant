/**
 * 合同市场页「我的合同」Tab：拉取角色发起/接收的个人 ESI 合同并支持一键游戏内打开。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { RhineBadge, RhineButton } from "../../../components/ui/RhineControls";
import { apiFetch, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { fmtIskInt } from "../types";

export interface PersonalContractItem {
  contract_id: number;
  type?: string;
  status?: string;
  title?: string;
  price?: number;
  reward?: number;
  collateral?: number;
  buyout?: number;
  date_expired?: string;
  date_issued?: string;
  issuer_id?: number;
  assignee_id?: number;
  acceptor_id?: number;
  direction?: "outgoing" | "incoming" | "issued" | "received" | string;
  is_issuer?: boolean;
  volume?: number;
}

export interface MyContractsTabPaneProps {
  charName?: string;
  characterId?: number | null;
}

const TYPE_LABELS: Record<string, string> = {
  item_exchange: "物品交换",
  auction: "拍卖",
  courier: "快递",
  loan: "贷款",
  unknown: "未知",
};

const STATUS_META: Record<string, { label: string; tone: "neutral" | "cyan" | "green" | "yellow" | "red" }> = {
  outstanding: { label: "进行中", tone: "cyan" },
  in_progress: { label: "执行中", tone: "yellow" },
  finished_issuer: { label: "已完成(发起)", tone: "green" },
  finished_contractor: { label: "已完成(承接)", tone: "green" },
  finished: { label: "已完成", tone: "green" },
  cancelled: { label: "已取消", tone: "neutral" },
  rejected: { label: "已拒绝", tone: "red" },
  failed: { label: "已失败", tone: "red" },
  deleted: { label: "已删除", tone: "neutral" },
  reversed: { label: "已撤销", tone: "red" },
};

function fmtExpiry(raw?: string): string {
  if (!raw) return "—";
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw.slice(0, 16).replace("T", " ");
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function getDirectionMeta(item: PersonalContractItem): { label: string; tone: "cyan" | "yellow" | "neutral" } {
  const dir = String(item.direction || "").toLowerCase();
  if (item.is_issuer === true || dir === "outgoing" || dir === "issued" || dir === "发起") {
    return { label: "发起", tone: "cyan" };
  }
  if (item.is_issuer === false || dir === "incoming" || dir === "received" || dir === "接收") {
    return { label: "接收", tone: "yellow" };
  }
  return { label: dir || "—", tone: "neutral" };
}

function isScopeOrAuthError(message: string, status?: number): boolean {
  if (status === 401 || status === 403) return true;
  const lower = message.toLowerCase();
  return (
    lower.includes("403") ||
    lower.includes("scope") ||
    lower.includes("invalid_scope") ||
    lower.includes("read_character_contracts") ||
    lower.includes("未授权") ||
    lower.includes("权限") ||
    lower.includes("授权")
  );
}

export const MyContractsTabPane: React.FC<MyContractsTabPaneProps> = ({
  charName = "",
  characterId = null,
}) => {
  const pushToast = useShellStore((s) => s.pushToast);
  const openDialog = useShellStore((s) => s.openDialog);

  const [items, setItems] = useState<PersonalContractItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [needAuth, setNeedAuth] = useState(false);
  const [openingId, setOpeningId] = useState<number | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const rowVirtualizer = useVirtualizer({
    count: items.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 40,
    overscan: 10,
    initialRect: { width: 1000, height: 600 },
  });
  const virtualItems = rowVirtualizer.getVirtualItems();
  const useFallbackRows = items.length > 0 && virtualItems.length === 0;
  const renderedIndices = useFallbackRows
    ? items.slice(0, 50).map((_, idx) => idx)
    : virtualItems.map((vRow) => vRow.index);
  const padTop = !useFallbackRows && virtualItems.length > 0 ? virtualItems[0]!.start : 0;
  const padBottom =
    !useFallbackRows && virtualItems.length > 0
      ? Math.max(0, rowVirtualizer.getTotalSize() - virtualItems[virtualItems.length - 1]!.end)
      : 0;

  const fetchPersonal = useCallback(async () => {
    setLoading(true);
    setError("");
    setNeedAuth(false);
    try {
      const qs =
        characterId && Number.isFinite(characterId) && characterId > 0
          ? `?character_id=${encodeURIComponent(String(characterId))}`
          : "";
      const resp = await apiFetch(`/api/commerce/contracts/personal${qs}`, { method: "GET" });
      const data = (await resp.json().catch(() => ({}))) as {
        ok?: boolean;
        items?: PersonalContractItem[];
        error?: string;
        detail?: string;
      };
      if (!resp.ok || data.ok === false) {
        const msg = data.error || data.detail || `请求失败（HTTP ${resp.status}）`;
        setItems([]);
        setError(msg);
        setNeedAuth(isScopeOrAuthError(msg, resp.status));
        return;
      }
      setItems(Array.isArray(data.items) ? data.items : []);
    } catch (err) {
      const msg = String(err);
      setItems([]);
      setError(msg);
      setNeedAuth(isScopeOrAuthError(msg));
    } finally {
      setLoading(false);
    }
  }, [characterId]);

  useEffect(() => {
    void fetchPersonal();
  }, [fetchPersonal]);

  const handleOpenInGame = (contractId: number) => {
    setOpeningId(contractId);
    void apiSend<{ ok?: boolean; message?: string; error?: string }>(
      "POST",
      `/api/commerce/contracts/${contractId}/open-in-game`,
      { char_name: charName.trim() || undefined }
    )
      .then((res) => {
        pushToast(
          res.ok === false ? "游戏内打开失败" : "已发送打开指令",
          res.message || res.error || `合同 #${contractId}`,
          res.ok === false ? "warning" : "success"
        );
      })
      .catch((err) => {
        pushToast("游戏内打开失败", String(err), "error");
      })
      .finally(() => {
        setOpeningId((cur) => (cur === contractId ? null : cur));
      });
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2 p-2.5 overflow-hidden">
      {/* 顶栏操作 */}
      <div className="shrink-0 flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2 text-[12px] text-[var(--text-secondary)]">
          <span className="font-semibold text-[var(--text-bright)]">我的个人合同</span>
          {charName.trim() && (
            <RhineBadge tone="cyan">{charName.trim()}</RhineBadge>
          )}
          <span className="tabular-nums">共 {items.length} 条</span>
        </div>
        <div className="flex items-center gap-1.5">
          <RhineButton
            size="compact"
            icon="arrows-clockwise"
            disabled={loading}
            onClick={() => void fetchPersonal()}
          >
            {loading ? "拉取中…" : "刷新"}
          </RhineButton>
        </div>
      </div>

      {/* 权限不足 / 缺少 Scope 引导 */}
      {error && (
        <div
          className={`shrink-0 p-3 rounded-[2px] border flex items-center justify-between gap-3 flex-wrap ${
            needAuth
              ? "border-[var(--accent-yellow)]/60 bg-[var(--accent-yellow)]/10 text-[var(--text-primary)]"
              : "border-[var(--accent-red)]/60 bg-[var(--accent-red)]/10 text-[var(--accent-red)]"
          }`}
        >
          <div className="space-y-0.5 text-[12px]">
            <div className="font-semibold">
              {needAuth ? "缺少个人合同 ESI 授权或 Scope（esi-contracts.read_character_contracts.v1）" : "拉取个人合同失败"}
            </div>
            <div className="text-[11px] opacity-90">{error}</div>
          </div>
          {needAuth && (
            <RhineButton
              size="compact"
              variant="primary"
              onClick={() => openDialog("char-settings")}
            >
              前往 ESI 授权
            </RhineButton>
          )}
        </div>
      )}

      {/* 合同表格 */}
      <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)]">
        <table className="w-full border-collapse text-[12px] tabular-nums">
          <thead className="sticky top-0 z-10 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
            <tr>
              <th className="text-left font-medium px-2.5 py-2 whitespace-nowrap">方向</th>
              <th className="text-left font-medium px-2.5 py-2 whitespace-nowrap">类型</th>
              <th className="text-left font-medium px-2.5 py-2 whitespace-nowrap">状态</th>
              <th className="text-left font-medium px-2.5 py-2 min-w-[180px]">标题</th>
              <th className="text-right font-medium px-2.5 py-2 whitespace-nowrap">金额 (ISK)</th>
              <th className="text-right font-medium px-2.5 py-2 whitespace-nowrap">保证金 / 奖励</th>
              <th className="text-left font-medium px-2.5 py-2 whitespace-nowrap">到期时间</th>
              <th className="text-right font-medium px-2.5 py-2 whitespace-nowrap">操作</th>
            </tr>
          </thead>
          <tbody>
            {loading && items.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-10 text-center text-[var(--text-secondary)]">
                  正在拉取角色合同…
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-10 text-center text-[var(--text-secondary)]">
                  {error ? "暂无可展示的个人合同" : "当前角色暂无个人合同"}
                </td>
              </tr>
            ) : (
              <>
                {padTop > 0 && <tr><td colSpan={8} style={{ height: padTop, padding: 0, border: 0 }} /></tr>}
                {renderedIndices.map((idx) => {
                  const item = items[idx]!;
                  const dir = getDirectionMeta(item);
                const typeLabel = TYPE_LABELS[item.type || ""] || item.type || "—";
                const statusMeta = STATUS_META[item.status || ""] || {
                  label: item.status || "—",
                  tone: "neutral" as const,
                };
                const isCourier = item.type === "courier";
                const amountVal = isCourier ? item.reward : item.price;
                const colRewardParts: string[] = [];
                if (item.collateral != null && item.collateral > 0) {
                  colRewardParts.push(`押 ${fmtIskInt(item.collateral)}`);
                }
                if (item.reward != null && item.reward > 0) {
                  colRewardParts.push(`奖 ${fmtIskInt(item.reward)}`);
                }
                return (
                  <tr
                    key={item.contract_id}
                    className="border-b border-[var(--border)]/40 hover:bg-[var(--bg-hover)] transition-colors"
                  >
                    <td className="px-2.5 py-1.5 whitespace-nowrap">
                      <RhineBadge tone={dir.tone}>{dir.label}</RhineBadge>
                    </td>
                    <td className="px-2.5 py-1.5 whitespace-nowrap text-[var(--text-primary)]">
                      {typeLabel}
                    </td>
                    <td className="px-2.5 py-1.5 whitespace-nowrap">
                      <RhineBadge tone={statusMeta.tone}>{statusMeta.label}</RhineBadge>
                    </td>
                    <td className="px-2.5 py-1.5 text-[var(--text-bright)]">
                      <div className="truncate max-w-[360px]" title={item.title || `#${item.contract_id}`}>
                        {item.title || `合同 #${item.contract_id}`}
                      </div>
                      <div className="text-[10px] text-[var(--text-secondary)]">
                        #{item.contract_id}
                      </div>
                    </td>
                    <td className="px-2.5 py-1.5 text-right whitespace-nowrap text-[var(--text-bright)]">
                      {amountVal && amountVal > 0 ? fmtIskInt(amountVal) : "—"}
                    </td>
                    <td className="px-2.5 py-1.5 text-right whitespace-nowrap text-[var(--text-secondary)]">
                      {colRewardParts.length > 0 ? colRewardParts.join(" · ") : "—"}
                    </td>
                    <td className="px-2.5 py-1.5 whitespace-nowrap text-[var(--text-secondary)]">
                      {fmtExpiry(item.date_expired)}
                    </td>
                    <td className="px-2.5 py-1.5 text-right whitespace-nowrap">
                      <RhineButton
                        size="compact"
                        disabled={openingId === item.contract_id}
                        onClick={() => handleOpenInGame(item.contract_id)}
                      >
                        {openingId === item.contract_id ? "打开中…" : "游戏内打开"}
                      </RhineButton>
                    </td>
                  </tr>
                  );
                })}
                {padBottom > 0 && <tr><td colSpan={8} style={{ height: padBottom, padding: 0, border: 0 }} /></tr>}
              </>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
