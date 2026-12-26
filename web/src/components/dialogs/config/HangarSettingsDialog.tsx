/**
 * 机库设置对话框：双 Tab（机库配置 / 默认机库）与两步删除确认。
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton } from "../../ui/RhineControls";
import {
  DEFAULT_HANGAR_ROWS,
  FACILITY_OPTIONS,
  formatRigLabel,
  getBaseBonusText,
} from "./hangarSchema";
import { SystemSearchDialog } from "./SystemSearchDialog";
import { useHangarSettings } from "./useHangarSettings";

export const HangarSettingsDialog: React.FC = () => {
  const { t } = useTranslation();
  const {
    open,
    closeDialog,
    tab,
    setTab,
    hangars,
    drafts,
    dirtyIds,
    selectedId,
    setSelectedId,
    defaults,
    setDefaults,
    defaultsDirty,
    setDefaultsDirty,
    inlineMode,
    setInlineMode,
    inlineName,
    setInlineName,
    sysPickerOpen,
    setSysPickerOpen,
    rigCatalogs,
    deleteTarget,
    setDeleteTarget,
    saving,
    error,
    currentDraft,
    rigGroups,
    summaryText,
    patchDraft,
    toggleRig,
    handleInlineSubmit,
    requestDelete,
    confirmDelete,
    saveAll,
    otherHangars,
  } = useHangarSettings();

  return (
    <>
      <RhineDialog
        open={open}
        onOpenChange={(v) => !v && closeDialog()}
        title={t("dialogs.config.hangarSettings.title")}
        subtitle="HANGAR & FACILITY CONFIG"
        width={860}
        height={620}
        error={error}
        footer={
          <>
            <RhineButton onClick={closeDialog}>{t("dialogs.config.hangarSettings.cancel")}</RhineButton>
            <RhineButton variant="primary" disabled={saving} onClick={() => void saveAll()}>
              {saving ? t("dialogs.config.hangarSettings.saving") : t("dialogs.config.hangarSettings.save")}
            </RhineButton>
          </>
        }
      >
        <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
          {/* 双 Tab 标签栏 */}
          <div className="shrink-0 flex items-center gap-1 border-b border-[var(--border)]">
            {[
              { key: "hangars", label: t("dialogs.config.hangarSettings.tabs.hangars") },
              { key: "defaults", label: t("dialogs.config.hangarSettings.tabs.defaults") },
            ].map(({ key, label }, idx) => {
              const active = tab === idx;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setTab(idx as 0 | 1)}
                  className={`px-3.5 py-1.5 border-b-2 transition-colors cursor-pointer ${
                    active
                      ? "border-[var(--primary)] text-[var(--text-bright)] font-semibold"
                      : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </div>

          {/* Tab 正文 */}
          <div className="flex-1 min-h-0">
            {tab === 0 ? (
              <div className="flex h-full gap-3 min-h-0">
                {/* 左侧：增删改 + 列表 */}
                <div className="w-[260px] shrink-0 flex flex-col gap-2 min-h-0">
                  <div className="flex flex-wrap gap-1">
                    <RhineButton
                      size="compact"
                      onClick={() => {
                        setInlineMode("new");
                        setInlineName("");
                      }}
                    >
                      {t("dialogs.config.hangarSettings.newHangar")}
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      disabled={selectedId === null}
                      onClick={() => {
                        if (!currentDraft) return;
                        setInlineMode("rename");
                        setInlineName(currentDraft.name);
                      }}
                    >
                      {t("dialogs.config.hangarSettings.rename")}
                    </RhineButton>
                    <RhineButton
                      size="compact"
                      variant="danger"
                      disabled={selectedId === null}
                      onClick={() => void requestDelete()}
                    >
                      {t("dialogs.config.hangarSettings.delete")}
                    </RhineButton>
                  </div>

                  {inlineMode && (
                    <div className="p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--primary)]/50 space-y-1.5">
                      <input
                        value={inlineName}
                        onChange={(e) => setInlineName(e.target.value)}
                        onKeyDown={(e) => e.key === "Enter" && void handleInlineSubmit()}
                        placeholder={
                          inlineMode === "new"
                            ? t("dialogs.config.hangarSettings.newHangarPlaceholder")
                            : t("dialogs.config.hangarSettings.newNamePlaceholder")
                        }
                        className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
                      />
                      <div className="flex justify-end gap-1">
                        <RhineButton size="compact" onClick={() => setInlineMode(null)}>
                          {t("dialogs.config.hangarSettings.cancel")}
                        </RhineButton>
                        <RhineButton size="compact" variant="primary" onClick={() => void handleInlineSubmit()}>
                          {t("dialogs.config.hangarSettings.confirm")}
                        </RhineButton>
                      </div>
                    </div>
                  )}

                  <div className="flex-1 min-h-0 overflow-auto rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)]">
                    {hangars.length === 0 ? (
                      <div className="p-4 text-center text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                        {t("dialogs.config.hangarSettings.noHangars")}
                      </div>
                    ) : (
                      hangars.map((h) => {
                        const d = drafts[h.id];
                        const active = h.id === selectedId;
                        const label = d?.system_name ? `${d.name} (${d.system_name})` : d?.name || h.name;
                        return (
                          <button
                            key={h.id}
                            type="button"
                            onClick={() => {
                              setSelectedId(h.id);
                              setDeleteTarget(null);
                            }}
                            className={`w-full text-left px-2.5 h-8 truncate cursor-pointer border-b border-[var(--border)]/30 transition-colors ${
                              active
                                ? "bg-[var(--bg-surface-light)] text-[var(--text-bright)] font-medium"
                                : "text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                            }`}
                          >
                            {dirtyIds.has(h.id) ? `• ${label}` : label}
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>

                {/* 右侧：当前机库编辑区 */}
                <div className="flex-1 min-h-0 overflow-auto pr-1 space-y-2.5" key={selectedId ?? "empty"}>
                  {!currentDraft || selectedId === null ? (
                    <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
                      {t("dialogs.config.hangarSettings.emptyDetail", {
                        action: t("dialogs.config.hangarSettings.newHangar"),
                      })}
                    </div>
                  ) : (
                    <>
                      {/* 所在星系 */}
                      <div className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
                        <div className="font-semibold text-[var(--text-bright)]">
                          {t("dialogs.config.hangarSettings.solarSystemTitle")}
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="flex-1 truncate text-[var(--text-primary)]">
                            {currentDraft.system_name || t("dialogs.config.hangarSettings.systemNotSet")}
                          </span>
                          <RhineButton size="compact" onClick={() => setSysPickerOpen(true)}>
                            {t("dialogs.config.hangarSettings.selectSystem")}
                          </RhineButton>
                          <RhineButton
                            size="compact"
                            disabled={!currentDraft.system_id}
                            onClick={() => patchDraft(selectedId, { system_id: null, system_name: "" })}
                          >
                            {t("dialogs.config.hangarSettings.clear")}
                          </RhineButton>
                        </div>
                      </div>

                      {/* 设施类型 */}
                      <div className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
                        <div className="font-semibold text-[var(--text-bright)]">
                          {t("dialogs.config.hangarSettings.facilityTitle")}
                        </div>
                        <div className="grid grid-cols-[72px_1fr] gap-2 items-center">
                          <span className="text-right text-[var(--text-secondary)]">
                            {t("dialogs.config.hangarSettings.facilityLabel")}
                          </span>
                          <select
                            value={currentDraft.facility_type}
                            onChange={(e) => patchDraft(selectedId, { facility_type: e.target.value, rigs: [] })}
                            className="w-[240px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                          >
                            {FACILITY_OPTIONS.map((f) => (
                              <option key={f.value} value={f.value}>
                                {f.label}
                              </option>
                            ))}
                          </select>
                          <span className="text-right text-[var(--text-secondary)]">
                            {t("dialogs.config.hangarSettings.baseBonusLabel")}
                          </span>
                          <span className="text-[var(--text-secondary)]">
                            {getBaseBonusText(currentDraft.facility_type)}
                          </span>
                        </div>
                      </div>

                      {/* 设施税（百分数单位，0.25 表示 0.25%） */}
                      <div className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
                        <div className="font-semibold text-[var(--text-bright)]">
                          {t("dialogs.config.hangarSettings.facilityTax")}
                        </div>
                        <div className="flex flex-wrap items-center gap-2.5">
                          <input
                            type="number"
                            min={0}
                            max={100}
                            step={0.05}
                            disabled={currentDraft.tax_follow_default}
                            value={currentDraft.tax_value}
                            onChange={(e) => patchDraft(selectedId, { tax_value: Number(e.target.value) })}
                            className="w-[120px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 tabular-nums disabled:opacity-45 outline-none focus:border-[var(--primary)]"
                          />
                          <span className="text-[var(--text-secondary)]">%</span>
                          <label className="flex items-center gap-1.5 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={currentDraft.tax_follow_default}
                              onChange={(e) => patchDraft(selectedId, { tax_follow_default: e.target.checked })}
                              className="accent-[var(--primary)]"
                            />
                            {t("dialogs.config.hangarSettings.followDefaultTax")}
                          </label>
                        </div>
                      </div>

                      {/* 结构改装件 */}
                      <div className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
                        <div className="font-semibold text-[var(--text-bright)]">
                          {t("dialogs.config.hangarSettings.rigsTitle")}
                        </div>
                        {currentDraft.facility_type === "npc" ? (
                          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                            {t("dialogs.config.hangarSettings.npcNoRigs")}
                          </div>
                        ) : rigGroups.length === 0 ? (
                          <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-sm)" }}>
                            {t("dialogs.config.hangarSettings.noRigCatalog")}
                          </div>
                        ) : (
                          <div className="space-y-2">
                            {rigGroups.map((group) => (
                              <div
                                key={group.key}
                                className="p-2 rounded-[2px] bg-[var(--bg-dark)]/50 border border-[var(--border)]/70 space-y-1"
                              >
                                <div className="font-medium text-[var(--primary)]" style={{ fontSize: "var(--fs-sm)" }}>
                                  {group.label}
                                </div>
                                {group.items.map((item) => {
                                  const checked = currentDraft.rigs.includes(item.type_id);
                                  return (
                                    <label
                                      key={item.type_id}
                                      className="flex items-start gap-1.5 cursor-pointer"
                                      style={{ fontSize: "var(--fs-sm)" }}
                                    >
                                      <input
                                        type="checkbox"
                                        checked={checked}
                                        onChange={(e) =>
                                          toggleRig(
                                            selectedId,
                                            item,
                                            e.target.checked,
                                            rigCatalogs[currentDraft.facility_type] || []
                                          )
                                        }
                                        className="mt-0.5 accent-[var(--primary)]"
                                      />
                                      <span className="text-[var(--text-primary)]">{formatRigLabel(item)}</span>
                                    </label>
                                  );
                                })}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      {/* 实时加成汇总 */}
                      <div className="text-[var(--text-secondary)] px-1" style={{ fontSize: "var(--fs-sm)" }}>
                        {summaryText}
                      </div>
                    </>
                  )}
                </div>
              </div>
            ) : (
              /* Tab 2: 4 类默认机库 */
              <div className="p-4 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-3">
                <div className="font-semibold text-[var(--text-bright)]">
                  {t("dialogs.config.hangarSettings.defaultsTitle")}
                </div>
                <div className="space-y-2.5 max-w-[460px]">
                  {DEFAULT_HANGAR_ROWS.map((row) => (
                    <div key={row.key} className="grid grid-cols-[140px_1fr] gap-3 items-center">
                      <span className="text-right text-[var(--text-primary)]">{row.label}:</span>
                      <select
                        value={defaults[row.key]}
                        onChange={(e) => {
                          setDefaults((prev) => ({
                            ...prev,
                            [row.key]: e.target.value ? Number(e.target.value) : "",
                          }));
                          setDefaultsDirty(true);
                        }}
                        className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                      >
                        <option value="">{t("dialogs.config.hangarSettings.notSpecified")}</option>
                        {hangars.map((h) => (
                          <option key={h.id} value={h.id}>
                            {h.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* 删除确认条（两步确认） */}
          {deleteTarget && (
            <div className="shrink-0 p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--accent-orange)] space-y-2">
              <div className="font-semibold text-[var(--accent-orange)]">
                {deleteTarget.references.length > 0
                  ? t("dialogs.config.hangarSettings.deleteReferencedTitle", { name: deleteTarget.name })
                  : t("dialogs.config.hangarSettings.deleteConfirmTitle", { name: deleteTarget.name })}
              </div>
              {deleteTarget.references.length > 0 && (
                <>
                  <ul className="pl-5 space-y-0.5 text-[var(--text-primary)]" style={{ fontSize: "var(--fs-sm)" }}>
                    {deleteTarget.references.map((ref, i) => (
                      <li key={i}>• {ref}</li>
                    ))}
                  </ul>
                  <div className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                    {t("dialogs.config.hangarSettings.deleteReferencedWarning")}
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="shrink-0 text-[var(--text-primary)]">
                      {t("dialogs.config.hangarSettings.repointLabel")}
                    </span>
                    <select
                      value={deleteTarget.repointTo}
                      onChange={(e) =>
                        setDeleteTarget((prev) =>
                          prev ? { ...prev, repointTo: e.target.value ? Number(e.target.value) : "" } : null
                        )
                      }
                      className="flex-1 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
                    >
                      <option value="">{t("dialogs.config.hangarSettings.repointNone")}</option>
                      {otherHangars.map((h) => (
                        <option key={h.id} value={h.id}>
                          {h.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </>
              )}
              <div className="flex justify-end gap-2">
                <RhineButton size="compact" variant="danger" onClick={() => void confirmDelete()}>
                  {t("dialogs.config.hangarSettings.delete")}
                </RhineButton>
                <RhineButton size="compact" onClick={() => setDeleteTarget(null)}>
                  {t("dialogs.config.hangarSettings.cancelDelete")}
                </RhineButton>
              </div>
            </div>
          )}
        </div>
      </RhineDialog>

      <SystemSearchDialog
        open={sysPickerOpen}
        onOpenChange={setSysPickerOpen}
        onSelect={(sys) => {
          if (selectedId === null) return;
          const display = sys.zh_name || sys.name || String(sys.solar_system_id);
          patchDraft(selectedId, { system_id: sys.solar_system_id, system_name: display });
        }}
      />
    </>
  );

};
