/**
 * Virtualized row rendering component for CourierTabPane (zero hardcoded CJK).
 */

import React from "react";
import type { Virtualizer } from "@tanstack/react-virtual";
import { useTranslation } from "react-i18next";
import { fmtNum } from "../../../lib/api";
import { RhineBadge } from "../../../components/ui/RhineControls";
import type { CourierContractRow, NearbyAddition } from "./courierTypesAndPrefs";

export interface CourierContractListProps {
  rows: CourierContractRow[];
  tableGrid: string;
  hasDest: boolean;
  loading: boolean;
  scrollRef: React.RefObject<HTMLDivElement | null>;
  virtualizer: Virtualizer<HTMLDivElement, Element>;
  selectedIds: number[];
  anchorContractId: number | null;
  nearbyMap: Map<number, NearbyAddition>;
  onToggleSelect: (id: number) => void;
  onAddNearbyToPlan: (id: number) => void;
  onEnterAnchorMode: (id: number) => void;
}

export const CourierContractList: React.FC<CourierContractListProps> = ({
  rows,
  tableGrid,
  hasDest,
  loading,
  scrollRef,
  virtualizer,
  selectedIds,
  anchorContractId,
  nearbyMap,
  onToggleSelect,
  onAddNearbyToPlan,
  onEnterAnchorMode,
}) => {
  const { t } = useTranslation();

  return (
    <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
      {rows.length === 0 ? (
        <div className="p-8 text-center text-[12px] text-[var(--text-secondary)]">
          {loading ? t("contract.courierList.loading") : t("contract.courierList.empty")}
        </div>
      ) : (
        <div style={{ height: `${virtualizer.getTotalSize()}px`, position: "relative", width: "100%" }}>
          {virtualizer.getVirtualItems().map((vi) => {
            const row = rows[vi.index]!;
            const checked = selectedIds.includes(row.contract_id);
            const privateBlocked = row.risk_flags.includes("structure_private_403");
            const isAnchor = anchorContractId === row.contract_id;
            const nearby = nearbyMap.get(row.contract_id);
            const shortcutSaved = row.shortcut_saved_jumps ?? 0;
            const detour = row.detour_jumps;

            return (
              <div
                key={row.contract_id}
                style={{
                  position: "absolute",
                  top: 0,
                  left: 0,
                  width: "100%",
                  height: `${vi.size}px`,
                  transform: `translateY(${vi.start}px)`,
                }}
                className={`${tableGrid} items-center px-2 text-[11px] border-b border-[var(--border)]/35 tabular-nums ${
                  isAnchor
                    ? "bg-[var(--accent-cyan)]/15"
                    : nearby
                      ? "bg-[var(--accent-green)]/10"
                      : checked
                        ? "bg-[var(--row-selected-bg)]"
                        : "hover:bg-[var(--row-hover-bg)]"
                }`}
              >
                <div className="text-center">
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={privateBlocked}
                    onChange={() => onToggleSelect(row.contract_id)}
                    className="cursor-pointer accent-[var(--primary)]"
                  />
                </div>
                <div className="min-w-0 pr-1.5">
                  <div className="truncate font-medium">
                    {row.start_is_structure && (
                      <RhineBadge tone={privateBlocked ? "red" : "yellow"}>
                        {t("contract.courierList.structure")}
                      </RhineBadge>
                    )}{" "}
                    {row.start_name}
                  </div>
                  <div className="text-[10px] text-[var(--text-secondary)] truncate flex items-center gap-1">
                    <span>
                      {row.start_system_name} ({row.start_security.toFixed(1)})
                    </span>
                    {nearby && (
                      <span className="text-[var(--accent-green)] font-semibold">
                        {t("contract.courierList.nearbyDelta", {
                          extra: nearby.extra_jumps,
                          ipj: fmtNum(nearby.marginal_isk_per_jump, 0),
                        })}
                      </span>
                    )}
                  </div>
                </div>
                <div className="min-w-0 pr-1.5">
                  <div className="truncate font-medium">
                    {row.end_is_structure && (
                      <RhineBadge tone={privateBlocked ? "red" : "yellow"}>
                        {t("contract.courierList.structure")}
                      </RhineBadge>
                    )}{" "}
                    {row.end_name}
                  </div>
                  <div className="text-[10px] text-[var(--text-secondary)] truncate">
                    {row.end_system_name} ({row.end_security.toFixed(1)})
                  </div>
                </div>
                <div className="text-right text-[var(--text-secondary)]">
                  {row.approach_jumps ?? "—"}
                </div>
                {hasDest && (
                  <div className="text-right">
                    {detour === 0 ? (
                      <RhineBadge tone="green">{t("contract.courierList.alongRoute")}</RhineBadge>
                    ) : typeof detour === "number" ? (
                      <span className="text-[var(--text-secondary)]">
                        {t("contract.courierList.detourJumps", { count: detour })}
                      </span>
                    ) : (
                      <span className="text-[var(--text-secondary)]">—</span>
                    )}
                  </div>
                )}
                <div className="text-right">{fmtNum(row.volume, 0)}</div>
                <div className="text-right">{fmtNum(row.collateral / 1_000_000, 1)}M</div>
                <div className="text-right text-[var(--accent-green)] font-semibold">
                  {fmtNum(row.reward / 1_000_000, 2)}M
                </div>
                <div className="text-right">
                  <span>{row.jumps ?? "—"}</span>
                  {shortcutSaved > 0 && (
                    <span className="text-[var(--accent-green)] text-[10px] ml-0.5">
                      -{shortcutSaved}
                    </span>
                  )}
                  {(row.high_risk_systems.length > 0 || (row.lowsec_systems?.length ?? 0) > 0) && (
                    <span
                      className="text-[var(--accent-yellow)] ml-0.5"
                      title={t("contract.courierList.riskTooltip")}
                    >
                      ⚠
                    </span>
                  )}
                </div>
                <div className="text-right font-semibold text-[var(--accent-cyan)]">
                  {fmtNum(row.isk_per_jump, 0)}
                </div>
                <div className="text-center">
                  {nearby ? (
                    selectedIds.includes(row.contract_id) ? (
                      <span className="text-[10px] text-[var(--accent-green)]">
                        {t("contract.courierx.added")}
                      </span>
                    ) : (
                      <button
                        type="button"
                        disabled={privateBlocked}
                        onClick={() => onAddNearbyToPlan(row.contract_id)}
                        className="text-[10px] px-1.5 py-0.5 rounded-[2px] bg-[var(--accent-green)]/20 border border-[var(--accent-green)]/60 text-[var(--accent-green)] hover:bg-[var(--accent-green)]/30 cursor-pointer disabled:opacity-40"
                      >
                        {t("contract.courierList.addNearby")}
                      </button>
                    )
                  ) : (
                    <button
                      type="button"
                      disabled={privateBlocked}
                      onClick={() => onEnterAnchorMode(row.contract_id)}
                      className="text-[10px] px-1.5 py-0.5 rounded-[2px] border border-[var(--border)] hover:border-[var(--accent-cyan)] hover:text-[var(--accent-cyan)] cursor-pointer disabled:opacity-40"
                    >
                      {t("contract.courierList.findNearby")}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
