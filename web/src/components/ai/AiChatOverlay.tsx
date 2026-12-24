/**
 * 全局 AI 助手右侧停靠栏：多会话标签栏、@实体上下文胶囊、SSE 真流式问答（tool_step/proposal/取消/重试）、
 * 可微调提案卡片、Token 上下文进度条与一键压缩、安全 Markdown 渲染与图片校验上传。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
import { RhineBadge, RhineButton } from "../ui/RhineControls";
import { RhineIcon } from "../ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";
import type { NavKey } from "../../theme/tokens";

export interface AiContextPill {
  id: string;
  label: string;
  type: string;
  data?: Record<string, unknown>;
}

type ShellStoreWithPills = ReturnType<typeof useShellStore.getState> & {
  aiContextPills?: AiContextPill[];
  addAiContextPill?: (pill: AiContextPill) => void;
  removeAiContextPill?: (id: string) => void;
  clearAiContextPills?: () => void;
};

interface ToolStep {
  name: string;
  status: "running" | "done" | "ok" | "error";
  summary?: string;
  duration_ms?: number;
}

interface EvidenceChip {
  label: string;
  nav: NavKey;
  tool?: string;
}

type ProposalKind =
  | "build"
  | "watchlist"
  | "purchase"
  | "plan_create_custom"
  | "plan_update"
  | "watchlist_update"
  | "trade_cart_apply"
  | "composite";

interface ProposalItem {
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

interface AiProposal {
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

interface ProposalDraftState {
  checked: Record<number, boolean>;
  runOverrides: Record<number, number>;
  buyThresholds: Record<number, string>;
  sellThresholds: Record<number, string>;
  busy: boolean;
}

interface AppliedUndoState {
  undoToken?: string;
  targetNav?: string;
  note?: string;
}

interface ChatMsg {
  role: "user" | "assistant" | "system";
  content: string;
  reasoning?: string;
  meta?: string;
  failed?: boolean;
  image?: string | null;
  toolSteps?: ToolStep[];
  evidence?: EvidenceChip[];
}

interface SessionSummary {
  id: string;
  title: string;
  count: number;
  updated_at?: string;
  active?: boolean;
}

interface UsageResp {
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

const MAX_IMAGE_BYTES = 10 * 1024 * 1024;

const QUICK_PROMPTS_BY_PAGE: Record<string, string[]> = {
  storage: ["当前机库总价值多少？", "哪些物料值得保留或出售？", "当前库存能造什么？"],
  industry: ["检查所有计划的开工就绪状态", "汇总当前计划的待采购清单", "当前机库能造什么？"],
  watchlist: [
    "现在哪条热门船产业链毛利剪刀差在扩大？",
    "当前脑浆利差和主流 LP 汇率怎么样？",
    "我待开工产线里哪些原料近期涨太猛？",
  ],
  trade: [
    "现在哪条热门船产业链毛利剪刀差在扩大？",
    "当前脑浆利差和主流 LP 汇率怎么样？",
    "检查 PLEX 跨区套利价差",
  ],
  contract: ["查看吉他近期公开交换合同", "检查快递合同有没有高收益路线", "对比当前挂单与市场行情"],
  query: ["分析当前活跃挂单状态", "当前角色产线槽位还剩多少？", "盘点当前机库资产"],
  estimate: ["给我今日工业投资机会简报", "查看近期价格异动榜", "盘点当前机库资产"],
};

const DEFAULT_QUICK_PROMPTS = ["当前机库能造什么？", "盘点当前机库资产", "检查生产计划开工状态"];

const TOOL_PAGE_MAP: Record<string, NavKey> = {
  "inventory.": "storage",
  "blueprint.": "industry",
  "bom.": "industry",
  "plan.": "industry",
  "procurement.": "industry",
  "purchase.": "industry",
  "research.": "industry",
  "refining.": "query",
  "contract.": "contract",
  "watchlist.": "watchlist",
  "orders.": "query",
  "character.": "industry",
  "market.": "watchlist",
  "trade.": "trade",
  "analytics.appraise": "storage",
  "analytics.investment": "storage",
  "analytics.startable": "industry",
  "analytics.blueprints": "industry",
};

function routeForTool(toolName: string): NavKey | null {
  const name = String(toolName || "").trim();
  if (!name) return null;
  if (TOOL_PAGE_MAP[name]) return TOOL_PAGE_MAP[name];
  for (const [prefix, page] of Object.entries(TOOL_PAGE_MAP)) {
    if (prefix.endsWith(".") && name.startsWith(prefix)) return page;
  }
  return null;
}

function normalizeNav(raw: unknown): NavKey {
  const s = String(raw || "watchlist");
  if (s === "monitor") return "watchlist";
  if (s === "market") return "trade";
  if (s === "contracts") return "contract";
  if (["query", "estimate", "trade", "industry", "watchlist", "contract", "storage"].includes(s)) {
    return s as NavKey;
  }
  return "watchlist";
}

const PROPOSAL_KIND_LABELS: Record<string, string> = {
  build: "生产排产",
  watchlist: "新增关注",
  purchase: "采购清单",
  plan_create_custom: "新建自定义计划",
  plan_update: "更新生产计划",
  watchlist_update: "更新关注阈值",
  trade_cart_apply: "应用贸易购物车",
  composite: "复合提案",
};

function proposalKindLabel(kind: string): string {
  return PROPOSAL_KIND_LABELS[kind] || "AI 提案";
}

function proposalDefaultNav(kind: string): NavKey {
  if (kind === "watchlist" || kind === "watchlist_update") return "watchlist";
  if (kind === "trade_cart_apply") return "trade";
  return "industry";
}

function getProposalPid(p: AiProposal): string {
  const raw = p.pid || p.proposal_id;
  if (raw) return String(raw);
  return `prop_${p.kind || "item"}_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
}

function isRunEditableKind(kind: string): boolean {
  return kind === "build" || kind === "plan_create_custom" || kind === "plan_update";
}

function isThresholdKind(kind: string, item?: ProposalItem): boolean {
  return (
    kind === "watchlist" ||
    kind === "watchlist_update" ||
    item?.buy_threshold !== undefined ||
    item?.sell_threshold !== undefined
  );
}

function normalizeToolSteps(raw: unknown): ToolStep[] | undefined {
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

function normalizeMsg(raw: Record<string, unknown>): ChatMsg {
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

function formatUsageText(u: UsageResp | null): string {
  if (!u) return "";
  if (u.usage_text) return u.usage_text;
  const calls = Number(u.today_calls ?? 0);
  const tokens = Number(u.today_tokens ?? (Number(u.input_tokens ?? 0) + Number(u.output_tokens ?? 0)));
  const cost = Number(u.today_cost ?? 0);
  if (!calls && !tokens && !cost) return "今日暂无用量";
  const tokStr = tokens >= 1000 ? `${(tokens / 1000).toFixed(1)}K` : String(tokens);
  return `今日 ${calls} 次 · ${tokStr} tok · ¥${cost.toFixed(3)}`;
}

function downloadTextFile(filename: string, content: string): void {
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

/** 轻量安全 Markdown 渲染（零 dangerouslySetInnerHTML，杜绝 XSS 与布局递归） */
const SafeMarkdown: React.FC<{ text: string }> = ({ text }) => {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let inCode = false;
  let codeLines: string[] = [];

  const renderInline = (line: string, keyPrefix: string) => {
    const parts = line.split(/(`[^`]+`|\*\*[^*]+\*\*|__[^_]+__)/g);
    return parts.map((part, idx) => {
      if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
        return (
          <code
            key={`${keyPrefix}-c-${idx}`}
            className="px-1 py-0.2 rounded-[2px] bg-[var(--bg-surface-light)] text-[var(--accent-cyan)] font-mono"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      if (
        ((part.startsWith("**") && part.endsWith("**")) || (part.startsWith("__") && part.endsWith("__"))) &&
        part.length >= 4
      ) {
        return (
          <strong key={`${keyPrefix}-b-${idx}`} className="font-semibold text-[var(--text-bright)]">
            {part.slice(2, -2)}
          </strong>
        );
      }
      return <React.Fragment key={`${keyPrefix}-t-${idx}`}>{part}</React.Fragment>;
    });
  };

  lines.forEach((line, i) => {
    if (line.trim().startsWith("```")) {
      if (!inCode) {
        inCode = true;
        codeLines = [];
      } else {
        inCode = false;
        blocks.push(
          <pre
            key={`code-${i}`}
            className="my-1 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] overflow-x-auto font-mono text-[var(--text-primary)] selectable"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {codeLines.join("\n")}
          </pre>
        );
      }
      return;
    }
    if (inCode) {
      codeLines.push(line);
      return;
    }
    if (/^[-*_]{3,}$/.test(line.trim())) {
      blocks.push(<hr key={`hr-${i}`} className="my-1.5 border-[var(--border)]" />);
    } else if (line.startsWith("### ")) {
      blocks.push(
        <div
          key={`h3-${i}`}
          className="font-semibold text-[var(--primary)] mt-1.5 mb-0.5"
          style={{ fontSize: "var(--fs-base)" }}
        >
          {renderInline(line.slice(4), `h3-${i}`)}
        </div>
      );
    } else if (line.startsWith("## ") || line.startsWith("# ")) {
      const content = line.startsWith("## ") ? line.slice(3) : line.slice(2);
      blocks.push(
        <div
          key={`h2-${i}`}
          className="font-semibold text-[var(--text-bright)] mt-2 mb-0.5"
          style={{ fontSize: "var(--fs-md)" }}
        >
          {renderInline(content, `h2-${i}`)}
        </div>
      );
    } else if (line.startsWith("> ")) {
      blocks.push(
        <div
          key={`bq-${i}`}
          className="pl-2 my-0.5 border-l-2 border-[var(--primary)]/60 text-[var(--text-secondary)] italic"
        >
          {renderInline(line.slice(2), `bq-${i}`)}
        </div>
      );
    } else if (/^\s*[-*+]\s+/.test(line)) {
      const indent = line.match(/^\s*/)?.[0].length ?? 0;
      const body = line.replace(/^\s*[-*+]\s+/, "");
      blocks.push(
        <div key={`li-${i}`} className="flex gap-1.5" style={{ paddingLeft: indent >= 2 ? 16 : 4 }}>
          <span className="text-[var(--primary)] shrink-0">•</span>
          <span className="break-words">{renderInline(body, `li-${i}`)}</span>
        </div>
      );
    } else if (line.trim() === "") {
      blocks.push(<div key={`sp-${i}`} className="h-1" />);
    } else {
      blocks.push(
        <div key={`p-${i}`} className="break-words leading-relaxed">
          {renderInline(line, `p-${i}`)}
        </div>
      );
    }
  });

  if (inCode && codeLines.length > 0) {
    blocks.push(
      <pre
        key="code-tail"
        className="my-1 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] overflow-x-auto font-mono text-[var(--text-primary)] selectable"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        {codeLines.join("\n")}
      </pre>
    );
  }

  return <div className="space-y-0.5 selectable">{blocks}</div>;
};

export const AiChatOverlay: React.FC = () => {
  const activeNav = useShellStore((s) => s.activeNav);
  const aiOpen = useShellStore((s) => s.aiOpen);
  const setNav = useShellStore((s) => s.setNav);
  const setAiOpen = useShellStore((s) => s.setAiOpen);
  const openDialog = useShellStore((s) => s.openDialog);
  const pushToast = useShellStore((s) => s.pushToast);
  const settingsChangedVer = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const pendingPrompt = useShellStore((s) => s.pendingAiPrompt);
  const consumePendingAiPrompt = useShellStore((s) => s.consumePendingAiPrompt);
  const contextPills = useShellStore((s) => (s as ShellStoreWithPills).aiContextPills ?? []);
  const removeContextPill = useShellStore((s) => (s as ShellStoreWithPills).removeAiContextPill);
  const clearContextPills = useShellStore((s) => (s as ShellStoreWithPills).clearAiContextPills);

  const [aiConfigured, setAiConfigured] = useState<boolean | null>(null);
  const [aiModelName, setAiModelName] = useState<string>("");
  const [supportsImage, setSupportsImage] = useState<boolean>(false);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState("");
  const [pastedImage, setPastedImage] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [statusText, setStatusText] = useState("");
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [scanTick, setScanTick] = useState(0);

  // Usage / Context window / Compact banner
  const [usage, setUsage] = useState<UsageResp | null>(null);
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [compacting, setCompacting] = useState(false);

  // Multi-proposal card state keyed by pid
  const [proposals, setProposals] = useState<Record<string, AiProposal>>({});
  const [proposalDrafts, setProposalDrafts] = useState<Record<string, ProposalDraftState>>({});
  const [appliedUndoMap, setAppliedUndoMap] = useState<Record<string, AppliedUndoState>>({});

  const scrollRef = useRef<HTMLDivElement>(null);
  const autoFollowRef = useRef(true);
  const abortRef = useRef<AbortController | null>(null);
  const activeReqIdRef = useRef<string>("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  const upsertProposal = useCallback((next: AiProposal) => {
    const pid = getProposalPid(next);
    const normalized: AiProposal = { ...next, pid, proposal_id: next.proposal_id || pid };
    const checked: Record<number, boolean> = {};
    const buyThresholds: Record<number, string> = {};
    const sellThresholds: Record<number, string> = {};
    const items = Array.isArray(normalized.items) ? normalized.items : [];
    items.forEach((it, i) => {
      checked[i] = true;
      if (it.buy_threshold !== undefined && it.buy_threshold !== null) {
        buyThresholds[i] = String(it.buy_threshold);
      }
      if (it.sell_threshold !== undefined && it.sell_threshold !== null) {
        sellThresholds[i] = String(it.sell_threshold);
      }
    });
    setProposals((prev) => ({ ...prev, [pid]: normalized }));
    setProposalDrafts((prev) => ({
      ...prev,
      [pid]: {
        checked,
        runOverrides: {},
        buyThresholds,
        sellThresholds,
        busy: false,
      },
    }));
  }, []);

  const removeProposal = useCallback((pid: string) => {
    setProposals((prev) => {
      const next = { ...prev };
      delete next[pid];
      return next;
    });
    setProposalDrafts((prev) => {
      const next = { ...prev };
      delete next[pid];
      return next;
    });
    setAppliedUndoMap((prev) => {
      const next = { ...prev };
      delete next[pid];
      return next;
    });
  }, []);

  const clearAllProposals = useCallback(() => {
    setProposals({});
    setProposalDrafts({});
    setAppliedUndoMap({});
  }, []);

  const loadUsage = useCallback(async (sid?: string) => {
    const query = sid ? `?session_id=${encodeURIComponent(sid)}` : "";
    try {
      const res = await apiGet<UsageResp>(`/api/ai/usage${query}`);
      setUsage(res);
    } catch {
      // ignore if endpoint not ready
    }
  }, []);

  const loadSessions = useCallback(
    async (syncMessages = false) => {
      try {
        const res = await apiGet<{ items: SessionSummary[]; active_session_id?: string }>("/api/ai/sessions");
        const items = res.items || [];
        setSessions(items);
        const aid = res.active_session_id || items.find((s) => s.active)?.id || items[0]?.id || "";
        setActiveSessionId(aid);
        if (syncMessages && aid) {
          const mres = await apiGet<{ messages: Record<string, unknown>[] }>(
            `/api/ai/sessions/${encodeURIComponent(aid)}/messages`
          );
          setMessages(Array.isArray(mres.messages) ? mres.messages.map(normalizeMsg) : []);
          void loadUsage(aid);
        }
      } catch {
        // ignore
      }
    },
    [loadUsage]
  );

  useEffect(() => {
    void apiGet<{ configured: boolean; model: string; supports_image?: boolean }>("/api/ai/config")
      .then((res) => {
        setAiConfigured(Boolean(res.configured));
        setAiModelName(res.model || "");
        setSupportsImage(Boolean(res.supports_image));
      })
      .catch(() => {});
    void loadSessions(true);
    void loadUsage(activeSessionId || undefined);
  }, [loadSessions, loadUsage, settingsChangedVer]);

  // 展开时触发 420ms 激光扫描线动画
  useEffect(() => {
    if (aiOpen) {
      setScanTick((t) => t + 1);
    }
  }, [aiOpen]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distFromBottom < 48;
    autoFollowRef.current = nearBottom;
    setShowScrollBottom(!nearBottom);
  };

  const scrollToBottom = () => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
    autoFollowRef.current = true;
    setShowScrollBottom(false);
  };

  useEffect(() => {
    if (autoFollowRef.current && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, running, proposals]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const stopStream = () => {
    const reqId = activeReqIdRef.current;
    abortRef.current?.abort();
    abortRef.current = null;
    activeReqIdRef.current = "";
    setRunning(false);
    setStatusText("已中止生成");
    if (reqId) {
      void apiSend("POST", "/api/ai/chat/cancel", { request_id: reqId }).catch(() => {});
    }
  };

  const sendPrompt = useCallback(
    async (rawText: string, imgDataUrl: string | null = null, options?: { regenerate?: boolean }) => {
      const text = rawText.trim();
      const regenerate = Boolean(options?.regenerate);
      if ((!text && !regenerate) || running) return;

      const reqId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      activeReqIdRef.current = reqId;
      if (!regenerate) {
        setInput("");
        setPastedImage(null);
      }
      setRunning(true);
      setStatusText(regenerate ? "正在重新生成…" : "正在思考与检索…");
      autoFollowRef.current = true;

      const controller = new AbortController();
      abortRef.current = controller;

      const pillsSnapshot = [...contextPills];
      if (!regenerate) {
        setMessages((prev) => [
          ...prev,
          { role: "user", content: text, image: imgDataUrl },
          { role: "assistant", content: "", toolSteps: [], evidence: [] },
        ]);
      } else {
        setMessages((prev) => {
          const next = [...prev];
          if (next.length > 0 && next[next.length - 1].role === "assistant") {
            next[next.length - 1] = { role: "assistant", content: "", toolSteps: [], evidence: [] };
          } else {
            next.push({ role: "assistant", content: "", toolSteps: [], evidence: [] });
          }
          return next;
        });
      }

      try {
        const resp = await fetch("/api/ai/chat/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
          signal: controller.signal,
          body: JSON.stringify({
            request_id: reqId,
            session_id: activeSessionId || undefined,
            message: text,
            regenerate,
            context: { page: activeNav },
            context_pills: pillsSnapshot.length > 0 ? pillsSnapshot : undefined,
            image_data_url: imgDataUrl || undefined,
          }),
        });
        if (!resp.ok || !resp.body) {
          throw new Error(`HTTP ${resp.status}`);
        }
        if (!regenerate && pillsSnapshot.length > 0) {
          clearContextPills?.();
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";
        let latestSid = activeSessionId;

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const parts = buffer.split("\n\n");
          buffer = parts.pop() || "";

          for (const block of parts) {
            const line = block.split("\n").find((l) => l.startsWith("data:"));
            if (!line) continue;
            const jsonText = line.slice(5).trim();
            if (!jsonText) continue;
            let ev: Record<string, unknown>;
            try {
              ev = JSON.parse(jsonText) as Record<string, unknown>;
            } catch {
              continue;
            }
            const evType = String(ev.type || "");
            if (evType === "session" && ev.session_id) {
              latestSid = String(ev.session_id);
              setActiveSessionId(latestSid);
            } else if (evType === "tool_step") {
              const stepName = String(ev.name || ev.tool || "");
              const rawStatus = String(ev.status || "running");
              const step: ToolStep = {
                name: stepName,
                status: rawStatus === "running" ? "running" : rawStatus === "error" ? "error" : "done",
                summary: ev.summary ? String(ev.summary) : undefined,
                duration_ms: Number(ev.duration_ms ?? 0) || 0,
              };
              setMessages((prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                const steps = [...(last.toolSteps || [])];
                const idx = steps.findIndex((s) => s.name === step.name);
                if (idx >= 0) steps[idx] = step;
                else steps.push(step);
                next[next.length - 1] = { ...last, toolSteps: steps };
                return next;
              });
            } else if (evType === "proposal" && ev.proposal && typeof ev.proposal === "object") {
              upsertProposal(ev.proposal as AiProposal);
            } else if (
              evType === "proposal" &&
              (Array.isArray(ev.items) || Array.isArray(ev.sub_proposals) || Array.isArray(ev.steps))
            ) {
              upsertProposal(ev as unknown as AiProposal);
            } else if (evType === "evidence" && Array.isArray(ev.items)) {
              const chips: EvidenceChip[] = (ev.items as unknown[])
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
                .filter((x) => x.label);
              setMessages((prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                next[next.length - 1] = { ...last, evidence: chips };
                return next;
              });
            } else if (evType === "delta") {
              const chunk = String(ev.content || "");
              const reasonChunk = String(ev.reasoning || "");
              setMessages((prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                next[next.length - 1] = {
                  ...last,
                  content: last.content + chunk,
                  reasoning: reasonChunk ? `${last.reasoning || ""}${reasonChunk}` : last.reasoning,
                };
                return next;
              });
            } else if (evType === "usage") {
              setUsage((prev) => ({ ...(prev || {}), ...(ev as UsageResp) }));
            } else if (evType === "error") {
              const errMsg = String(ev.message || ev.error || "请求异常");
              setMessages((prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                next[next.length - 1] = {
                  ...last,
                  failed: true,
                  content: last.content || `调用失败：${errMsg}`,
                };
                return next;
              });
            } else if (evType === "done") {
              if (ev.meta) {
                setMessages((prev) => {
                  const next = [...prev];
                  const last = next[next.length - 1];
                  if (!last || last.role !== "assistant") return prev;
                  next[next.length - 1] = { ...last, meta: String(ev.meta) };
                  return next;
                });
              }
            }
          }
        }
        setStatusText("");
        void loadSessions(false);
        void loadUsage(latestSid || undefined);
      } catch (err) {
        if ((err as Error)?.name === "AbortError") {
          setMessages((prev) => {
            const next = [...prev];
            const last = next[next.length - 1];
            if (last && last.role === "assistant") {
              next[next.length - 1] = { ...last, content: (last.content || "") + "\n\n*[已中止生成]*" };
            }
            return next;
          });
        } else {
          setStatusText("请求失败");
          setMessages((prev) => {
            const next = [...prev];
            const last = next[next.length - 1];
            if (last && last.role === "assistant") {
              next[next.length - 1] = {
                ...last,
                failed: true,
                content: last.content || `流式请求失败：${String(err)}`,
              };
            }
            return next;
          });
        }
      } finally {
        abortRef.current = null;
        activeReqIdRef.current = "";
        setRunning(false);
      }
    },
    [activeNav, activeSessionId, clearContextPills, contextPills, loadSessions, loadUsage, running, upsertProposal]
  );

  useEffect(() => {
    if (!pendingPrompt) return;
    const p = consumePendingAiPrompt();
    if (p) void sendPrompt(p);
  }, [pendingPrompt, consumePendingAiPrompt, sendPrompt]);

  const handleNewSession = async () => {
    if (running) stopStream();
    try {
      const res = await apiSend<{ session: SessionSummary; items: SessionSummary[] }>("POST", "/api/ai/sessions", {
        title: "新对话",
      });
      setSessions(res.items || []);
      setActiveSessionId(res.session.id);
      setMessages([]);
      clearAllProposals();
      setBannerDismissed(false);
      setStatusText("已创建新会话");
      void loadUsage(res.session.id);
    } catch {
      // ignore
    }
  };

  const handleClearSession = async () => {
    if (running) stopStream();
    if (!activeSessionId) {
      setMessages([]);
      clearAllProposals();
      return;
    }
    try {
      await apiSend("POST", `/api/ai/sessions/${encodeURIComponent(activeSessionId)}/clear`);
      setMessages([]);
      clearAllProposals();
      setBannerDismissed(false);
      void loadSessions(false);
      void loadUsage(activeSessionId);
      pushToast("AI 助手", "已清空当前会话", "info");
    } catch {
      // ignore
    }
  };

  const handleSwitchSession = async (sid: string) => {
    if (!sid || sid === activeSessionId) return;
    if (running) stopStream();
    setActiveSessionId(sid);
    clearAllProposals();
    setBannerDismissed(false);
    try {
      const res = await apiGet<{ messages: Record<string, unknown>[] }>(
        `/api/ai/sessions/${encodeURIComponent(sid)}/messages`
      );
      setMessages(Array.isArray(res.messages) ? res.messages.map(normalizeMsg) : []);
      void loadSessions(false);
      void loadUsage(sid);
    } catch {
      // ignore
    }
  };

  const handleDeleteSessionById = async (sid: string) => {
    if (!sid) return;
    if (running && sid === activeSessionId) stopStream();
    try {
      const res = await apiSend<{
        active_session_id: string;
        items: SessionSummary[];
        messages: Record<string, unknown>[];
      }>("DELETE", `/api/ai/sessions/${encodeURIComponent(sid)}`);
      setSessions(res.items || []);
      setActiveSessionId(res.active_session_id || "");
      setMessages(Array.isArray(res.messages) ? res.messages.map(normalizeMsg) : []);
      clearAllProposals();
      void loadUsage(res.active_session_id || undefined);
    } catch {
      // ignore
    }
  };

  const handleExportMarkdown = async () => {
    let md = "";
    if (activeSessionId) {
      try {
        const resp = await fetch(`/api/ai/sessions/${encodeURIComponent(activeSessionId)}/export`);
        if (resp.ok) {
          const ct = resp.headers.get("content-type") || "";
          if (ct.includes("application/json")) {
            const j = (await resp.json()) as { markdown?: string; content?: string };
            md = j.markdown || j.content || "";
          } else {
            md = await resp.text();
          }
        }
      } catch {
        // fallback below
      }
    }
    if (!md) {
      md = messages
        .map((m) => `### ${m.role === "user" ? "用户" : "AI 助手"}\n\n${m.content}\n`)
        .join("\n");
    }
    if (!md.trim()) {
      pushToast("导出对话", "当前会话暂无内容可导出", "info");
      return;
    }
    downloadTextFile(`ai-chat-${activeSessionId || "session"}.md`, md);
    await copyToClipboard(md).catch(() => {});
    pushToast("导出对话", "已下载 Markdown 文件并复制到剪贴板", "success");
  };

  const handleCompactSession = async () => {
    if (!activeSessionId || compacting || running) return;
    setCompacting(true);
    setStatusText("正在压缩上下文…");
    try {
      const res = await apiSend<{ ok?: boolean; summary?: string; messages?: Record<string, unknown>[] }>(
        "POST",
        `/api/ai/sessions/${encodeURIComponent(activeSessionId)}/compact`
      );
      if (Array.isArray(res.messages)) {
        setMessages(res.messages.map(normalizeMsg));
      }
      setBannerDismissed(false);
      setStatusText(res.summary || "上下文已压缩");
      pushToast("上下文压缩", res.summary || "已完成会话上下文摘要压缩", "success");
      void loadUsage(activeSessionId);
    } catch (err) {
      setStatusText(`压缩失败: ${String(err)}`);
      pushToast("上下文压缩失败", String(err), "error");
    } finally {
      setCompacting(false);
    }
  };

  const validateAndReadImage = (file: File) => {
    if (!supportsImage) {
      pushToast("暂不支持图片", "当前模型未开启多模态图片输入，请在设置 → AI 中勾选或更换模型", "warning");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      pushToast("图片过大", "图片大小不能超过 10 MB", "warning");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") setPastedImage(reader.result);
    };
    reader.readAsDataURL(file);
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (const item of Array.from(items)) {
      if (item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (!file) continue;
        e.preventDefault();
        validateAndReadImage(file);
        break;
      }
    }
  };

  const handlePickImage = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) validateAndReadImage(file);
    e.target.value = "";
  };

  const updateProposalDraft = useCallback(
    (pid: string, updater: (cur: ProposalDraftState) => ProposalDraftState) => {
      setProposalDrafts((prev) => {
        const cur: ProposalDraftState = prev[pid] || {
          checked: {},
          runOverrides: {},
          buyThresholds: {},
          sellThresholds: {},
          busy: false,
        };
        return { ...prev, [pid]: updater(cur) };
      });
    },
    []
  );

  const handleApplyProposal = async (pid: string) => {
    const proposal = proposals[pid];
    const draft = proposalDrafts[pid];
    if (!proposal || draft?.busy) return;
    const items = Array.isArray(proposal.items) ? proposal.items : [];
    const indices: number[] = [];
    const overrides: Record<string, { runs?: number; buy_threshold?: number; sell_threshold?: number }> = {};

    if (items.length > 0) {
      items.forEach((_, idx) => {
        if (draft?.checked[idx] ?? true) {
          indices.push(idx);
          const ov: { runs?: number; buy_threshold?: number; sell_threshold?: number } = {};
          if (draft?.runOverrides[idx] !== undefined) {
            ov.runs = draft.runOverrides[idx];
          }
          const rawBuy = draft?.buyThresholds[idx];
          if (rawBuy !== undefined && rawBuy.trim() !== "") {
            const num = Number(rawBuy);
            if (!Number.isNaN(num)) ov.buy_threshold = num;
          }
          const rawSell = draft?.sellThresholds[idx];
          if (rawSell !== undefined && rawSell.trim() !== "") {
            const num = Number(rawSell);
            if (!Number.isNaN(num)) ov.sell_threshold = num;
          }
          if (Object.keys(ov).length > 0) {
            overrides[String(idx)] = ov;
          }
        }
      });
      if (indices.length === 0) {
        pushToast("提案应用", "请至少勾选一条项目", "warning");
        return;
      }
    } else if (proposal.kind !== "composite") {
      pushToast("提案应用", "该提案暂无可执行项目", "warning");
      return;
    }

    updateProposalDraft(pid, (cur) => ({ ...cur, busy: true }));
    try {
      const res = await apiSend<{
        ok?: boolean;
        kind?: string;
        ids?: Array<number | string>;
        pid?: string;
        note?: string;
        message?: string;
        can_undo?: boolean;
        undo_token?: string;
        target_nav?: string;
      }>("POST", "/api/ai/proposals/apply", {
        pid,
        proposal_id: proposal.proposal_id || pid,
        proposal,
        indices,
        overrides: Object.keys(overrides).length > 0 ? overrides : undefined,
      });
      if (res.ok === false) {
        pushToast("应用提案失败", res.note || res.message || "后端拒绝执行", "error");
        return;
      }
      const note = res.note || res.message || (items.length > 0 ? `已应用 ${indices.length} 条提案` : "已应用复合提案");
      const targetNav = res.target_nav || proposal.target_nav || proposalDefaultNav(res.kind || proposal.kind);
      const undoToken = res.undo_token || (res.can_undo ? res.pid || pid : undefined);
      setAppliedUndoMap((prev) => ({
        ...prev,
        [pid]: { undoToken, targetNav, note },
      }));
      pushToast("提案已应用", note, "success");
    } catch (err) {
      pushToast("应用提案失败", String(err), "error");
    } finally {
      updateProposalDraft(pid, (cur) => ({ ...cur, busy: false }));
    }
  };

  const handleUndoProposal = async (pid: string) => {
    const draft = proposalDrafts[pid];
    const undoState = appliedUndoMap[pid];
    if (draft?.busy) return;
    updateProposalDraft(pid, (cur) => ({ ...cur, busy: true }));
    try {
      const res = await apiSend<{ ok?: boolean; note?: string; message?: string }>("POST", "/api/ai/proposals/undo", {
        undo_token: undoState?.undoToken || undefined,
      });
      const msg = res.message || res.note || (res.ok === false ? "撤销失败" : "已撤销");
      if (res.ok === false) {
        pushToast("撤销失败", msg, "error");
        return;
      }
      setAppliedUndoMap((prev) => ({
        ...prev,
        [pid]: { ...prev[pid], undoToken: undefined, note: msg },
      }));
      pushToast("已撤销", msg, "info");
    } catch (err) {
      pushToast("撤销失败", String(err), "error");
    } finally {
      updateProposalDraft(pid, (cur) => ({ ...cur, busy: false }));
    }
  };

  const handleCopyMultibuy = async (pid: string) => {
    const proposal = proposals[pid];
    const draft = proposalDrafts[pid];
    if (!proposal) return;
    const items = Array.isArray(proposal.items) ? proposal.items : [];
    const indices = items.map((_, i) => i).filter((i) => draft?.checked[i] ?? true);
    let text = "";
    try {
      const res = await apiSend<{ text?: string; multibuy?: string }>("POST", "/api/ai/proposals/multibuy", {
        pid,
        proposal_id: proposal.proposal_id || pid,
        proposal,
        indices,
      });
      text = res.text || res.multibuy || "";
    } catch {
      text = indices
        .map((i) => items[i])
        .filter(Boolean)
        .map((it) => `${it.name} ${it.runs || it.quantity || 1}`)
        .join("\n");
    }
    if (!text) return;
    await copyToClipboard(text);
    pushToast("复制 Multibuy", `已复制 ${indices.length} 条采购清单`, "success");
  };

  const quickPrompts = useMemo(
    () => QUICK_PROMPTS_BY_PAGE[activeNav] || DEFAULT_QUICK_PROMPTS,
    [activeNav]
  );

  const contextRatio = Math.min(1, Math.max(0, Number(usage?.context_usage_ratio ?? usage?.usage_ratio ?? 0)));
  const contextTokensText = usage?.context_tokens_text || (
    usage?.context_tokens && usage?.context_window
      ? `${Math.round(usage.context_tokens / 1000)}K / ${Math.round(usage.context_window / 1000)}K (${Math.round(contextRatio * 100)}%)`
      : ""
  );
  const contextCompacted = Boolean(usage?.context_compacted);
  const showContextBanner =
    !bannerDismissed &&
    (Boolean(usage?.suggest_new_session && usage?.context_banner_text) || contextRatio >= 0.75 || contextCompacted);
  const contextBannerText =
    usage?.context_banner_text ||
    (contextCompacted
      ? "上下文已压缩，如需更清晰推理建议新开会话。"
      : `当前上下文占用已达 ${Math.round(contextRatio * 100)}%，建议压缩或新开会话。`);
  const usageText = formatUsageText(usage);
  const proposalEntries = Object.entries(proposals).filter(
    ([, p]) =>
      Boolean(p) &&
      ((Array.isArray(p.items) && p.items.length > 0) ||
        (Array.isArray(p.sub_proposals) && p.sub_proposals.length > 0) ||
        (Array.isArray(p.steps) && p.steps.length > 0))
  );
  const hasProposals = proposalEntries.length > 0;
  const isEmptySession = messages.length === 0;

  return (
    <div
      className="flex flex-col h-full min-h-0 relative overflow-hidden"
      style={{ fontSize: "var(--fs-base)" }}
    >
      {/* 展开时 420ms 顶部主色激光扫描线 */}
      {scanTick > 0 && (
        <div
          key={scanTick}
          aria-hidden="true"
          className="pointer-events-none absolute left-0 right-0 z-50 h-6"
          style={{
            top: "-24px",
            background:
              "linear-gradient(180deg, transparent 0%, color-mix(in srgb, var(--primary) 24%, transparent) 78%, var(--primary) 100%)",
            animation: "rhine-ai-scan 420ms cubic-bezier(0.22, 1, 0.36, 1) forwards",
          }}
        />
      )}
      <style>{`
        @keyframes rhine-ai-scan {
          0% { transform: translateY(0); opacity: 0; }
          19% { opacity: 0.85; }
          100% { transform: translateY(calc(100vh + 24px)); opacity: 0; }
        }
      `}</style>

      {/* 顶栏 */}
      <div className="h-10 shrink-0 px-2.5 flex items-center justify-between border-b border-[var(--border)] bg-[var(--bg-surface)]">
        <div className="flex items-center gap-1.5 font-semibold text-[var(--text-bright)] min-w-0" style={{ fontSize: "var(--fs-base)" }}>
          <span className="inline-flex items-center justify-center w-[22px] h-[22px] rounded-[2px] bg-[var(--bg-surface-light)] shrink-0">
            <RhineIcon name="spiral" size={14} className="text-[var(--accent-cyan)]" />
          </span>
          <span className="truncate">AI 助手</span>
          <RhineBadge tone="neutral" className="hidden sm:inline-flex">
            <span style={{ fontSize: "var(--fs-xs)" }}>本地只读 · 写入需确认</span>
          </RhineBadge>
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            title="新建会话"
            onClick={() => void handleNewSession()}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          >
            <RhineIcon name="plus" size={13} />
          </button>
          <button
            type="button"
            title="导出 Markdown"
            onClick={() => void handleExportMarkdown()}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          >
            <RhineIcon name="clipboard-text" size={13} />
          </button>
          <button
            type="button"
            title="清空当前会话"
            onClick={() => void handleClearSession()}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          >
            <RhineIcon name="trash" size={13} />
          </button>
          <button
            type="button"
            title="AI 设置"
            onClick={() => openDialog("settings", 2)}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer"
          >
            <RhineIcon name="gear-six" size={13} />
          </button>
          <button
            type="button"
            title="关闭（Esc）"
            onClick={() => setAiOpen(false)}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
          >
            <RhineIcon name="x" size={14} />
          </button>
        </div>
      </div>

      {/* 未配置提示条 */}
      {aiConfigured === false && (
        <div
          className="shrink-0 px-2.5 py-1.5 bg-[var(--accent-yellow)]/10 border-b border-[var(--accent-yellow)]/30 flex items-center justify-between gap-2"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          <span className="text-[var(--accent-yellow)] truncate">未配置在线模型（当前仅本地只读工具模式）</span>
          <button
            type="button"
            onClick={() => openDialog("settings", 2)}
            className="shrink-0 px-2 py-0.5 bg-[var(--primary)] text-[var(--text-on-primary)] rounded-[2px] cursor-pointer"
            style={{ fontSize: "var(--fs-xs)" }}
          >
            去配置
          </button>
        </div>
      )}

      {/* 多会话横向可关闭标签栏（≥2 个会话显示） */}
      {sessions.length >= 2 && (
        <div className="shrink-0 h-[30px] px-2 flex items-center gap-1 border-b border-[var(--border)] bg-[var(--bg-surface)] overflow-x-auto">
          {sessions.map((s) => {
            const isActive = s.id === activeSessionId;
            return (
              <div
                key={s.id}
                onClick={() => void handleSwitchSession(s.id)}
                className={`inline-flex items-center gap-1 max-w-[148px] h-[22px] pl-2 pr-1 rounded-[2px] border shrink-0 cursor-pointer transition-colors ${
                  isActive
                    ? "bg-[var(--bg-surface-light)] border-[var(--accent-cyan)] text-[var(--text-bright)]"
                    : "bg-transparent border-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                }`}
                style={{ fontSize: "var(--fs-xs)" }}
              >
                <span className="truncate">{s.title || "新对话"}</span>
                <button
                  type="button"
                  title="关闭并删除此会话"
                  onClick={(e) => {
                    e.stopPropagation();
                    void handleDeleteSessionById(s.id);
                  }}
                  className="w-3.5 h-3.5 inline-flex items-center justify-center text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer shrink-0"
                >
                  ×
                </button>
              </div>
            );
          })}
          <button
            type="button"
            onClick={() => void handleNewSession()}
            className="px-1.5 h-[22px] rounded-[2px] border border-[var(--border)] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)] cursor-pointer shrink-0"
            style={{ fontSize: "var(--fs-xs)" }}
          >
            + 新建
          </button>
        </div>
      )}

      {/* 消息流 */}
      <div ref={scrollRef} onScroll={handleScroll} className="flex-1 overflow-auto p-3 space-y-2.5">
        {isEmptySession && (
          <div className="h-full flex flex-col items-center justify-center text-center px-4 text-[var(--text-secondary)] space-y-2">
            <RhineIcon name="spiral" size={26} className="text-[var(--accent-cyan)]/70" />
            <div style={{ fontSize: "var(--fs-base)" }}>
              查询库存、蓝图、排产、化矿或行情；写入操作需手动确认。
            </div>
            <div style={{ fontSize: "var(--fs-xs)" }} className="opacity-75">
              Ctrl+/ 开关 · Esc 关闭
            </div>
          </div>
        )}

        {messages.map((msg, i) => {
          const isUser = msg.role === "user";
          const isLast = i === messages.length - 1;
          const isPending = running && isLast && !isUser;
          const prevUser = !isUser && i > 0 && messages[i - 1]?.role === "user" ? messages[i - 1] : null;
          return (
            <div
              key={i}
              className={`group relative rounded-[2px] border p-2.5 space-y-1.5 ${
                isUser
                  ? "ml-8 bg-[var(--bg-surface-light)] border-[var(--border)] text-[var(--text-bright)]"
                  : `mr-3 bg-[var(--bg-surface)] ${msg.failed ? "border-[var(--accent-red)]" : "border-[var(--border)]"} text-[var(--text-primary)]`
              }`}
              style={{
                borderLeftWidth: isUser ? 1 : 3,
                borderLeftColor: isUser
                  ? "var(--border)"
                  : msg.failed
                  ? "var(--accent-red)"
                  : isPending
                  ? "var(--accent-yellow)"
                  : "var(--accent-purple)",
              }}
            >
              {/* 消息头 */}
              <div className="flex items-center justify-between gap-2" style={{ fontSize: "var(--fs-xs)" }}>
                <div className="flex items-center gap-2 min-w-0 text-[var(--text-secondary)]">
                  <span>{isUser ? "你" : "AI"}</span>
                  {msg.meta && <span className="truncate opacity-80">{msg.meta}</span>}
                </div>
                {!isUser && !isPending && (
                  <div className="flex items-center gap-1.5 shrink-0">
                    {isLast && !running && prevUser && (
                      <RhineButton
                        size="compact"
                        onClick={() => void sendPrompt(prevUser.content, prevUser.image || null, { regenerate: true })}
                      >
                        重试
                      </RhineButton>
                    )}
                    {msg.content && (
                      <RhineButton
                        size="compact"
                        onClick={async () => {
                          await copyToClipboard(msg.content);
                          pushToast("已复制", "消息内容已复制到剪贴板", "info");
                        }}
                      >
                        复制
                      </RhineButton>
                    )}
                  </div>
                )}
              </div>

              {msg.image && (
                <img
                  src={msg.image}
                  alt="附件预览"
                  className="max-h-36 rounded-[2px] border border-[var(--border)] object-contain"
                />
              )}

              {/* 工具步骤卡片（含 duration_ms、运行脉冲与扫描条、点击跳转对应证据页） */}
              {msg.toolSteps && msg.toolSteps.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {msg.toolSteps.map((step, stepIdx) => {
                    const targetNav = routeForTool(step.name);
                    const clickable = step.status !== "running" && Boolean(targetNav);
                    return (
                      <button
                        key={`${step.name}-${stepIdx}`}
                        type="button"
                        disabled={!clickable}
                        title={step.summary || (clickable ? `点击前往 ${targetNav}` : step.name)}
                        onClick={() => clickable && targetNav && setNav(targetNav)}
                        className={`relative overflow-hidden inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[2px] border text-left transition-colors ${
                          step.status === "error"
                            ? "border-[var(--accent-red)] text-[var(--accent-red)] bg-[var(--bg-surface)]"
                            : step.status === "running"
                            ? "border-[var(--accent-yellow)] text-[var(--text-secondary)] bg-[var(--bg-surface)] animate-pulse"
                            : clickable
                            ? "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface)] hover:border-[var(--accent-cyan)] hover:text-[var(--accent-cyan)] cursor-pointer"
                            : "border-[var(--border)] text-[var(--text-secondary)] bg-[var(--bg-surface)]"
                        }`}
                        style={{ fontSize: "var(--fs-xs)" }}
                      >
                        <span className={step.status === "running" ? "animate-pulse" : undefined}>
                          {step.status === "running" ? "◌" : step.status === "error" ? "✕" : "✓"}
                        </span>
                        <span className="font-mono">{step.name}</span>
                        {step.duration_ms && step.duration_ms > 0 ? (
                          <span className="opacity-75 tabular-nums">· {step.duration_ms}ms</span>
                        ) : null}
                        {step.status === "running" && (
                          <span
                            aria-hidden="true"
                            className="absolute bottom-0 left-0 h-[2px] w-1/2 bg-[var(--primary)] rhine-indeterminate"
                          />
                        )}
                      </button>
                    );
                  })}
                </div>
              )}

              {/* 思考过程 */}
              {msg.reasoning && (
                <details
                  className="text-[var(--text-secondary)] border border-[var(--border)]/60 rounded-[2px] px-2 py-1"
                  style={{ fontSize: "var(--fs-sm)" }}
                >
                  <summary className="cursor-pointer select-none">思考过程（{msg.reasoning.length} 字）</summary>
                  <div className="mt-1 whitespace-pre-wrap break-words selectable leading-relaxed">
                    {msg.reasoning}
                  </div>
                </details>
              )}

              {/* 正文 */}
              {msg.content ? (
                <SafeMarkdown text={msg.content} />
              ) : (
                <div className="text-[var(--text-secondary)]">{isPending ? "思考与检索中…" : ""}</div>
              )}

              {/* 证据芯片（无 toolSteps 时展示） */}
              {(!msg.toolSteps || msg.toolSteps.length === 0) && msg.evidence && msg.evidence.length > 0 && (
                <div className="flex flex-wrap gap-1 pt-1 border-t border-[var(--border)]/50">
                  {msg.evidence.map((chip, idx) => (
                    <button
                      key={`${chip.label}-${idx}`}
                      type="button"
                      onClick={() => setNav(chip.nav)}
                      className="px-1.5 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] text-[var(--accent-cyan)] border border-[var(--accent-cyan)] hover:bg-[var(--bg-surface)] cursor-pointer"
                      style={{ fontSize: "var(--fs-xs)" }}
                    >
                      {chip.label} ↗
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* 回到底部悬浮钮 */}
      {showScrollBottom && (
        <button
          type="button"
          onClick={scrollToBottom}
          className="absolute right-4 bottom-36 z-20 px-2.5 py-1 rounded-full bg-[var(--bg-surface-light)] border border-[var(--accent-cyan)] text-[var(--accent-cyan)] shadow-lg cursor-pointer hover:brightness-110"
          style={{ fontSize: "var(--fs-xs)" }}
        >
          ↓ 回到底部
        </button>
      )}

      {/* 多提案卡片区域（按 pid 并存，不互相覆盖） */}
      {hasProposals && (
        <div className="shrink-0 mx-3 mb-2 space-y-2 max-h-[320px] overflow-auto pr-0.5">
          {proposalEntries.map(([pid, proposal]) => {
            const draft = proposalDrafts[pid] || {
              checked: {},
              runOverrides: {},
              buyThresholds: {},
              sellThresholds: {},
              busy: false,
            };
            const applied = appliedUndoMap[pid];
            const items = Array.isArray(proposal.items) ? proposal.items : [];
            const subProposals = proposal.sub_proposals || proposal.steps || [];
            const isComposite = proposal.kind === "composite";
            const impactText = proposal.impact_summary || proposal.summary;
            const kindLabel = proposalKindLabel(proposal.kind);
            const targetNav = normalizeNav(applied?.targetNav || proposal.target_nav || proposalDefaultNav(proposal.kind));

            return (
              <div
                key={pid}
                className="p-2 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] space-y-1.5 flex flex-col"
              >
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
                    关闭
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
                            <span>{proposalKindLabel(sub.kind)}</span>
                          </RhineBadge>
                          <span className="font-semibold text-[var(--text-primary)] truncate">
                            {sub.title || proposalKindLabel(sub.kind)}
                          </span>
                          <span className="ml-auto text-[var(--text-secondary)] tabular-nums shrink-0">
                            {Array.isArray(sub.items) ? `${sub.items.length} 项` : ""}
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
                    {items.map((item, idx) => {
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
                          key={`${item.name}-${idx}`}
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
                                <span style={{ fontSize: "var(--fs-xs)" }}>{proposalKindLabel(subKind)}</span>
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
                                并发 ×{item.parallels}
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
                                ? `缺 ${item.missing_count}`
                                : showThresholds
                                ? ""
                                : "齐"}
                            </span>
                          </div>

                          {showThresholds && (
                            <div
                              className="flex items-center gap-2 pl-5 text-[var(--text-secondary)]"
                              style={{ fontSize: "var(--fs-xs)" }}
                            >
                              <label className="inline-flex items-center gap-1">
                                <span>买阈</span>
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
                                <span>卖阈</span>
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
                    })}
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
                      一键撤销
                    </RhineButton>
                  )}
                  {applied?.note && (
                    <RhineButton size="compact" onClick={() => setNav(targetNav)}>
                      前往查看
                    </RhineButton>
                  )}
                  {proposal.kind === "purchase" ? (
                    <RhineButton size="compact" variant="primary" onClick={() => void handleCopyMultibuy(pid)}>
                      复制 Multibuy
                    </RhineButton>
                  ) : (
                    <RhineButton
                      size="compact"
                      variant="primary"
                      disabled={running || draft.busy || Boolean(applied?.note)}
                      onClick={() => void handleApplyProposal(pid)}
                    >
                      应用
                    </RhineButton>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* @ 实体上下文胶囊栏 */}
      {contextPills.length > 0 && (
        <div className="shrink-0 px-3 pb-1.5 flex flex-wrap gap-1">
          {contextPills.map((pill) => (
            <button
              key={pill.id}
              type="button"
              onClick={() => removeContextPill?.(pill.id)}
              title="点击移除上下文"
              className="px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--accent-purple)] text-[var(--text-primary)] hover:border-[var(--accent-red)] cursor-pointer"
              style={{ fontSize: "var(--fs-xs)" }}
            >
              @{pill.label} ✕
            </button>
          ))}
        </div>
      )}

      {/* 上下文过长 / 已压缩横幅 */}
      {showContextBanner && (
        <div
          className={`shrink-0 mx-3 mb-1.5 px-2 py-1.5 rounded-[2px] bg-[var(--bg-surface-light)] border flex items-center gap-1.5 ${
            contextCompacted ? "border-[var(--accent-cyan)]" : "border-[var(--accent-orange)]"
          }`}
          style={{ fontSize: "var(--fs-xs)" }}
        >
          <span className="flex-1 text-[var(--text-primary)] leading-snug">{contextBannerText}</span>
          {!contextCompacted && !running && messages.length > 6 && (
            <RhineButton size="compact" disabled={compacting} onClick={() => void handleCompactSession()}>
              {compacting ? "压缩中…" : "压缩"}
            </RhineButton>
          )}
          <RhineButton size="compact" variant="primary" onClick={() => void handleNewSession()}>
            新开会话
          </RhineButton>
          <button
            type="button"
            onClick={() => setBannerDismissed(true)}
            className="px-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
            aria-label="关闭提示"
          >
            ✕
          </button>
        </div>
      )}

      {/* 仅空会话展示快捷提问栏 */}
      {isEmptySession && !running && quickPrompts.length > 0 && (
        <div className="shrink-0 px-3 pb-1.5 flex flex-wrap gap-1">
          {quickPrompts.map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => void sendPrompt(p)}
              className="px-2 py-0.5 rounded-[2px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[var(--text-primary)] hover:border-[var(--primary)]/60 cursor-pointer"
              style={{ fontSize: "var(--fs-xs)" }}
            >
              {p}
            </button>
          ))}
        </div>
      )}

      {/* 底部输入区 */}
      <div className="shrink-0 px-3 py-2 border-t border-[var(--border)] bg-[var(--bg-surface)] space-y-1.5">
        {pastedImage && (
          <div className="relative inline-block border border-[var(--border)] rounded-[2px] p-1 bg-[var(--bg-dark)]">
            <img src={pastedImage} alt="待发送图片" className="max-h-20 rounded-[2px]" />
            <button
              type="button"
              onClick={() => setPastedImage(null)}
              className="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-[var(--accent-red)] text-white flex items-center justify-center cursor-pointer"
              style={{ fontSize: "var(--fs-xs)" }}
              aria-label="移除图片"
            >
              ×
            </button>
          </div>
        )}

        <div className="flex gap-1.5 items-end">
          <input ref={fileInputRef} type="file" accept="image/*" onChange={handlePickImage} className="hidden" />
          <RhineButton
            size="compact"
            title={
              supportsImage
                ? "附带截图或图片（≤10 MB）"
                : "当前模型未开启图片输入：请在系统设置 → AI 中勾选「支持图片输入」"
            }
            onClick={() => fileInputRef.current?.click()}
            disabled={running || !supportsImage}
          >
            {pastedImage ? "换图" : "附图"}
          </RhineButton>
          <textarea
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onPaste={handlePaste}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void sendPrompt(input, pastedImage);
              }
            }}
            placeholder={running ? "正在查询…" : "问点什么…（Enter 发送，Ctrl+V 贴图）"}
            style={{ fontSize: "var(--fs-base)" }}
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 outline-none focus:border-[var(--primary)] resize-none selectable"
          />
          {running ? (
            <RhineButton variant="danger" size="compact" onClick={stopStream}>
              停止
            </RhineButton>
          ) : (
            <RhineButton
              variant="primary"
              size="compact"
              disabled={!input.trim() && !pastedImage}
              onClick={() => void sendPrompt(input, pastedImage)}
            >
              发送
            </RhineButton>
          )}
        </div>

        {/* Token 上下文进度条 */}
        {contextRatio > 0 && (
          <div className="h-[3px] w-full rounded-[1px] bg-[var(--bg-surface-light)] overflow-hidden">
            <div
              className="h-full transition-all duration-200"
              style={{
                width: `${Math.round(contextRatio * 100)}%`,
                backgroundColor:
                  contextRatio >= 0.75
                    ? "var(--accent-orange)"
                    : contextCompacted
                    ? "var(--accent-cyan)"
                    : "var(--primary)",
              }}
            />
          </div>
        )}
      </div>

      {/* 底栏：状态 · 上下文 Tokens · 今日真实用量 */}
      <div
        className="shrink-0 h-[24px] px-3 border-t border-[var(--border)] bg-[var(--bg-surface)] flex items-center justify-between gap-2 text-[var(--text-secondary)]"
        style={{ fontSize: "var(--fs-xs)" }}
      >
        <span className="truncate flex-1">
          {statusText || `模型：${aiConfigured ? aiModelName || "已配置" : "本地只读工具模式"}`}
        </span>
        {contextTokensText && (
          <span
            className={`shrink-0 tabular-nums ${
              contextRatio >= 0.75
                ? "text-[var(--accent-orange)]"
                : contextCompacted
                ? "text-[var(--accent-cyan)]"
                : "text-[var(--text-secondary)]"
            }`}
          >
            {contextTokensText}
          </span>
        )}
        <span className="shrink-0 tabular-nums">{usageText || `${messages.length} 条`}</span>
      </div>
    </div>
  );
};
