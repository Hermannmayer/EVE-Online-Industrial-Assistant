/**
 * 自定义市场源健康状态提示条：当所选堡垒/低安源处于 403/404 或未同步状态时就地提供操作入口。
 */

import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineButton } from "../ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";
import { useMarketSources } from "../../hooks/useMarketSources";

export interface MarketSourceHealthBannerProps {
  sourceIdOrHub: string;
}

export const MarketSourceHealthBanner: React.FC<MarketSourceHealthBannerProps> = ({ sourceIdOrHub }) => {
  const { t } = useTranslation();
  const openDialog = useShellStore((s) => s.openDialog);
  const pushToast = useShellStore((s) => s.pushToast);
  const { sources, syncSource } = useMarketSources();
  const [syncing, setSyncing] = useState(false);

  const src = sources.find(
    (s) => s.source_id === sourceIdOrHub || (s.is_builtin && s.short_label === sourceIdOrHub)
  );
  if (!src || src.is_builtin) return null;
  if (src.status === "ok" && src.last_sync_at) return null;

  const isAuthErr = src.status === "auth_error";
  const isNotFound = src.status === "not_found";

  const handleSync = async () => {
    setSyncing(true);
    try {
      const res = await syncSource(src.source_id);
      if (res.ok) {
        pushToast(t("common.marketSource.syncOkTitle"), src.short_label, "success");
      } else {
        pushToast(t("common.marketSource.syncFailTitle"), res.error || src.short_label, "error");
      }
    } catch (err) {
      pushToast(t("common.marketSource.syncFailTitle"), String(err), "error");
    } finally {
      setSyncing(false);
    }
  };

  const toneCls = isAuthErr || isNotFound
    ? "border-[var(--accent-red)]/50 bg-[var(--accent-red)]/10 text-[var(--accent-red)]"
    : "border-[var(--accent-yellow)]/50 bg-[var(--accent-yellow)]/10 text-[var(--accent-yellow)]";

  return (
    <div className={`flex items-center justify-between gap-2 px-3 py-1.5 border-b text-[11px] shrink-0 ${toneCls}`}>
      <span className="truncate">
        {isAuthErr
          ? t("common.marketSource.banner.authError", { name: src.short_label, error: src.last_error || "403" })
          : isNotFound
          ? t("common.marketSource.banner.notFound", { name: src.short_label })
          : t("common.marketSource.banner.idle", { name: src.short_label })}
      </span>
      <div className="flex items-center gap-1.5 shrink-0">
        {isAuthErr && (
          <RhineButton size="compact" onClick={() => openDialog("char-settings")}>
            {t("common.marketSource.banner.goAuth")}
          </RhineButton>
        )}
        <RhineButton size="compact" disabled={syncing} onClick={() => void handleSync()}>
          {syncing ? t("common.marketSource.syncing") : t("common.marketSource.syncNow")}
        </RhineButton>
        <RhineButton size="compact" variant="ghost" onClick={() => openDialog("sync-config")}>
          {t("common.marketSource.banner.manage")}
        </RhineButton>
      </div>
    </div>
  );
};
