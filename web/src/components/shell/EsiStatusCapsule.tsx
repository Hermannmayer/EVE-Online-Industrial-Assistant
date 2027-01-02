/**
 * 顶部全局 ESI 账号状态胶囊：展示已授权角色健康度、Token 有效期，并提供一键刷新全部与直达授权/增权入口。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../lib/api";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "../ui/RhineControls";
import { RhineIcon } from "../ui/RhineIcon";

interface EsiAccountStatus {
  character_id: number;
  character_name: string;
  token_state?: string;
  access_expires_at?: string | null;
  granted_scopes?: string[];
}

interface EsiStatusResp {
  accounts?: EsiAccountStatus[];
}

const RECOMMENDED_OPTIONAL_SCOPES = [
  "esi-wallet.read_corporation_wallets.v1",
  "esi-markets.structure_markets.v1",
];

function computeAccountTone(
  acc: EsiAccountStatus,
  sharedOptionalGranted?: Set<string>
): "green" | "yellow" | "red" {
  const state = String(acc.token_state || "").toLowerCase();
  if (state === "revoked" || state === "error" || state === "expired") {
    return "red";
  }
  const scopes = new Set(acc.granted_scopes || []);
  const hasMissingOptional = RECOMMENDED_OPTIONAL_SCOPES.some(
    (sc) => !scopes.has(sc) && !sharedOptionalGranted?.has(sc)
  );
  if (state === "expiring" || hasMissingOptional) {
    return "yellow";
  }
  return "green";
}

function formatExpiry(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16).replace("T", " ");
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

export const EsiStatusCapsule: React.FC = () => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const openDialog = useShellStore((s) => s.openDialog);
  const charTick = useShellStore((s) => s.eventVersion.char_config_changed || 0);

  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [refreshingAll, setRefreshingAll] = useState(false);
  const [accounts, setAccounts] = useState<EsiAccountStatus[]>([]);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const loadStatus = useCallback(async () => {
    setLoading(true);
    try {
      const res = await apiGet<EsiStatusResp>("/api/system/esi/status");
      setAccounts(Array.isArray(res?.accounts) ? res.accounts : []);
    } catch {
      setAccounts([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus, charTick]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const sharedOptionalGranted = new Set<string>();
  for (const acc of accounts) {
    for (const sc of acc.granted_scopes || []) {
      if (RECOMMENDED_OPTIONAL_SCOPES.includes(sc)) {
        sharedOptionalGranted.add(sc);
      }
    }
  }
  const tones = accounts.map((acc) => computeAccountTone(acc, sharedOptionalGranted));
  const overallTone: "green" | "yellow" | "red" =
    accounts.length === 0 || tones.includes("red")
      ? "red"
      : tones.includes("yellow")
      ? "yellow"
      : "green";
  const dotColor =
    overallTone === "green"
      ? "var(--accent-green)"
      : overallTone === "yellow"
      ? "var(--accent-yellow)"
      : "var(--accent-red)";

  const handleRefreshAll = async () => {
    if (refreshingAll || accounts.length === 0) return;
    setRefreshingAll(true);
    let okCount = 0;
    let failCount = 0;
    try {
      for (const acc of accounts) {
        try {
          await apiSend("POST", "/api/system/esi/refresh", { character_id: acc.character_id });
          okCount += 1;
        } catch {
          failCount += 1;
        }
      }
      await loadStatus();
      pushToast(
        t("common.shell.esiCapsule.refreshTitle"),
        t("common.shell.esiCapsule.refreshResult", { ok: okCount, fail: failCount }),
        failCount > 0 ? "warning" : "success"
      );
    } finally {
      setRefreshingAll(false);
    }
  };

  const handleOpenAuthManager = () => {
    setOpen(false);
    try {
      sessionStorage.setItem("pending_char_settings_tab", "esi");
    } catch {
      // ignore
    }
    openDialog("char-settings");
    window.dispatchEvent(new CustomEvent("eve:open-esi-auth"));
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => {
          setOpen((v) => !v);
          if (!open) void loadStatus();
        }}
        title={t("common.shell.esiCapsule.tooltip")}
        className="flex items-center gap-1.5 px-2 py-1 rounded-[2px] bg-[var(--bg-surface-light)]/70 border border-[var(--border)]/80 hover:bg-[var(--bg-hover)] cursor-pointer transition-colors"
      >
        <span
          className="inline-block w-2 h-2 rounded-full shrink-0"
          style={{ backgroundColor: dotColor }}
        />
        <span className="tabular-nums whitespace-nowrap text-[var(--text-primary)]" style={{ fontSize: "var(--fs-sm)" }}>
          {t("common.shell.esiCapsule.label", { count: accounts.length })}
        </span>
      </button>

      {open && (
        <div
          style={{ fontSize: "var(--fs-base)" }}
          className="absolute right-0 top-full mt-1 z-50 w-[300px] bg-[var(--bg-elevated)] border border-[var(--border)] rounded-[2px] shadow-2xl p-2 space-y-2"
        >
          <div className="flex items-center justify-between gap-2 pb-1.5 border-b border-[var(--border)]">
            <span className="text-[12px] font-semibold text-[var(--text-bright)]">
              {t("common.shell.esiCapsule.popoverTitle")}
            </span>
            <button
              type="button"
              onClick={() => void loadStatus()}
              disabled={loading}
              className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer bg-transparent border-0"
            >
              <RhineIcon name="arrows-clockwise" size={12} className={loading ? "animate-spin" : ""} />
            </button>
          </div>

          {accounts.length === 0 ? (
            <div className="py-2 text-[11px] text-[var(--text-secondary)]">
              {t("common.shell.esiCapsule.empty")}
            </div>
          ) : (
            <div className="space-y-1 max-h-[180px] overflow-auto">
              {accounts.map((acc) => {
                const tone = computeAccountTone(acc, sharedOptionalGranted);
                const cDot =
                  tone === "green"
                    ? "var(--accent-green)"
                    : tone === "yellow"
                    ? "var(--accent-yellow)"
                    : "var(--accent-red)";
                return (
                  <div
                    key={acc.character_id}
                    className="flex items-center justify-between gap-2 px-1.5 py-1 rounded-[2px] bg-[var(--bg-dark)]/40 text-[11px]"
                  >
                    <span className="flex items-center gap-1.5 min-w-0">
                      <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: cDot }} />
                      <span className="truncate text-[var(--text-primary)]">{acc.character_name}</span>
                    </span>
                    <span className="text-[10px] text-[var(--text-secondary)] tabular-nums shrink-0">
                      {tone === "red"
                        ? t("common.shell.esiCapsule.stateRevoked")
                        : formatExpiry(acc.access_expires_at)}
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          <div className="flex items-center gap-1.5 pt-1.5 border-t border-[var(--border)]">
            <RhineButton
              size="compact"
              disabled={refreshingAll || accounts.length === 0}
              onClick={() => void handleRefreshAll()}
              className="flex-1"
            >
              {refreshingAll
                ? t("common.shell.esiCapsule.refreshing")
                : t("common.shell.esiCapsule.refreshAll")}
            </RhineButton>
            <RhineButton
              size="compact"
              variant="primary"
              onClick={handleOpenAuthManager}
              className="flex-1"
            >
              {t("common.shell.esiCapsule.manageAuth")}
            </RhineButton>
          </div>
        </div>
      )}
    </div>
  );
};
