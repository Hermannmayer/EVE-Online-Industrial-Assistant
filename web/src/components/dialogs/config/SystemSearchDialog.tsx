/**
 * 通用星系搜索选择对话框，向调用方返回选中的星系行。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineSearchField } from "../../ui/RhineControls";
import { apiGet } from "../../../lib/api";

export interface SystemSearchRow {
  solar_system_id: number;
  name: string;
  zh_name?: string;
  en_name?: string;
  security: number;
}

function secColor(sec: number): string {
  if (sec >= 0.45) return "var(--accent-green)";
  if (sec > 0) return "var(--accent-yellow)";
  return "var(--accent-red)";
}

export const SystemSearchDialog: React.FC<{
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onSelect: (sys: SystemSearchRow) => void;
  title?: string;
}> = ({ open, onOpenChange, onSelect, title }) => {
  const { t, i18n } = useTranslation();
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<SystemSearchRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState("");

  const fetchSystems = useCallback(async (q: string) => {
    setLoading(true);
    setError("");
    try {
      const list = await apiGet<SystemSearchRow[]>(
        `/api/system/search/systems?q=${encodeURIComponent(q.trim())}&limit=60`
      );
      setRows(Array.isArray(list) ? list : []);
    } catch (err) {
      setError(i18n.t("dialogs.config.systemSearch.searchFailed", { error: String(err) }));
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, [i18n]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setSelectedId(null);
    void fetchSystems("");
  }, [open, fetchSystems]);

  const selectedRow = useMemo(
    () => rows.find((r) => r.solar_system_id === selectedId) || null,
    [rows, selectedId]
  );

  const confirm = () => {
    if (!selectedRow) return;
    onSelect(selectedRow);
    onOpenChange(false);
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title ?? t("dialogs.config.systemSearch.title")}
      subtitle="SYSTEM SELECTOR"
      width={560}
      height={480}
      error={error}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>{t("dialogs.config.systemSearch.cancel")}</RhineButton>
          <RhineButton variant="primary" disabled={!selectedRow} onClick={confirm}>
            {t("dialogs.config.systemSearch.confirm")}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-2.5" style={{ fontSize: "var(--fs-base)" }}>
        <RhineSearchField
          value={query}
          onChange={setQuery}
          onDebouncedChange={(q) => void fetchSystems(q)}
          onSubmit={(q) => void fetchSystems(q)}
          placeholder={t("dialogs.config.systemSearch.placeholder")}
          className="w-full"
        />

        <div className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          <table className="w-full text-left border-collapse" style={{ fontSize: "var(--fs-sm)" }}>
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[var(--text-secondary)] border-b border-[var(--border)]">
              <tr>
                <th className="px-2.5 py-1.5 font-medium">{t("dialogs.config.systemSearch.columnName")}</th>
                <th className="px-2.5 py-1.5 font-medium text-right w-24">
                  {t("dialogs.config.systemSearch.columnSecurity")}
                </th>
                <th className="px-2.5 py-1.5 font-medium text-right w-28">
                  {t("dialogs.config.systemSearch.columnId")}
                </th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan={3} className="px-3 py-8 text-center text-[var(--text-secondary)]">
                    {t("dialogs.config.systemSearch.searching")}
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={3} className="px-3 py-8 text-center text-[var(--text-secondary)]">
                    {t("dialogs.config.systemSearch.noMatches")}
                  </td>
                </tr>
              ) : (
                rows.map((r) => {
                  const active = r.solar_system_id === selectedId;
                  const display = r.zh_name && r.en_name ? `${r.zh_name} (${r.en_name})` : r.name || r.zh_name || r.en_name || String(r.solar_system_id);
                  return (
                    <tr
                      key={r.solar_system_id}
                      onClick={() => setSelectedId(r.solar_system_id)}
                      onDoubleClick={() => {
                        setSelectedId(r.solar_system_id);
                        onSelect(r);
                        onOpenChange(false);
                      }}
                      className={`border-b border-[var(--border)]/40 cursor-pointer transition-colors ${
                        active ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)]" : "hover:bg-[var(--bg-hover)]"
                      }`}
                    >
                      <td className="px-2.5 py-1.5 truncate">{display}</td>
                      <td className="px-2.5 py-1.5 text-right font-mono tabular-nums" style={{ color: secColor(Number(r.security ?? 0)) }}>
                        {Number(r.security ?? 0).toFixed(2)}
                      </td>
                      <td className="px-2.5 py-1.5 text-right font-mono tabular-nums text-[var(--text-secondary)]">
                        {r.solar_system_id}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
          <span>{t("dialogs.config.systemSearch.resultsCount", { count: rows.length })}</span>
          <span>
            {t("dialogs.config.systemSearch.selectHint", {
              confirm: t("dialogs.config.systemSearch.confirm"),
            })}
          </span>
        </div>
      </div>
    </RhineDialog>
  );
};
