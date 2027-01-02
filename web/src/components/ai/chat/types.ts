/**
 * AI 助手停靠栏的数据契约：上下文胶囊、工具步骤、会话消息、提案、执行模式与用量类型。
 */
import type { NavKey } from "../../../theme/tokens";
import type { useShellStore } from "../../../stores/useShellStore";

export type ExecutionMode = "confirm" | "auto";

export interface AiContextPill {
  id: string;
  label: string;
  type: string;
  data?: Record<string, unknown>;
}

export type ShellStoreWithPills = ReturnType<typeof useShellStore.getState> & {
  aiContextPills?: AiContextPill[];
  addAiContextPill?: (pill: AiContextPill) => void;
  removeAiContextPill?: (id: string) => void;
  clearAiContextPills?: () => void;
};

export interface ToolStep {
  call_id?: string;
  name: string;
  status: "running" | "done" | "ok" | "error";
  summary?: string;
  duration_ms?: number;
}

export interface EvidenceChip {
  label: string;
  nav: NavKey;
  tool?: string;
}

export interface ChatErrorInfo {
  code?: string;
  message: string;
  retryable?: boolean;
  hint?: string;
}

export interface ExecutedAction {
  kind: string;
  note?: string;
  ids?: Array<number | string>;
  undo_token?: string;
  target_nav?: string;
}

export type ProposalKind =
  | "build"
  | "watchlist"
  | "purchase"
  | "plan_create_custom"
  | "plan_update"
  | "watchlist_update"
  | "trade_cart_apply"
  | "app_control"
  | "composite";

export interface ProposalItem {
  type_id?: number;
  name: string;
  blueprint_type_id?: number;
  runs?: number;
  parallels?: number;
  material_count?: number;
  missing_count?: number;
  note?: string;
  buy_threshold?: number | null;
  sell_threshold?: number | null;
  kind?: string;
  sub_kind?: string;
  summary?: string;
  quantity?: number;
  price?: number;
  plan_id?: number | string;
  watchlist_id?: number | string;
}

export interface AiProposal {
  pid?: string;
  proposal_id?: string;
  kind: ProposalKind | string;
  hangar_id?: number;
  title?: string;
  summary?: string;
  impact_summary?: string;
  target_nav?: string;
  items: ProposalItem[];
  sub_proposals?: AiProposal[];
  steps?: AiProposal[];
}

export interface ProposalDraftState {
  checked: Record<number, boolean>;
  runOverrides: Record<number, number>;
  buyThresholds: Record<number, string>;
  sellThresholds: Record<number, string>;
  busy: boolean;
}

export interface AppliedUndoState {
  undoToken?: string;
  targetNav?: string;
  note?: string;
}

export interface ChatMsg {
  role: "user" | "assistant" | "system";
  content: string;
  reasoning?: string;
  meta?: string | Record<string, unknown>;
  failed?: boolean;
  errorInfo?: ChatErrorInfo;
  executedActions?: ExecutedAction[];
  image?: string | null;
  toolSteps?: ToolStep[];
  evidence?: EvidenceChip[];
}

export interface SessionSummary {
  id: string;
  title: string;
  count: number;
  updated_at?: string;
  active?: boolean;
  pinned?: boolean;
}

export interface UsageResp {
  today_tokens?: number;
  today_cost?: number;
  today_calls?: number;
  input_tokens?: number;
  output_tokens?: number;
  usage_text?: string;
  context_tokens?: number;
  context_window?: number;
  context_usage_ratio?: number;
  usage_ratio?: number;
  context_tokens_text?: string;
  context_compacted?: boolean;
  suggest_new_session?: boolean;
  context_banner_text?: string;
}
