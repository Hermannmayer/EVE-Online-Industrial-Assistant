/**
 * AI 助手停靠栏的纯函数：工具路由、消息归一化、用量文案与文本下载。
 */
import type { TFunction } from "i18next";
import type { NavKey } from "../../../theme/tokens";
import { PROPOSAL_KIND_KEYS, TOOL_PAGE_MAP } from "./constants";
import type { AiProposal, ChatMsg, ProposalItem, ToolStep, UsageResp } from "./types";

export function routeForTool(toolName: string): NavKey | null {
  const name = String(toolName || "").trim();
  if (!name) return null;
  if (TOOL_PAGE_MAP[name]) return TOOL_PAGE_MAP[name];
  for (const [prefix, page] of Object.entries(TOOL_PAGE_MAP)) {
    if (prefix.endsWith(".") && name.startsWith(prefix)) return page;
  }
  return null;
}

export function normalizeNav(raw: unknown): NavKey {
  const s = String(raw || "watchlist");
  if (s === "monitor") return "watchlist";
  if (s === "market") return "trade";
  if (s === "contracts") return "contract";
  if (["query", "estimate", "trade", "industry", "watchlist", "contract", "storage"].includes(s)) {
    return s as NavKey;
  }
  return "watchlist";
}

export function proposalKindLabel(kind: string, t: TFunction): string {
  return t(PROPOSAL_KIND_KEYS[kind] || "common.ai.proposalKind.fallback");
}

export function proposalDefaultNav(kind: string): NavKey {
  if (kind === "watchlist" || kind === "watchlist_update") return "watchlist";
  if (kind === "trade_cart_apply") return "trade";
  return "industry";
}

export function getProposalPid(p: AiProposal): string {
  const raw = p.pid || p.proposal_id;
  if (raw) return String(raw);
  return `prop_${p.kind || "item"}_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
}

export function isRunEditableKind(kind: string): boolean {
  return kind === "build" || kind === "plan_create_custom" || kind === "plan_update";
}

export function isThresholdKind(kind: string, item?: ProposalItem): boolean {
  return (
    kind === "watchlist" ||
    kind === "watchlist_update" ||
    item?.buy_threshold !== undefined ||
    item?.sell_threshold !== undefined
  );
}

export function normalizeToolSteps(raw: unknown): ToolStep[] | undefined {
  let list: unknown = raw;
  if (typeof raw === "string") {
    try {
      list = JSON.parse(raw);
    } catch {
      return undefined;
    }
  }
  if (!Array.isArray(list) || list.length === 0) return undefined;
  return list.map((item) => {
    const r = item as Record<string, unknown>;
    const rawStatus = String(r.status || "done");
    const status: ToolStep["status"] =
      rawStatus === "running" ? "running" : rawStatus === "error" ? "error" : "done";
    return {
      name: String(r.name || r.tool || ""),
      status,
      summary: r.summary ? String(r.summary) : undefined,
      duration_ms: Number(r.duration_ms ?? 0) || 0,
    };
  });
}

export function normalizeMsg(raw: Record<string, unknown>): ChatMsg {
  const role = raw.role === "user" || raw.role === "system" ? raw.role : "assistant";
  const evidenceRaw = Array.isArray(raw.evidence)
    ? (raw.evidence as unknown[])
        .map((c) => {
          if (typeof c === "string") {
            return { label: c, nav: routeForTool(c) || "watchlist", tool: c };
          }
          const obj = c as Record<string, unknown>;
          const tool = obj.tool ? String(obj.tool) : undefined;
          return {
            label: String(obj.label || tool || ""),
            nav: obj.nav ? normalizeNav(obj.nav) : routeForTool(tool || "") || "watchlist",
            tool,
          };
        })
        .filter((x) => x.label)
    : undefined;
  return {
    role,
    content: String(raw.content ?? raw.text ?? ""),
    reasoning: raw.reasoning ? String(raw.reasoning) : undefined,
    meta: raw.meta ? String(raw.meta) : undefined,
    failed: Boolean(raw.failed),
    image: typeof raw.image === "string" ? raw.image : null,
    toolSteps: normalizeToolSteps(raw.tool_steps ?? raw.toolSteps),
    evidence: evidenceRaw,
  };
}

export function formatUsageText(u: UsageResp | null, t: TFunction): string {
  if (!u) return "";
  const hasNumericFields =
    u.today_calls !== undefined ||
    u.today_tokens !== undefined ||
    u.today_cost !== undefined ||
    u.input_tokens !== undefined ||
    u.output_tokens !== undefined;
  if (hasNumericFields) {
    const calls = Number(u.today_calls ?? 0);
    const tokens = Number(u.today_tokens ?? (Number(u.input_tokens ?? 0) + Number(u.output_tokens ?? 0)));
    const cost = Number(u.today_cost ?? 0);
    if (!calls && !tokens && !cost) return t("common.ai.usage.empty");
    const tokStr = tokens >= 1000 ? `${(tokens / 1000).toFixed(1)}K` : String(tokens);
    return t("common.ai.usage.line", { calls, tokens: tokStr, cost: cost.toFixed(3) });
  }
  if (u.usage_text) return u.usage_text;
  return t("common.ai.usage.empty");
}

export function downloadTextFile(filename: string, content: string): void {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
