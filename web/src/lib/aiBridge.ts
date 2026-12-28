/**
 * AI 助手跨窗口通信桥：基于 BroadcastChannel 与 localStorage 事件实现主窗与独立弹窗之间的 UI 遥控与会话同步。
 */

import type { AiContextPill } from "../stores/useShellStore";

export type AiBridgeMessage =
  | {
      type: "ai_ui_action";
      action: "navigate" | "select_entity";
      nav?: string;
      filters?: Record<string, unknown>;
      entity?: Record<string, unknown>;
      ts: number;
    }
  | {
      type: "ai_ask_prompt";
      prompt: string;
      pills?: AiContextPill[];
      ts: number;
    }
  | { type: "ai_popout_opened"; sessionId?: string; ts: number }
  | { type: "ai_popout_closed"; sessionId?: string; ts: number }
  | { type: "ai_session_sync"; sessionId: string; ts: number };

const CHANNEL_NAME = "eve-ai-bridge";
const STORAGE_KEY = "eve-ai-bridge:msg";
const POPOUT_ALIVE_KEY = "eve_ai_popout_alive";
const POPOUT_ALIVE_TTL_MS = 8000;

/** 刷新独立 AI 助手窗口的存活心跳时间戳（桌面态由主进程权威管理）。 */
export function markAiPopoutAlive(): void {
  if (typeof window === "undefined" || window.electronDesktop?.get_open_tool_windows) return;
  try {
    window.localStorage.setItem(POPOUT_ALIVE_KEY, String(Date.now()));
  } catch {
    // ignore storage quota/privacy mode errors
  }
}

/** 清除独立 AI 助手窗口的存活心跳标记（桌面态由主进程权威管理）。 */
export function clearAiPopoutAlive(): void {
  if (typeof window === "undefined" || window.electronDesktop?.get_open_tool_windows) return;
  try {
    window.localStorage.removeItem(POPOUT_ALIVE_KEY);
  } catch {
    // ignore storage errors
  }
}

/** 判断独立 AI 助手窗口当前是否存活（桌面态直查主进程，浏览器态走 8 秒 TTL 心跳）。 */
export function isAiPopoutAlive(): boolean {
  if (typeof window === "undefined") return false;
  const getOpen = window.electronDesktop?.get_open_tool_windows;
  if (getOpen) {
    try {
      const list = getOpen();
      return Array.isArray(list) && list.includes("ai-assistant");
    } catch {
      return false;
    }
  }
  try {
    const raw = window.localStorage.getItem(POPOUT_ALIVE_KEY);
    if (!raw) return false;
    const ts = Number(raw);
    return Number.isFinite(ts) && ts > 0 && Date.now() - ts <= POPOUT_ALIVE_TTL_MS;
  } catch {
    return false;
  }
}

interface BridgeEnvelope {
  id: string;
  msg: AiBridgeMessage;
}

const recentIds = new Set<string>();
const MAX_RECENT_IDS = 64;

function rememberId(id: string): boolean {
  if (recentIds.has(id)) return false;
  recentIds.add(id);
  if (recentIds.size > MAX_RECENT_IDS) {
    const first = recentIds.values().next().value;
    if (first) recentIds.delete(first);
  }
  return true;
}

function makeEnvelopeId(): string {
  return `${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
}

let sharedChannel: BroadcastChannel | null = null;

function getChannel(): BroadcastChannel | null {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") {
    return null;
  }
  if (!sharedChannel) {
    try {
      sharedChannel = new BroadcastChannel(CHANNEL_NAME);
    } catch {
      return null;
    }
  }
  return sharedChannel;
}

/**
 * 发布跨窗口桥消息。
 * 同时通过 BroadcastChannel 广播并写入 localStorage 作为兜底通知，接收端按信封 id 去重。
 */
export function publishAiBridge(msg: AiBridgeMessage): void {
  if (typeof window === "undefined") return;
  const envelope: BridgeEnvelope = { id: makeEnvelopeId(), msg };
  rememberId(envelope.id);

  const emit = window.electronDesktop?.emit_window_event;
  if (emit) {
    emit("ai_bridge", envelope);
    return;
  }

  const ch = getChannel();
  if (ch) {
    try {
      ch.postMessage(envelope);
    } catch {
      // ignore closed or unsupported channel
    }
  }

  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(envelope));
  } catch {
    // ignore storage quota/privacy mode errors
  }
}

/**
 * 订阅跨窗口桥消息。
 * 返回取消订阅函数，组件卸载时应调用以释放事件监听器。
 */
export function subscribeAiBridge(handler: (msg: AiBridgeMessage) => void): () => void {
  if (typeof window === "undefined") return () => {};

  const dispatch = (raw: unknown) => {
    if (!raw || typeof raw !== "object") return;
    const env = raw as Partial<BridgeEnvelope>;
    if (typeof env.id === "string" && env.msg && typeof env.msg === "object") {
      if (!rememberId(env.id)) return;
      handler(env.msg);
      return;
    }
    const maybeMsg = raw as Partial<AiBridgeMessage>;
    if (typeof maybeMsg.type === "string" && typeof maybeMsg.ts === "number") {
      handler(raw as AiBridgeMessage);
    }
  };

  const onWindowEvent = window.electronDesktop?.on_window_event;
  if (onWindowEvent) {
    let lastPopoutOpen: boolean | null = null;
    return onWindowEvent((ev) => {
      if (ev?.channel === "ai_bridge") {
        dispatch(ev.payload);
      } else if (ev?.channel === "tool_window_state" && ev.payload && typeof ev.payload === "object") {
        const st = ev.payload as { key?: unknown; open?: unknown };
        if (st.key !== "ai-assistant" || typeof st.open !== "boolean") return;
        if (lastPopoutOpen === st.open) return;
        lastPopoutOpen = st.open;
        handler({ type: st.open ? "ai_popout_opened" : "ai_popout_closed", ts: Date.now() });
      }
    });
  }

  let bc: BroadcastChannel | null = null;
  const onBcMessage = (ev: MessageEvent) => {
    dispatch(ev.data);
  };
  if (typeof BroadcastChannel !== "undefined") {
    try {
      bc = new BroadcastChannel(CHANNEL_NAME);
      bc.addEventListener("message", onBcMessage);
    } catch {
      bc = null;
    }
  }

  const onStorage = (ev: StorageEvent) => {
    if (ev.key !== STORAGE_KEY || !ev.newValue) return;
    try {
      dispatch(JSON.parse(ev.newValue));
    } catch {
      // ignore malformed JSON
    }
  };
  window.addEventListener("storage", onStorage);

  return () => {
    if (bc) {
      bc.removeEventListener("message", onBcMessage);
      try {
        bc.close();
      } catch {
        // ignore
      }
    }
    window.removeEventListener("storage", onStorage);
  };
}
