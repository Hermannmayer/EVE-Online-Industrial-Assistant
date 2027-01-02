/**
 * 材料覆盖查看窗口（/window/material-coverage）。
 */

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";
import { apiGet, fmtNum } from "../../../lib/api";
import { ItemIcon } from "../../../components/ui/RhineIcon";
import { RhineButton, RhineSelect } from "../../../components/ui/RhineControls";
import { useTableVirtualizer } from "../../../components/table/useTableVirtualizer";
import { StandaloneToolWindowShell, useCopyFeedback } from "../StandaloneToolWindowShell";
import { parseIntParam } from "./helpers";

interface HangarOption {
  id: number;
  name: string;
}

/* ============================================================================
 * 10. MaterialCoverageWindow (/window/material-coverage?hangarId=&hangarName=)
 * ========================================================================== */
interface MaterialCoverageItem {
  type_id?: number;
  name?: string;
  need?: number;
  owned?: number;
  missing?: number;
}

interface MaterialCoverageResp {
  hangar_id: number;
  hangar_name?: string;
  plans_summary?: string;
  items?: MaterialCoverageItem[];
  missing_kind?: number;
  missing_total?: number;
  coverage_pct?: number;
}

export const MaterialCoverageWindow: React.FC = () => {
  const { t } = useTranslation();
  const [sp, setSearchParams] = useSearchParams();
  const hangarId = parseIntParam(sp.get("hangarId"), 0);
  const hangarName = sp.get("hangarName") || "";
  const toolKey = `material-coverage:${hangarId}`;
  const { copyNotice, copyText } = useCopyFeedback();

  const [hangars, setHangars] = useState<HangarOption[]>([]);
  const [data, setData] = useState<MaterialCoverageResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const reqIdRef = React.useRef(0);
  const mountedRef = React.useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      reqIdRef.current += 1;
    };
  }, []);

  useEffect(() => {
    let active = true;
    void apiGet<{ items?: HangarOption[] }>("/api/inventory/hangars")
      .then((res) => {
        if (!active) return;
        const list = Array.isArray(res?.items) ? res.items : [];
        setHangars(list);
        if (!hangarId && list.length > 0) {
          setSearchParams(
            { hangarId: String(list[0].id), hangarName: list[0].name || "" },
            { replace: true }
          );
        }
      })
      .catch(() => {
        if (active) setHangars([]);
      });
    return () => {
      active = false;
    };
  }, [hangarId, setSearchParams]);

  const load = useCallback(async () => {
    if (!hangarId) return;
    const reqId = ++reqIdRef.current;
    setLoading(true);
    setError("");
    try {
      const res = await apiGet<MaterialCoverageResp>(`/api/industry/hangars/${hangarId}/material-coverage`);
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setData(res);
    } catch (err) {
      if (!mountedRef.current || reqId !== reqIdRef.current) return;
      setData(null);
      setError(String(err));
    } finally {
      if (mountedRef.current && reqId === reqIdRef.current) setLoading(false);
    }
  }, [hangarId]);

  useEffect(() => {
    void load();
  }, [load]);

  const items = data?.items ?? [];
  const missingItems = useMemo(() => items.filter((it) => Number(it.missing ?? 0) > 0), [items]);
  const pct = Math.min(100, Math.max(0, Number(data?.coverage_pct ?? 100)));
  const { scrollRef, indices, topPad, bottomPad } = useTableVirtualizer(items.length, { estimateSize: 32 });

  return (
    <StandaloneToolWindowShell
      toolKey={toolKey}
      title={t("windows.viewer.materialCoverage.title", {
        name: data?.hangar_name || hangarName || `#${hangarId}`,
      })}
      subtitle={t("windows.viewer.materialCoverage.subtitle", { pct: pct.toFixed(1) })}
      headerActions={
        hangars.length > 0 ? (
          <RhineSelect
            size="compact"
            value={hangarId ? String(hangarId) : ""}
            onChange={(val) => {
              const target = hangars.find((h) => String(h.id) === val);
              setSearchParams(
                { hangarId: val, hangarName: target?.name || "" },
                { replace: true }
              );
            }}
            options={hangars.map((h) => ({ value: String(h.id), label: h.name || `#${h.id}` }))}
            className="min-w-[140px]"
          />
        ) : undefined
      }
      onRefresh={() => void load()}
      copyNotice={copyNotice}
      statusText={t("windows.viewer.materialCoverage.status", {
        kinds: fmtNum(data?.missing_kind ?? missingItems.length),
        total: fmtNum(data?.missing_total),
      })}
      footerActions={
        <RhineButton
          size="compact"
          variant="primary"
          disabled={missingItems.length === 0}
          onClick={() => {
            const text = missingItems
              .map((it) => `${it.name || `#${it.type_id}`}* ${Math.ceil(Number(it.missing ?? 0))}`)
              .join("\n");
            void copyText(text, t("windows.viewer.materialCoverage.missingMultibuy", { count: missingItems.length }));
          }}
        >
          {t("windows.viewer.materialCoverage.copyMissing")}
        </RhineButton>
      }
    >
      <div className="flex-1 min-h-0 flex flex-col p-3 gap-2.5 text-[12px]">
        {loading ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            {t("windows.viewer.materialCoverage.loading")}
          </div>
        ) : error ? (
          <div className="flex-1 flex items-center justify-center text-[var(--accent-red)]">{error}</div>
        ) : !data ? (
          <div className="flex-1 flex items-center justify-center text-[var(--text-secondary)]">
            {t("windows.viewer.materialCoverage.noData")}
          </div>
        ) : (
          <>
            <div className="p-2.5 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[var(--text-secondary)] truncate">
                  {data.plans_summary || t("windows.viewer.materialCoverage.plansFallback")}
                </span>
                <span
                  className={`font-mono font-semibold shrink-0 ${
                    pct >= 100
                      ? "text-[var(--accent-green)]"
                      : pct >= 60
                      ? "text-[var(--accent-yellow)]"
                      : "text-[var(--accent-red)]"
                  }`}
                >
                  {pct.toFixed(1)}%
                </span>
              </div>
              <div className="h-2 bg-[var(--bg-dark)] border border-[var(--border)]/60 rounded-[1px] overflow-hidden">
                <div
                  className={`h-full ${
                    pct >= 100
                      ? "bg-[var(--accent-green)]"
                      : pct >= 60
                      ? "bg-[var(--accent-yellow)]"
                      : "bg-[var(--accent-red)]"
                  }`}
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>

            <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
              {items.length === 0 ? (
                <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                  {t("windows.viewer.materialCoverage.empty")}
                </div>
              ) : (
                <table className="w-full text-left border-collapse">
                  <thead className="sticky top-0 bg-[var(--bg-surface-light)] text-[11px] text-[var(--text-secondary)] border-b border-[var(--border)]">
                    <tr>
                      <th className="px-2.5 py-1.5">{t("windows.viewer.materialCoverage.columnRaw")}</th>
                      <th className="px-2.5 py-1.5 text-right w-28">{t("windows.common.column.need")}</th>
                      <th className="px-2.5 py-1.5 text-right w-28">{t("windows.common.column.existing")}</th>
                      <th className="px-2.5 py-1.5 text-right w-28">{t("windows.common.column.missing")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]/40">
                    {topPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={4} style={{ height: topPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                    {indices.map((idx) => {
                      const it = items[idx];
                      const nm = it.name || `#${it.type_id}`;
                      const missing = Number(it.missing ?? 0);
                      return (
                        <tr key={it.type_id ?? idx} className="hover:bg-[var(--row-hover-bg)]">
                          <td className="px-2.5 py-1.5 cursor-pointer" onDoubleClick={() => void copyText(nm)}>
                            <div className="flex items-center gap-2 min-w-0">
                              {it.type_id ? <ItemIcon typeId={it.type_id} size={18} /> : null}
                              <span className="truncate text-[var(--text-bright)]">{nm}</span>
                            </div>
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono cursor-pointer"
                            onDoubleClick={() => void copyText(String(it.need ?? 0))}
                          >
                            {fmtNum(it.need)}
                          </td>
                          <td
                            className="px-2.5 py-1.5 text-right font-mono text-[var(--accent-green)] cursor-pointer"
                            onDoubleClick={() => void copyText(String(it.owned ?? 0))}
                          >
                            {fmtNum(it.owned)}
                          </td>
                          <td
                            className={`px-2.5 py-1.5 text-right font-mono cursor-pointer ${
                              missing > 0 ? "text-[var(--accent-red)] font-semibold" : "text-[var(--text-secondary)]"
                            }`}
                            onDoubleClick={() => void copyText(missing > 0 ? String(missing) : "")}
                          >
                            {missing > 0 ? fmtNum(missing) : t("windows.common.covered")}
                          </td>
                        </tr>
                      );
                    })}
                    {bottomPad > 0 && (
                      <tr aria-hidden="true">
                        <td colSpan={4} style={{ height: bottomPad, padding: 0, border: 0 }} />
                      </tr>
                    )}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>
    </StandaloneToolWindowShell>
  );
};
