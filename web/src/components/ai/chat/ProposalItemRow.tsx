/** AI 提案卡片中的单个可勾选项目行：排产次数、并发、缺口与阈值编辑。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";
import { isRunEditableKind, isThresholdKind, proposalKindLabel } from "./helpers";
import type { AiChatController } from "./useAiChat";
import type { AiProposal, AppliedUndoState, ProposalDraftState, ProposalItem } from "./types";

interface ProposalItemRowProps {
  pid: string;
  proposal: AiProposal;
  item: ProposalItem;
  idx: number;
  draft: ProposalDraftState;
  applied?: AppliedUndoState;
  isComposite: boolean;
  updateProposalDraft: AiChatController["updateProposalDraft"];
}

export const ProposalItemRow: React.FC<ProposalItemRowProps> = ({
  pid,
  proposal,
  item,
  idx,
  draft,
  applied,
  isComposite,
  updateProposalDraft,
}) => {
  const { t } = useTranslation();
  const curRuns = draft.runOverrides[idx] ?? item.runs ?? item.quantity ?? 1;
  const showRunCtrl = isRunEditableKind(proposal.kind) && !applied?.note;
  const showRunsText =
    isRunEditableKind(proposal.kind) ||
    proposal.kind === "purchase" ||
    proposal.kind === "trade_cart_apply" ||
    item.runs !== undefined ||
    item.quantity !== undefined;
  const showThresholds = isThresholdKind(proposal.kind, item);
  const subKind = item.sub_kind || item.kind;
  const checked = draft.checked[idx] ?? true;

  return (
    <div
      className="space-y-1 py-0.5 border-b border-[var(--border)]/30 last:border-b-0"
      style={{ fontSize: "var(--fs-sm)" }}
    >
      <div className="flex items-center gap-1.5">
        <input
          type="checkbox"
          checked={checked}
          disabled={Boolean(applied?.note)}
          onChange={(e) =>
            updateProposalDraft(pid, (cur) => ({
              ...cur,
              checked: { ...cur.checked, [idx]: e.target.checked },
            }))
          }
          className="accent-[var(--primary)]"
        />
        {isComposite && subKind && (
          <RhineBadge tone="neutral">
            <span style={{ fontSize: "var(--fs-xs)" }}>{proposalKindLabel(subKind, t)}</span>
          </RhineBadge>
        )}
        <span className="flex-1 truncate text-[var(--text-primary)]">
          {item.name}
          {showRunsText ? `  ×${curRuns}` : ""}
        </span>
        {item.parallels !== undefined && item.parallels > 0 && (
          <span
            className="shrink-0 px-1 py-0.2 rounded-[2px] border border-[var(--accent-cyan)]/50 text-[var(--accent-cyan)] tabular-nums"
            style={{ fontSize: "var(--fs-xs)" }}
          >
            {t("common.ai.proposal.parallels", { count: item.parallels })}
          </span>
        )}
        {showRunCtrl && (
          <div className="inline-flex items-center gap-0.5 shrink-0">
            <RhineButton
              size="compact"
              disabled={curRuns <= 1}
              onClick={() =>
                updateProposalDraft(pid, (cur) => ({
                  ...cur,
                  runOverrides: { ...cur.runOverrides, [idx]: Math.max(1, curRuns - 1) },
                }))
              }
            >
              −
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() =>
                updateProposalDraft(pid, (cur) => ({
                  ...cur,
                  runOverrides: { ...cur.runOverrides, [idx]: curRuns + 1 },
                }))
              }
            >
              +
            </RhineButton>
          </div>
        )}
        <span
          className={`shrink-0 tabular-nums ${
            (item.missing_count ?? 0) > 0
              ? "text-[var(--text-secondary)]"
              : "text-[var(--accent-green)]"
          }`}
          style={{ fontSize: "var(--fs-xs)" }}
        >
          {item.note || item.summary
            ? item.note || item.summary
            : (item.missing_count ?? 0) > 0
            ? t("common.ai.proposal.missing", { count: item.missing_count })
            : showThresholds
            ? ""
            : t("common.ai.proposal.complete")}
        </span>
      </div>

      {showThresholds && (
        <div
          className="flex items-center gap-2 pl-5 text-[var(--text-secondary)]"
          style={{ fontSize: "var(--fs-xs)" }}
        >
          <label className="inline-flex items-center gap-1">
            <span>{t("common.ai.proposal.buyThreshold")}</span>
            <input
              type="number"
              step="any"
              disabled={Boolean(applied?.note)}
              value={draft.buyThresholds[idx] ?? ""}
              placeholder={
                item.buy_threshold !== undefined && item.buy_threshold !== null
                  ? String(item.buy_threshold)
                  : "—"
              }
              onChange={(e) =>
                updateProposalDraft(pid, (cur) => ({
                  ...cur,
                  buyThresholds: { ...cur.buyThresholds, [idx]: e.target.value },
                }))
              }
              className="w-24 px-1 py-0.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] text-[var(--text-primary)] tabular-nums outline-none focus:border-[var(--primary)] disabled:opacity-60"
            />
          </label>
          <label className="inline-flex items-center gap-1">
            <span>{t("common.ai.proposal.sellThreshold")}</span>
            <input
              type="number"
              step="any"
              disabled={Boolean(applied?.note)}
              value={draft.sellThresholds[idx] ?? ""}
              placeholder={
                item.sell_threshold !== undefined && item.sell_threshold !== null
                  ? String(item.sell_threshold)
                  : "—"
              }
              onChange={(e) =>
                updateProposalDraft(pid, (cur) => ({
                  ...cur,
                  sellThresholds: { ...cur.sellThresholds, [idx]: e.target.value },
                }))
              }
              className="w-24 px-1 py-0.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] text-[var(--text-primary)] tabular-nums outline-none focus:border-[var(--primary)] disabled:opacity-60"
            />
          </label>
        </div>
      )}
    </div>
  );
};
