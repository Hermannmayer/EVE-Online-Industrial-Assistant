/** AI 助手停靠栏的多提案卡片区：按 pid 并存展示提案卡片。 */
import React from "react";
import { ProposalCard } from "./ProposalCard";
import type { AiChatController } from "./useAiChat";
import type { AiProposal, AppliedUndoState, ProposalDraftState } from "./types";

interface ProposalPanelProps {
  proposalEntries: [string, AiProposal][];
  proposalDrafts: Record<string, ProposalDraftState>;
  appliedUndoMap: Record<string, AppliedUndoState>;
  running: boolean;
  setNav: AiChatController["setNav"];
  removeProposal: AiChatController["removeProposal"];
  updateProposalDraft: AiChatController["updateProposalDraft"];
  handleApplyProposal: AiChatController["handleApplyProposal"];
  handleUndoProposal: AiChatController["handleUndoProposal"];
  handleCopyMultibuy: AiChatController["handleCopyMultibuy"];
}

export const ProposalPanel: React.FC<ProposalPanelProps> = ({
  proposalEntries,
  proposalDrafts,
  appliedUndoMap,
  running,
  setNav,
  removeProposal,
  updateProposalDraft,
  handleApplyProposal,
  handleUndoProposal,
  handleCopyMultibuy,
}) => (
  <div className="shrink-0 mx-3 mb-2 space-y-2 max-h-[min(320px,40vh)] overflow-auto pr-0.5">
    {proposalEntries.map(([pid, proposal]) => {
      const draft = proposalDrafts[pid] || {
        checked: {},
        runOverrides: {},
        buyThresholds: {},
        sellThresholds: {},
        busy: false,
      };
      return (
        <ProposalCard
          key={pid}
          pid={pid}
          proposal={proposal}
          draft={draft}
          applied={appliedUndoMap[pid]}
          running={running}
          setNav={setNav}
          removeProposal={removeProposal}
          updateProposalDraft={updateProposalDraft}
          handleApplyProposal={handleApplyProposal}
          handleUndoProposal={handleUndoProposal}
          handleCopyMultibuy={handleCopyMultibuy}
        />
      );
    })}
  </div>
);
