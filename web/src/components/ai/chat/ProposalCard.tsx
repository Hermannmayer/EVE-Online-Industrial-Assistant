/** AI 提案卡片：类型徽标、复合子提案、项目列表、应用/撤销/复制操作。 */
import React from "react";
import { useTranslation } from "react-i18next";
import { RhineBadge, RhineButton } from "../../ui/RhineControls";
import { normalizeNav, proposalDefaultNav, proposalKindLabel } from "./helpers";
import { ProposalItemRow } from "./ProposalItemRow";
import type { AiChatController } from "./useAiChat";
import type { AiProposal, AppliedUndoState, ProposalDraftState } from "./types";

interface ProposalCardProps {
  pid: string;
  proposal: AiProposal;
  draft: ProposalDraftState;
  applied?: AppliedUndoState;
  running: boolean;
  setNav: AiChatController["setNav"];
  removeProposal: AiChatController["removeProposal"];
  updateProposalDraft: AiChatController["updateProposalDraft"];
  handleApplyProposal: AiChatController["handleApplyProposal"];
  handleUndoProposal: AiChatController["handleUndoProposal"];
  handleCopyMultibuy: AiChatController["handleCopyMultibuy"];
}

export const ProposalCard: React.FC<ProposalCardProps> = ({
  pid,
  proposal,
  draft,
  applied,
  running,
  setNav,
  removeProposal,
  updateProposalDraft,
  handleApplyProposal,
  handleUndoProposal,
  handleCopyMultibuy,
}) => {
  const { t } = useTranslation();
  const items = Array.isArray(proposal.items) ? proposal.items : [];
  const subProposals = proposal.sub_proposals || proposal.steps || [];
  const isComposite = proposal.kind === "composite";
  const impactText = proposal.impact_summary || proposal.summary;
  const kindLabel = proposalKindLabel(proposal.kind, t);
  const targetNav = normalizeNav(applied?.targetNav || proposal.target_nav || proposalDefaultNav(proposal.kind));

  return (
    <div className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] space-y-1.5 flex flex-col">
      <div className="flex items-start justify-between gap-2 shrink-0">
        <div className="min-w-0 space-y-0.5">
          <div className="flex items-center gap-1.5 min-w-0">
            <RhineBadge tone={applied?.note ? "green" : isComposite ? "purple" : "cyan"}>
              <span style={{ fontSize: "var(--fs-xs)" }}>{kindLabel}</span>
            </RhineBadge>
            <span
              className="font-semibold text-[var(--text-primary)] truncate"
              style={{ fontSize: "var(--fs-base)" }}
            >
              {proposal.title || kindLabel}
            </span>
          </div>
          {impactText && (
            <div className="text-[var(--text-secondary)] leading-snug" style={{ fontSize: "var(--fs-xs)" }}>
              {impactText}
            </div>
          )}
        </div>
        <RhineButton size="compact" onClick={() => removeProposal(pid)}>
          {t("shell.close")}
        </RhineButton>
      </div>

      {/* composite 子提案列表 */}
      {isComposite && subProposals.length > 0 && (
        <div className="space-y-1 pl-2 border-l-2 border-[var(--accent-purple)]/60">
          {subProposals.map((sub, sIdx) => (
            <div
              key={`${sub.pid || sub.proposal_id || sub.kind}-${sIdx}`}
              className="p-1.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]/70 space-y-0.5"
              style={{ fontSize: "var(--fs-xs)" }}
            >
              <div className="flex items-center gap-1.5">
                <RhineBadge tone="neutral">
                  <span>{proposalKindLabel(sub.kind, t)}</span>
                </RhineBadge>
                <span className="font-semibold text-[var(--text-primary)] truncate">
                  {sub.title || proposalKindLabel(sub.kind, t)}
                </span>
                <span className="ml-auto text-[var(--text-secondary)] tabular-nums shrink-0">
                  {Array.isArray(sub.items)
                    ? t("common.ai.proposal.itemsCount", { count: sub.items.length })
                    : ""}
                </span>
              </div>
              {(sub.impact_summary || sub.summary) && (
                <div className="text-[var(--text-secondary)] truncate">
                  {sub.impact_summary || sub.summary}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* 提案项列表 */}
      {items.length > 0 && (
        <div className="space-y-1 pr-0.5">
          {items.map((item, idx) => (
            <ProposalItemRow
              key={`${item.name}-${idx}`}
              pid={pid}
              proposal={proposal}
              item={item}
              idx={idx}
              draft={draft}
              applied={applied}
              isComposite={isComposite}
              updateProposalDraft={updateProposalDraft}
            />
          ))}
        </div>
      )}

      <div className="flex items-center justify-between gap-1.5 shrink-0 pt-1 border-t border-[var(--border)]/60">
        <span className="flex-1 truncate text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
          {applied?.note || ""}
        </span>
        {applied?.undoToken && (
          <RhineButton
            size="compact"
            disabled={draft.busy}
            onClick={() => void handleUndoProposal(pid)}
          >
            {t("common.ai.proposal.undo")}
          </RhineButton>
        )}
        {applied?.note && (
          <RhineButton size="compact" onClick={() => setNav(targetNav)}>
            {t("common.ai.proposal.view")}
          </RhineButton>
        )}
        {proposal.kind === "purchase" ? (
          <RhineButton size="compact" variant="primary" onClick={() => void handleCopyMultibuy(pid)}>
            {t("common.ai.multibuy.copyTitle")}
          </RhineButton>
        ) : (
          <RhineButton
            size="compact"
            variant="primary"
            disabled={running || draft.busy || Boolean(applied?.note)}
            onClick={() => void handleApplyProposal(pid)}
          >
            {t("common.actions.apply")}
          </RhineButton>
        )}
      </div>
    </div>
  );
};
