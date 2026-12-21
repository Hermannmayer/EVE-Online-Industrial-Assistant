/**
 * 全局 AI 助手右侧停靠栏：多会话新建/切换/清空/删除、SSE 真流式问答（支持中止与重试）、安全 Markdown 渲染、
 * 工具进度卡片、证据芯片跨页跳转、智能自动滚动 + 回到底部悬浮钮、图片选择/粘贴与按页快捷提问。
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiGet, apiSend } from "../../lib/api";
import { copyToClipboard } from "../../lib/desktop";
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
  watchlist: ["总结今日市场大盘走势", "检查我的关注物品预警", "查看 LP 商店高汇率排行"],
  industry: ["列出我的生产计划进度", "汇总当前采购缺料", "查看我拥有的蓝图"],
  storage: ["盘点各机库资产库存", "哪些库存材料值得补充"],
  trade: ["检查 PLEX 跨区套利价差", "近期有哪些异动商品"],
  contract: ["查看当前合同列表", "分析高风险合同"],
  query: ["查询当前市场热点脉冲", "对比各大贸易枢纽行情"],
  estimate: ["给我今日工业投资机会简报", "查看近期价格异动榜"],
};

function normalizeNav(raw: unknown): NavKey {
  const s = String(raw || "watchlist");
  if (s === "monitor") return "watchlist";
  if (["query", "estimate", "trade", "industry", "watchlist", "contract", "storage"].includes(s)) {
    return s as NavKey;
  }
  return "watchlist";
}

function normalizeMsg(raw: Record<string, unknown>): ChatMsg {
  const role = raw.role === "user" || raw.role === "system" ? raw.role : "assistant";
  const evidenceRaw = Array.isArray(raw.evidence)
    ? (raw.evidence as Record<string, unknown>[]).map((c) => ({
        label: String(c.label || ""),
        nav: normalizeNav(c.nav),
        tool: c.tool ? String(c.tool) : undefined,
      }))
    : undefined;
  return {
    role,
    content: String(raw.content ?? raw.text ?? ""),
    reasoning: raw.reasoning ? String(raw.reasoning) : undefined,
    image: typeof raw.image === "string" ? raw.image : null,
    evidence: evidenceRaw,
  };
}

/** 轻量安全 Markdown 渲染（零 dangerouslySetInnerHTML，杜绝 XSS 与布局递归） */
const SafeMarkdown: React.FC<{ text: string }> = ({ text }) => {
  const lines = text.split("\n");
  const blocks: React.ReactNode[] = [];
  let inCode = false;
  let codeLines: string[] = [];

  const renderInline = (line: string, keyPrefix: string) => {
    const parts = line.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
    return parts.map((part, idx) => {
      if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
        return (
          <code
            key={`${keyPrefix}-c-${idx}`}
            className="px-1 py-0.2 rounded-[2px] bg-[var(--bg-surface-light)] text-[var(--accent-cyan)] font-mono text-[11px]"
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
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
            className="my-1 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] overflow-x-auto text-[11px] font-mono text-[var(--text-primary)] selectable"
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
    if (line.startsWith("### ")) {
      blocks.push(
        <div key={`h3-${i}`} className="font-semibold text-[12px] text-[var(--primary)] mt-1.5 mb-0.5">
          {renderInline(line.slice(4), `h3-${i}`)}
        </div>
      );
    } else if (line.startsWith("## ")) {
      blocks.push(
        <div key={`h2-${i}`} className="font-semibold text-[13px] text-[var(--text-bright)] mt-2 mb-0.5">
          {renderInline(line.slice(3), `h2-${i}`)}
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
    } else if (line.startsWith("- ") || line.startsWith("* ")) {
      blocks.push(
        <div key={`li-${i}`} className="flex gap-1.5 pl-1">
          <span className="text-[var(--primary)] shrink-0">•</span>
          <span className="break-words">{renderInline(line.slice(2), `li-${i}`)}</span>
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

  return <div className="space-y-0.5 selectable">{blocks}</div>;
};

export const AiChatOverlay: React.FC = () => {
  const activeNav = useShellStore((s) => s.activeNav);
  const setNav = useShellStore((s) => s.setNav);
  const setAiOpen = useShellStore((s) => s.setAiOpen);
  const openDialog = useShellStore((s) => s.openDialog);
  const pushToast = useShellStore((s) => s.pushToast);
  const settingsChangedVer = useShellStore((s) => s.eventVersion.settings_changed || 0);
  const pendingPrompt = useShellStore((s) => s.pendingAiPrompt);
  const consumePendingAiPrompt = useShellStore((s) => s.consumePendingAiPrompt);

  const [tools, setTools] = useState<ToolMeta[]>([]);
  const [aiConfigured, setAiConfigured] = useState<boolean | null>(null);
  const [aiModelName, setAiModelName] = useState<string>("");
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
  const [showScrollBottom, setShowScrollBottom] = useState(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const autoFollowRef = useRef(true);
  const abortRef = useRef<AbortController | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadSessions = useCallback(async (syncMessages = false) => {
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
        if (mres.messages && mres.messages.length > 0) {
          setMessages(mres.messages.map(normalizeMsg));
        }
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    void apiGet<{ items: ToolMeta[] }>("/api/ai/tools")
      .then((res) => setTools(res.items || []))
      .catch(() => {});
    void apiGet<{ configured: boolean; model: string }>("/api/ai/config")
      .then((res) => {
        setAiConfigured(Boolean(res.configured));
        setAiModelName(res.model || "");
      })
      .catch(() => {});
    void loadSessions(true);
  }, [loadSessions, settingsChangedVer]);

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
  }, [messages, running]);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  const stopStream = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setRunning(false);
  };

  const sendPrompt = useCallback(
    async (rawText: string, imgDataUrl: string | null = null) => {
      const text = rawText.trim();
      if (!text || running) return;
      setInput("");
      setPastedImage(null);
      setRunning(true);
      autoFollowRef.current = true;

      const controller = new AbortController();
      abortRef.current = controller;

      setMessages((prev) => [
        ...prev,
        { role: "user", content: text, image: imgDataUrl },
        { role: "assistant", content: "", toolSteps: [], evidence: [] },
      ]);

      try {
        const resp = await fetch("/api/ai/chat/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
          signal: controller.signal,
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
              const chips = (ev.items as Record<string, unknown>[]).map((c) => ({
                label: String(c.label || ""),
                nav: normalizeNav(c.nav),
                tool: c.tool ? String(c.tool) : undefined,
              }));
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
          setMessages((prev) => {
            const next = [...prev];
            const last = next[next.length - 1];
            if (last && last.role === "assistant") {
              next[next.length - 1] = { ...last, content: last.content || `流式请求失败：${String(err)}` };
            }
            return next;
          });
        }
      } finally {
        abortRef.current = null;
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
    abortRef.current?.abort();
    try {
      const res = await apiSend<{ session: SessionSummary; items: SessionSummary[] }>("POST", "/api/ai/sessions", {
        title: "新对话",
      });
      setSessions(res.items || []);
      setActiveSessionId(res.session.id);
      setMessages([{ role: "assistant", content: "已创建新会话。你可以继续提问或使用下方快捷指令。" }]);
    } catch {
      // ignore
    }
  };

  const handleClearSession = async () => {
    abortRef.current?.abort();
    if (!activeSessionId) {
      setMessages([{ role: "assistant", content: "当前会话已清空。" }]);
      return;
    }
    try {
      await apiSend("POST", `/api/ai/sessions/${encodeURIComponent(activeSessionId)}/clear`);
      setMessages([{ role: "assistant", content: "当前会话历史已清空。" }]);
      void loadSessions(false);
      pushToast("AI 助手", "已清空当前会话", "info");
    } catch {
      // ignore
    }
  };

  const handleExportMarkdown = async () => {
    const md = messages
      .map((m) => `### ${m.role === "user" ? "用户" : "AI 助手"}\n\n${m.content}\n`)
      .join("\n");
    await copyToClipboard(md);
    pushToast("导出对话", "已将当前会话 Markdown 复制到剪贴板", "success");
  };

  const handleSwitchSession = async (sid: string) => {
    if (!sid || sid === activeSessionId) return;
    setActiveSessionId(sid);
    try {
      const res = await apiGet<{ messages: Record<string, unknown>[] }>(
        `/api/ai/sessions/${encodeURIComponent(sid)}/messages`
      );
      setMessages(
        res.messages && res.messages.length > 0
          ? res.messages.map(normalizeMsg)
          : [{ role: "assistant", content: "当前会话暂无历史消息。" }]
      );
      void loadSessions(false);
    } catch {
      // ignore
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
      // ignore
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

  const handlePickImage = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") setPastedImage(reader.result);
    };
    reader.readAsDataURL(file);
    e.target.value = "";
  };

  const quickPrompts = useMemo(
    () => QUICK_PROMPTS_BY_NAV[activeNav] || ["总结今日市场大盘", "检查我的关注物品", "盘点当前资产库存"],
    [activeNav]
  );

  return (
    <div className="flex flex-col h-full min-h-0 relative">
      {/* 顶栏 */}
      <div className="h-10 shrink-0 px-2.5 flex items-center justify-between border-b border-[var(--border)] bg-[var(--bg-surface-light)]/50">
        <div className="flex items-center gap-1.5 text-[12px] font-semibold text-[var(--text-bright)] min-w-0">
          <RhineIcon name="star" size={14} className="text-[var(--primary)] shrink-0" />
          <span className="truncate">AI 助手</span>
          <RhineBadge tone="primary">{tools.length} 工具</RhineBadge>
          <RhineBadge tone="neutral">只读</RhineBadge>
        </div>
        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            title="导出 Markdown 到剪贴板"
            onClick={() => void handleExportMarkdown()}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          >
            <RhineIcon name="copy" size={13} />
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
            title="AI 模型配置"
            onClick={() => openDialog("settings", 2)}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--primary)] cursor-pointer"
          >
            <RhineIcon name="gear-six" size={13} />
          </button>
          <button
            type="button"
            title="关闭"
            onClick={() => setAiOpen(false)}
            className="p-1 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          >
            <RhineIcon name="x" size={14} />
          </button>
        </div>
      </div>

      {/* 未配置提示条 */}
      {aiConfigured === false && (
        <div className="shrink-0 px-2.5 py-1.5 bg-[var(--accent-yellow)]/10 border-b border-[var(--accent-yellow)]/30 flex items-center justify-between gap-2 text-[11px]">
          <span className="text-[var(--accent-yellow)] truncate">未配置在线模型（当前仅本地工具模式）</span>
          <button
            type="button"
            onClick={() => openDialog("settings", 2)}
            className="shrink-0 px-2 py-0.5 bg-[var(--primary)] text-[var(--text-on-primary)] rounded-[2px] text-[10px] cursor-pointer"
          >
            去配置
          </button>
        </div>
      )}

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
      <div ref={scrollRef} onScroll={handleScroll} className="flex-1 overflow-auto p-3 space-y-2.5 text-[12px]">
        {messages.map((msg, i) => {
          const prevUser = msg.role === "assistant" && i > 0 && messages[i - 1]?.role === "user" ? messages[i - 1] : null;
          return (
            <div
              key={i}
              className={`group p-2.5 rounded-[2px] border space-y-2 ${
                msg.role === "user"
                  ? "ml-6 bg-[var(--row-selected-bg)] border-[var(--primary)]/40 text-[var(--text-bright)]"
                  : "mr-2 bg-[var(--bg-dark)]/60 border-[var(--border)] text-[var(--text-primary)]"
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

              {msg.content ? (
                <SafeMarkdown text={msg.content} />
              ) : (
                <div className="text-[var(--text-secondary)]">
                  {running && i === messages.length - 1 ? "思考与检索中..." : ""}
                </div>
              )}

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

              {msg.content && (
                <div className="flex items-center justify-end gap-2 pt-0.5 opacity-60 group-hover:opacity-100 transition-opacity text-[10px] text-[var(--text-secondary)]">
                  <button
                    type="button"
                    onClick={async () => {
                      await copyToClipboard(msg.content);
                      pushToast("已复制", "消息内容已复制到剪贴板", "info");
                    }}
                    className="hover:text-[var(--text-bright)] cursor-pointer"
                  >
                    复制
                  </button>
                  {prevUser && !running && (
                    <button
                      type="button"
                      onClick={() => void sendPrompt(prevUser.content, prevUser.image || null)}
                      className="hover:text-[var(--primary)] cursor-pointer"
                    >
                      重试
                    </button>
                  )}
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
          className="absolute right-4 bottom-32 z-20 px-2.5 py-1 rounded-full bg-[var(--bg-elevated)] border border-[var(--primary)]/60 text-[11px] text-[var(--text-bright)] shadow-lg cursor-pointer hover:bg-[var(--bg-hover)]"
        >
          ↓ 回到底部
        </button>
      )}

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

        <div className="flex gap-1.5 items-end">
          <input ref={fileInputRef} type="file" accept="image/*" onChange={handlePickImage} className="hidden" />
          <RhineButton
            size="compact"
            title="附带截图或图片"
            onClick={() => fileInputRef.current?.click()}
            disabled={running}
          >
            图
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
            placeholder="输入问题或 Ctrl+V 粘贴截图... (Enter 发送)"
            className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5 text-[12px] outline-none focus:border-[var(--primary)] resize-none selectable"
          />
          {running ? (
            <RhineButton variant="danger" onClick={stopStream}>
              停止
            </RhineButton>
          ) : (
            <RhineButton variant="primary" onClick={() => void sendPrompt(input, pastedImage)}>
              发送
            </RhineButton>
          )}
        </div>

        <div className="flex items-center justify-between text-[10px] text-[var(--text-secondary)]">
          <span className="truncate">
            模型：{aiConfigured ? aiModelName || "已配置" : "本地只读工具模式"}
          </span>
          <span className="tabular-nums">{messages.length} 条消息</span>
        </div>
      </div>
    </div>
  );
};
