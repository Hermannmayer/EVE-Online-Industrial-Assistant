/**
 * AI 助手多会话历史抽屉：支持宽屏常驻与窄栏滑出覆盖两种形态，提供搜索、时间分组、置顶、内联重命名、后台生成指示与未读绿点。
 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineIcon } from "../../ui/RhineIcon";
import type { SessionSummary } from "./types";

interface SessionDrawerProps {
  open: boolean;
  pinnedOpen: boolean;
  sessions: SessionSummary[];
  activeSessionId: string;
  runningBySession: Record<string, boolean>;
  unreadDoneSessions: Record<string, boolean>;
  onClose: () => void;
  onNewSession: () => void;
  onSwitchSession: (sid: string) => void;
  onDeleteSession: (sid: string) => void;
  onRenameSession: (sid: string, title: string) => void;
  onTogglePinSession: (sid: string, pinned: boolean) => void;
  onSearchSessions: (query: string) => Promise<SessionSummary[]>;
}

type GroupKey = "pinned" | "today" | "week" | "earlier";

const GROUP_LABEL_KEYS: Record<GroupKey, string> = {
  pinned: "common.ai.sessions.pinned",
  today: "common.ai.sessions.today",
  week: "common.ai.sessions.week",
  earlier: "common.ai.sessions.earlier",
};

const GROUP_ORDER: GroupKey[] = ["pinned", "today", "week", "earlier"];

function parseTimestamp(raw?: string): number {
  if (!raw) return 0;
  const numeric = Number(raw);
  if (Number.isFinite(numeric) && numeric > 0) {
    return numeric < 1e12 ? numeric * 1000 : numeric;
  }
  const parsed = Date.parse(raw);
  return Number.isNaN(parsed) ? 0 : parsed;
}

function classifySessionGroup(s: SessionSummary, startOfToday: number, sevenDaysAgo: number): GroupKey {
  if (s.pinned) return "pinned";
  const ts = parseTimestamp(s.updated_at);
  if (!ts) return "earlier";
  if (ts >= startOfToday) return "today";
  if (ts >= sevenDaysAgo) return "week";
  return "earlier";
}

export const SessionDrawer: React.FC<SessionDrawerProps> = ({
  open,
  pinnedOpen,
  sessions,
  activeSessionId,
  runningBySession,
  unreadDoneSessions,
  onClose,
  onNewSession,
  onSwitchSession,
  onDeleteSession,
  onRenameSession,
  onTogglePinSession,
  onSearchSessions,
}) => {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [remoteItems, setRemoteItems] = useState<SessionSummary[] | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const editInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setRemoteItems(null);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      void onSearchSessions(trimmed).then((items) => {
        if (!cancelled) setRemoteItems(items);
      });
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, onSearchSessions]);

  useEffect(() => {
    if (editingId && editInputRef.current) {
      editInputRef.current.focus();
      editInputRef.current.select();
    }
  }, [editingId]);

  const displayedSessions = useMemo(() => {
    const trimmed = query.trim().toLowerCase();
    if (!trimmed) return sessions;
    if (remoteItems !== null) return remoteItems;
    return sessions.filter((s) => (s.title || "").toLowerCase().includes(trimmed));
  }, [query, remoteItems, sessions]);

  const grouped = useMemo(() => {
    const now = new Date();
    const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    const sevenDaysAgo = startOfToday - 6 * 24 * 60 * 60 * 1000;
    const buckets: Record<GroupKey, SessionSummary[]> = {
      pinned: [],
      today: [],
      week: [],
      earlier: [],
    };
    for (const s of displayedSessions) {
      buckets[classifySessionGroup(s, startOfToday, sevenDaysAgo)].push(s);
    }
    return buckets;
  }, [displayedSessions]);

  const startEditing = (s: SessionSummary) => {
    setEditingId(s.id);
    setEditingTitle(s.title || t("common.ai.session.newTitle"));
  };

  const commitEditing = () => {
    if (!editingId) return;
    const next = editingTitle.trim();
    if (next) onRenameSession(editingId, next);
    setEditingId(null);
    setEditingTitle("");
  };

  const cancelEditing = () => {
    setEditingId(null);
    setEditingTitle("");
  };

  if (!open) return null;

  const panel = (
    <aside
      className={`flex flex-col h-full min-h-0 bg-[var(--bg-surface)] border-r border-[var(--border)] select-none ${
        pinnedOpen ? "w-[220px] shrink-0" : "w-[240px] max-w-[82%] shadow-2xl"
      }`}
    >
      <div className="shrink-0 p-2 space-y-1.5 border-b border-[var(--border)]">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              onNewSession();
              if (!pinnedOpen) onClose();
            }}
            className="flex-1 h-7 px-2 inline-flex items-center justify-center gap-1 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-bright)] hover:border-[var(--primary)] cursor-pointer transition-colors"
            style={{ fontSize: "var(--fs-xs)" }}
          >
            <RhineIcon name="plus" size={12} />
            <span>{t("common.ai.header.newSession")}</span>
          </button>
          {!pinnedOpen && (
            <button
              type="button"
              title={t("common.ai.sessions.collapseHistory")}
              onClick={onClose}
              className="w-7 h-7 inline-flex items-center justify-center rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] hover:bg-[var(--bg-hover)] cursor-pointer"
            >
              <RhineIcon name="x" size={13} />
            </button>
          )}
        </div>

        <div className="relative flex items-center">
          <RhineIcon
            name="magnifying-glass"
            size={12}
            className="pointer-events-none absolute left-2 text-[var(--text-secondary)]"
          />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t("common.ai.sessions.searchPlaceholder")}
            className="w-full h-7 pl-6 pr-6 rounded-[2px] bg-[var(--bg-dark)] border border-[var(--border)] text-[var(--text-primary)] placeholder:text-[var(--text-secondary)]/70 outline-none focus:border-[var(--primary)]"
            style={{ fontSize: "var(--fs-xs)" }}
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              className="absolute right-1.5 text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
              aria-label={t("common.ai.sessions.clearSearch")}
            >
              <RhineIcon name="x" size={11} />
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-1.5 py-1.5 space-y-2">
        {displayedSessions.length === 0 ? (
          <div
            className="px-2 py-6 text-center text-[var(--text-secondary)] opacity-80"
            style={{ fontSize: "var(--fs-xs)" }}
          >
            {query.trim() ? t("common.ai.sessions.noMatches") : t("common.ai.sessions.emptyHistory")}
          </div>
        ) : (
          GROUP_ORDER.map((groupKey) => {
            const list = grouped[groupKey];
            if (list.length === 0) return null;
            return (
              <div key={groupKey} className="space-y-0.5">
                <div
                  className="px-1.5 py-0.5 text-[var(--text-secondary)] opacity-75 font-medium tracking-wide"
                  style={{ fontSize: "10px" }}
                >
                  {t(GROUP_LABEL_KEYS[groupKey])}
                </div>
                {list.map((s) => {
                  const isActive = s.id === activeSessionId;
                  const isRunning = Boolean(runningBySession[s.id]);
                  const hasUnread = Boolean(unreadDoneSessions[s.id]) && !isActive;
                  const isEditing = editingId === s.id;
                  return (
                    <div
                      key={s.id}
                      onClick={() => {
                        if (isEditing) return;
                        onSwitchSession(s.id);
                        if (!pinnedOpen) onClose();
                      }}
                      className={`group relative flex items-center gap-1.5 px-2 py-1.5 rounded-[2px] border cursor-pointer transition-colors ${
                        isActive
                          ? "bg-[var(--bg-surface-light)] border-[var(--accent-cyan)]/70 text-[var(--text-bright)]"
                          : "bg-transparent border-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]"
                      }`}
                      style={{ fontSize: "var(--fs-xs)" }}
                    >
                      <span className="shrink-0 w-2.5 flex items-center justify-center">
                        {isRunning ? (
                          <span
                            className="w-1.5 h-1.5 rounded-full bg-[var(--accent-yellow)] animate-pulse"
                            title={t("common.ai.sessions.generating")}
                          />
                        ) : hasUnread ? (
                          <span
                            className="w-1.5 h-1.5 rounded-full bg-[var(--accent-green)]"
                            title={t("common.ai.sessions.newReplyReady")}
                          />
                        ) : s.pinned ? (
                          <RhineIcon name="push-pin" size={10} className="text-[var(--primary)]" />
                        ) : null}
                      </span>

                      {isEditing ? (
                        <input
                          ref={editInputRef}
                          type="text"
                          value={editingTitle}
                          onChange={(e) => setEditingTitle(e.target.value)}
                          onClick={(e) => e.stopPropagation()}
                          onBlur={commitEditing}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") commitEditing();
                            else if (e.key === "Escape") cancelEditing();
                          }}
                          className="flex-1 min-w-0 h-5 px-1 rounded-[2px] bg-[var(--bg-dark)] border border-[var(--primary)] text-[var(--text-bright)] outline-none"
                          style={{ fontSize: "var(--fs-xs)" }}
                        />
                      ) : (() => {
                        const rawTitle = s.title?.trim() || "";
                        const displayTitle =
                          !rawTitle || rawTitle === "\u9ed8\u8ba4\u5bf9\u8bdd" || rawTitle === "\u65b0\u5bf9\u8bdd"
                            ? t("common.ai.session.newTitle")
                            : rawTitle;
                        return (
                          <span
                            className="flex-1 min-w-0 truncate"
                            title={displayTitle}
                            onDoubleClick={(e) => {
                              e.stopPropagation();
                              startEditing(s);
                            }}
                          >
                            {displayTitle}
                          </span>
                        );
                      })()}

                      {!isEditing && (
                        <div className="hidden group-hover:flex items-center gap-0.5 shrink-0 bg-inherit pl-1">
                          <button
                            type="button"
                            title={s.pinned ? t("common.ai.sessions.unpin") : t("common.ai.sessions.pin")}
                            onClick={(e) => {
                              e.stopPropagation();
                              onTogglePinSession(s.id, !s.pinned);
                            }}
                            className={`p-0.5 rounded-[2px] cursor-pointer ${
                              s.pinned
                                ? "text-[var(--primary)]"
                                : "text-[var(--text-secondary)] hover:text-[var(--text-bright)]"
                            }`}
                          >
                            <RhineIcon name="push-pin" size={11} />
                          </button>
                          <button
                            type="button"
                            title={t("common.ai.sessions.rename")}
                            onClick={(e) => {
                              e.stopPropagation();
                              startEditing(s);
                            }}
                            className="p-0.5 rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
                          >
                            <svg width="11" height="11" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5">
                              <path d="M11.5 2.5l2 2L5 13H3v-2l8.5-8.5z" />
                            </svg>
                          </button>
                          <button
                            type="button"
                            title={t("common.ai.session.deleteTitle")}
                            onClick={(e) => {
                              e.stopPropagation();
                              onDeleteSession(s.id);
                            }}
                            className="p-0.5 rounded-[2px] text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
                          >
                            <RhineIcon name="trash" size={11} />
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })
        )}
      </div>
    </aside>
  );

  if (pinnedOpen) return panel;

  return (
    <div className="absolute inset-0 z-30 flex">
      {panel}
      <div
        className="flex-1 bg-black/45 backdrop-blur-[1px]"
        onClick={onClose}
        aria-hidden="true"
      />
    </div>
  );
};
