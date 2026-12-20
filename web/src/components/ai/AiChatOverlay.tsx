/**
 * 全局 AI 助手右侧停靠栏：多会话新建/切换/删除、SSE 真流式问答、工具进度卡片、证据芯片跨页跳转、Ctrl+V 图片粘贴预览与按页快捷提问。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend } from "../../lib/api";
import { RhineBadge, RhineButton } from "../ui/RhineControls";
import { RhineIcon } from "../ui/RhineIcon";
import { useShellStore } from "../../stores/useShellStore";
import type { NavKey } from "../../theme/tokens";

interface ToolStep {
  tool: string;
  status: "running" | "done" | "error";
  summary: string;
}

interface EvidenceChip {
  label: string;
  nav: NavKey;
  tool?: string;
}

interface ChatMsg {
  role: "user" | "assistant" | "system";
  content: string;
  reasoning?: string;
  image?: string | null;
  toolSteps?: ToolStep[];
  evidence?: EvidenceChip[];
}

interface SessionSummary {
  id: string;
  title: string;
  count: number;
  updated_at: string;
  active: boolean;
}

interface ToolMeta {
  name: string;
  description: string;
}

const QUICK_PROMPTS_BY_NAV: Record<string, string[]> = {
  monitor: ["总结今日市场大盘走势", "检查我的关注物品预警", "查看 LP 商店高汇率排行"],
  industry: ["列出我的生产计划进度", "汇总当前采购缺料", "查看我拥有的蓝图"],
  storage: ["盘点各机库资产库存", "哪些库存材料值得补充"],
  trade: ["检查 PLEX 跨区套利价差", "近期有哪些异动商品"],
  contract: ["查看当前合同列表", "分析高风险合同"],
  query: ["查询当前市场热点脉冲", "对比各大贸易枢纽行情"],
  estimate: ["给我今日工业投资机会简报", "查看近期价格异动榜"],
};

function normalizeMsg(raw: Record<string, unknown>): ChatMsg {
  const role = raw.role === "user" || raw.role === "system" ? raw.role : "assistant";
  const evidenceRaw = Array.isArray(raw.evidence) ? (raw.evidence as EvidenceChip[]) : undefined;
  return {
    role,
    content: String(raw.content ?? raw.text ?? ""),
    reasoning: raw.reasoning ? String(raw.reasoning) : undefined,
    image: typeof raw.image === "string" ? raw.image : null,
    evidence: evidenceRaw,
  };
}

export const AiChatOverlay: React.FC = () => {
  const activeNav = useShellStore((s) => s.activeNav);
  const setNav = useShellStore((s) => s.setNav);
  const setAiOpen = useShellStore((s) => s.setAiOpen);
  const pendingPrompt = useShellStore((s) => s.pendingAiPrompt);
  const consumePendingAiPrompt = useShellStore((s) => s.consumePendingAiPrompt);

  const [tools, setTools] = useState<ToolMeta[]>([]);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMsg[]>([
    {
      role: "assistant",
      content: "你好，我是莱茵工业终端 AI 助手。支持流式推理与本地只读数据库工具联动，点击下方快捷提问即可开始。",
    },
  ]);
  const [input, setInput] = useState("");
  const [pastedImage, setPastedImage] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  const loadSessions = useCallback(async (syncMessages = false) => {
    try {
      const res = await apiGet<{ items: SessionSummary[]; active_session_id?: string }>("/api/ai/sessions");
      const items = res.items || [];
      setSessions(items);
      const aid = res.active_session_id || items.find((s) => s.active)?.id || items[0]?.id || "";
      setActiveSessionId(aid);
      if (syncMessages && aid) {
        const mres = await apiGet<{ messages: Record<string, unknown>[] }>(`/api/ai/sessions/${encodeURIComponent(aid)}/messages`);
        if (mres.messages && mres.messages.length > 0) {
          setMessages(mres.messages.map(normalizeMsg));
        }
      }
    } catch {
      // 忽略初始化拉取失败
    }
  }, []);

  useEffect(() => {
    void apiGet<{ items: ToolMeta[] }>("/api/ai/tools")
      .then((res) => setTools(res.items || []))
      .catch(() => {});
    void loadSessions(true);
  }, [loadSessions]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, running]);

  const sendPrompt = useCallback(
    async (rawText: string, imgDataUrl: string | null = null) => {
      const text = rawText.trim();
      if (!text || running) return;
      setInput("");
      setPastedImage(null);
      setRunning(true);

      setMessages((prev) => [
        ...prev,
        { role: "user", content: text, image: imgDataUrl },
        { role: "assistant", content: "", toolSteps: [], evidence: [] },
      ]);

      try {
        const resp = await fetch("/api/ai/chat/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
          body: JSON.stringify({
            session_id: activeSessionId || undefined,
            message: text,
            context: { page: activeNav },
            image_data_url: imgDataUrl || undefined,
          }),
        });
        if (!resp.ok || !resp.body) {
          throw new Error(`HTTP ${resp.status}`);
        }

        const reader = resp.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";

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
              setActiveSessionId(String(ev.session_id));
            } else if (evType === "tool_step") {
              const step: ToolStep = {
                tool: String(ev.tool || ""),
                status: (ev.status as ToolStep["status"]) || "running",
                summary: String(ev.summary || ""),
              };
              setMessages((prev) => {
                const next = [...prev];
                const last = next[next.length - 1];
                if (!last || last.role !== "assistant") return prev;
                const steps = [...(last.toolSteps || [])];
                const idx = steps.findIndex((s) => s.tool === step.tool);
                if (idx >= 0) steps[idx] = step;
                else steps.push(step);
                next[next.length - 1] = { ...last, toolSteps: steps };
                return next;
              });
            } else if (evType === "evidence" && Array.isArray(ev.items)) {
              const chips = ev.items as EvidenceChip[];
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
            }
          }
        }
        void loadSessions(false);
      } catch (err) {
        setMessages((prev) => {
          const next = [...prev];
          const last = next[next.length - 1];
          if (last && last.role === "assistant") {
            next[next.length - 1] = { ...last, content: last.content || `流式请求失败：${String(err)}` };
          }
          return next;
        });
      } finally {
        setRunning(false);
      }
    },
    [activeNav, activeSessionId, loadSessions, running]
  );

  useEffect(() => {
    if (!pendingPrompt) return;
    const p = consumePendingAiPrompt();
    if (p) void sendPrompt(p);
  }, [pendingPrompt, consumePendingAiPrompt, sendPrompt]);

  const handleNewSession = async () => {
    try {
      const res = await apiSend<{ session: SessionSummary; items: SessionSummary[] }>("POST", "/api/ai/sessions", {
        title: "新对话",
      });
      setSessions(res.items || []);
      setActiveSessionId(res.session.id);
      setMessages([
        {
          role: "assistant",
          content: "已创建新会话。你可以继续提问或使用下方快捷指令。",
        },
      ]);
    } catch {
      // 忽略异常
    }
  };

  const handleSwitchSession = async (sid: string) => {
    if (!sid || sid === activeSessionId) return;
    setActiveSessionId(sid);
    try {
      const res = await apiGet<{ messages: Record<string, unknown>[] }>(`/api/ai/sessions/${encodeURIComponent(sid)}/messages`);
      setMessages(
        res.messages && res.messages.length > 0
          ? res.messages.map(normalizeMsg)
          : [{ role: "assistant", content: "当前会话暂无历史消息。" }]
      );
      void loadSessions(false);
    } catch {
      // 忽略异常
    }
  };

  const handleDeleteSession = async () => {
    if (!activeSessionId) return;
    try {
      const res = await apiSend<{ active_session_id: string; items: SessionSummary[]; messages: Record<string, unknown>[] }>(
        "DELETE",
        `/api/ai/sessions/${encodeURIComponent(activeSessionId)}`
      );
      setSessions(res.items || []);
      setActiveSessionId(res.active_session_id);
      setMessages(
        res.messages && res.messages.length > 0
          ? res.messages.map(normalizeMsg)
          : [{ role: "assistant", content: "会话已删除，已切换至新会话。" }]
      );
    } catch {
      // 忽略异常
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (const item of Array.from(items)) {
      if (item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (!file) continue;
        const reader = new FileReader();
        reader.onload = () => {
          if (typeof reader.result === "string") setPastedImage(reader.result);
        };
        reader.readAsDataURL(file);
        break;
      }
    }
  };

  const quickPrompts = useMemo(
    () => QUICK_PROMPTS_BY_NAV[activeNav] || ["总结今日市场大盘", "检查我的关注物品", "盘点当前资产库存"],
    [activeNav]
  );

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="h-10 shrink-0 px-3 flex items-center justify-between border-b border-[var(--border)] bg-[var(--bg-surface-light)]/50">
        <div className="flex items-center gap-2 text-[12px] font-semibold text-[var(--text-bright)]">
          <RhineIcon name="star" size={14} className="text-[var(--primary)]" />
          <span>AI 助手</span>
          <RhineBadge tone="primary">{tools.length} 工具</RhineBadge>
        </div>
        <button
          type="button"
          onClick={() => setAiOpen(false)}
          className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
        >
          <RhineIcon name="x" size={14} />
        </button>
      </div>

      {/* 会话管理条 */}
      <div className="shrink-0 px-2.5 py-1.5 flex items-center gap-1.5 border-b border-[var(--border)] bg-[var(--bg-surface)]">
        <select
          value={activeSessionId}
          onChange={(e) => void handleSwitchSession(e.target.value)}
          className="flex-1 min-w-0 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[11px] text-[var(--text-primary)] outline-none"
        >
          {sessions.length === 0 ? (
            <option value="">默认对话</option>
          ) : (
            sessions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title} ({s.count})
              </option>
            ))
          )}
        </select>
        <RhineButton size="compact" onClick={() => void handleNewSession()}>
          新建
        </RhineButton>
        <RhineButton size="compact" variant="ghost" onClick={() => void handleDeleteSession()} disabled={sessions.length === 0}>
          删除
        </RhineButton>
      </div>

      {/* 消息流 */}
      <div ref={scrollRef} className="flex-1 overflow-auto p-3 space-y-2.5 text-[12px]">
        {messages.map((msg, i) => (
          <div
            key={i}
            className={`p-2.5 rounded-[2px] border space-y-2 ${
              msg.role === "user"
                ? "ml-6 bg-[var(--row-selected-bg)] border-[var(--primary)]/40 text-[var(--text-bright)]"
                : "mr-3 bg-[var(--bg-dark)]/60 border-[var(--border)] text-[var(--text-primary)]"
            }`}
          >
            {msg.image && (
              <img src={msg.image} alt="粘贴预览" className="max-h-36 rounded-[2px] border border-[var(--border)] object-contain" />
            )}

            {msg.toolSteps && msg.toolSteps.length > 0 && (
              <div className="space-y-1">
                {msg.toolSteps.map((step) => (
                  <div
                    key={step.tool}
                    className="flex items-center justify-between gap-2 px-2 py-1 rounded-[2px] text-[10px] bg-[var(--bg-surface)] border border-[var(--border)]"
                  >
                    <span className="truncate font-mono text-[var(--text-secondary)]">{step.tool}</span>
                    <RhineBadge tone={step.status === "done" ? "green" : step.status === "error" ? "red" : "yellow"}>
                      {step.status === "done" ? "完成" : step.status === "error" ? "异常" : "执行中"}
                    </RhineBadge>
                  </div>
                ))}
              </div>
            )}

            {msg.reasoning && (
              <details className="text-[10px] text-[var(--text-secondary)] border border-[var(--border)]/60 rounded-[2px] px-2 py-1">
                <summary className="cursor-pointer select-none">思考过程</summary>
                <div className="mt-1 whitespace-pre-wrap break-words selectable">{msg.reasoning}</div>
              </details>
            )}

            <div className="whitespace-pre-wrap break-words selectable">
              {msg.content || (running && i === messages.length - 1 ? "思考与检索中..." : "")}
            </div>

            {msg.evidence && msg.evidence.length > 0 && (
              <div className="flex flex-wrap gap-1 pt-1 border-t border-[var(--border)]/50">
                {msg.evidence.map((chip, idx) => (
                  <button
                    key={`${chip.label}-${idx}`}
                    type="button"
                    onClick={() => setNav(chip.nav)}
                    className="px-1.5 py-0.5 text-[10px] rounded-[2px] bg-[var(--primary)]/15 text-[var(--primary)] border border-[var(--primary)]/40 hover:bg-[var(--primary)]/25 cursor-pointer"
                  >
                    {chip.label} ↗
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* 底部输入与动态快捷提问 */}
      <div className="shrink-0 p-2.5 border-t border-[var(--border)] bg-[var(--bg-surface)] space-y-2">
        <div className="flex flex-wrap gap-1">
          {quickPrompts.map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => void sendPrompt(p)}
              disabled={running}
              className="px-1.5 py-0.5 text-[10px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:border-[var(--primary)]/50 cursor-pointer disabled:opacity-50"
            >
              {p}
            </button>
          ))}
        </div>

        {pastedImage && (
          <div className="relative inline-block border border-[var(--border)] rounded-[2px] p-1 bg-[var(--bg-dark)]">
            <img src={pastedImage} alt="待发送图片" className="max-h-20 rounded-[2px]" />
            <button
              type="button"
              onClick={() => setPastedImage(null)}
              className="absolute -top-1.5 -right-1.5 w-4 h-4 rounded-full bg-[var(--accent-red)] text-white text-[10px] flex items-center justify-center cursor-pointer"
              aria-label="移除图片"
            >
              ×
            </button>
          </div>
        )}

        <div className="flex gap-1.5">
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
            placeholder="输入问题或 Ctrl+V 粘贴截图... (Enter 发送)"
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[12px] outline-none focus:border-[var(--primary)] resize-none selectable"
          />
          <RhineButton variant="primary" disabled={running} onClick={() => void sendPrompt(input, pastedImage)}>
            {running ? "生成中" : "发送"}
          </RhineButton>
        </div>
      </div>
    </div>
  );
};
