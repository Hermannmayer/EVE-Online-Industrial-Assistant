/**
 * 人物设置对话框：4 Tab（技能 / 增效体 / 市场费率 / ESI 授权管理）与角色增删改。
 */

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { isImeEnter } from "../../../lib/ime";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput, RhineSelect, RhineTabs } from "../../ui/RhineControls";
import { RhineIcon } from "../../ui/RhineIcon";
import { DEFAULT_SLOT_TITLES } from "./charSchema";
import { EsiAuthTab } from "./EsiAuthTab";
import { useCharSettings } from "./useCharSettings";

interface CharSkillQueueItem {
  character_id?: number;
  character_name?: string;
  char_id?: number;
  char_name?: string;
  training: boolean;
  skill_name: string;
  finished_level: number;
  finish_date?: string;
  progress_pct?: number;
  remaining_text?: string;
  queue_count?: number;
}

interface CharSkillQueueResp {
  ok: boolean;
  items: CharSkillQueueItem[];
}

export const CharSettingsDialog: React.FC = () => {
  const { t } = useTranslation();
  const {
    open,
    closeDialog,
    schema,
    schemaError,
    names,
    selected,
    setSelected,
    esiMeta,
    orphanNames,
    orphanCounts,
    renamingChar,
    setRenamingChar,
    renameDraft,
    setRenameDraft,
    renameBusy,
    addingChar,
    setAddingChar,
    newCharName,
    setNewCharName,
    confirmDelete,
    setConfirmDelete,
    tab,
    setTab,
    catIndex,
    setCatIndex,
    marketResults,
    saving,
    esiBusy,
    esiStatus,
    error,
    currentChar,
    currentSkills,
    currentMarket,
    currentImplants,
    allSkillsZero,
    activeCategory,
    canDelete,
    confirmRename,
    adoptOrphan,
    confirmAddCharacter,
    executeDeleteCharacter,
    runEsiImport,
    setSkillLevel,
    setImplantSlot,
    setHubStanding,
    reloadCharacters,
    saveAll,
  } = useCharSettings();

  const [skillQueues, setSkillQueues] = useState<CharSkillQueueItem[]>([]);
  useEffect(() => {
    const applyPendingTab = () => {
      try {
        const pending = sessionStorage.getItem("pending_char_settings_tab");
        if (pending === "esi") {
          sessionStorage.removeItem("pending_char_settings_tab");
          setTab("esi");
        }
      } catch {
        // ignore
      }
    };
    if (open) applyPendingTab();
    window.addEventListener("eve:open-esi-auth", applyPendingTab);
    return () => window.removeEventListener("eve:open-esi-auth", applyPendingTab);
  }, [open, setTab]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    apiGet<CharSkillQueueResp>("/api/system/characters/skillqueue")
      .then((res) => {
        if (!cancelled && res && res.ok !== false) {
          setSkillQueues(res.items || []);
        }
      })
      .catch(() => {
        if (!cancelled) setSkillQueues([]);
      });
    return () => {
      cancelled = true;
    };
  }, [open]);

  const currentEsiName = selected ? esiMeta[selected]?.esi_name : undefined;
  const activeSkillQueue = skillQueues.find((q) => {
    const nm = q.character_name || q.char_name;
    return nm === selected || (currentEsiName && nm === currentEsiName);
  });

  return (
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title={t("dialogs.config.charSettings.title")}
      subtitle="CHARACTER CONFIGURATION"
      width={840}
      height={600}
      error={error || schemaError}
      footer={
        <>
          <RhineButton onClick={closeDialog}>
            {tab === "esi" ? t("dialogs.config.charSettings.close") : t("dialogs.config.charSettings.cancel")}
          </RhineButton>
          {tab !== "esi" && (
            <RhineButton variant="primary" disabled={saving} onClick={() => void saveAll()}>
              {saving ? t("dialogs.config.charSettings.saving") : t("dialogs.config.charSettings.save")}
            </RhineButton>
          )}
        </>
      }
    >
      <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
        {/* 顶部角色栏 */}
        <div className="shrink-0 p-2.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--text-primary)]">{t("dialogs.config.charSettings.currentCharacter")}</span>
            <RhineSelect
              value={selected}
              onChange={(next) => {
                setSelected(next);
                setRenamingChar(false);
                setRenameDraft("");
                setConfirmDelete(false);
                setCatIndex(0);
              }}
              options={names.map((n) => ({ value: n, label: n }))}
              className="w-[175px]"
            />
            {selected && esiMeta[selected]?.esi_name && (
              <span
                className="px-1.5 py-0.5 rounded-[2px] bg-[var(--accent-cyan)]/10 border border-[var(--accent-cyan)]/40 text-[var(--accent-cyan)]"
                style={{ fontSize: "var(--fs-xs)" }}
                title={t("dialogs.config.charSettings.esiOriginalNameTitle")}
              >
                {esiMeta[selected].esi_name === selected
                  ? t("dialogs.config.charSettings.esiBound")
                  : t("dialogs.config.charSettings.esiOriginalName", { name: esiMeta[selected].esi_name })}
              </span>
            )}
            <RhineButton
              size="compact"
              onClick={() => {
                setRenamingChar((v) => !v);
                setRenameDraft(selected);
                setAddingChar(false);
              }}
            >
              {t("dialogs.config.charSettings.rename")}
            </RhineButton>
            <RhineButton
              size="compact"
              onClick={() => {
                setAddingChar((v) => !v);
                setRenamingChar(false);
              }}
            >
              {t("dialogs.config.charSettings.addCharacter")}
            </RhineButton>
            <RhineButton
              size="compact"
              disabled={esiBusy}
              title={t("dialogs.config.charSettings.esiAuthTooltip")}
              onClick={() => void runEsiImport(true)}
            >
              {esiBusy ? t("dialogs.config.charSettings.authorizing") : t("dialogs.config.charSettings.esiImportButton")}
            </RhineButton>
            <RhineButton
              size="compact"
              variant="danger"
              disabled={!canDelete}
              title={
                canDelete
                  ? t("dialogs.config.charSettings.deleteCurrentTooltip")
                  : t("dialogs.config.charSettings.keepOneCharacterTooltip")
              }
              onClick={() => setConfirmDelete((v) => !v)}
            >
              {t("dialogs.config.charSettings.delete")}
            </RhineButton>
          </div>

          {renamingChar && selected && (
            <div className="flex flex-wrap items-center gap-2 pt-1.5 border-t border-[var(--border)]/60">
              <RhineInput
                label={t("dialogs.config.charSettings.newDisplayNameLabel")}
                value={renameDraft}
                onChange={(e) => setRenameDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (!isImeEnter(e) && e.key === "Enter") void confirmRename();
                }}
                placeholder={t("dialogs.config.charSettings.newDisplayNamePlaceholder")}
                className="w-52"
              />
              <span className="text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                {t("dialogs.config.charSettings.renameHint")}
              </span>
              <RhineButton size="compact" variant="primary" disabled={renameBusy} onClick={() => void confirmRename()}>
                {renameBusy ? t("dialogs.config.charSettings.renaming") : t("dialogs.config.charSettings.confirmRename")}
              </RhineButton>
              <RhineButton size="compact" onClick={() => { setRenamingChar(false); setRenameDraft(""); }}>
                {t("dialogs.config.charSettings.cancel")}
              </RhineButton>
            </div>
          )}

          {tab !== "esi" && orphanNames.length > 0 && (
            <div
              className="flex flex-col gap-1.5 px-2.5 py-2 rounded-[2px] bg-[var(--accent-orange)]/10 border border-[var(--accent-orange)]/60"
              style={{ fontSize: "var(--fs-xs)" }}
            >
              {orphanNames.map((oname) => (
                <div key={oname} className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[var(--accent-orange)]">
                    {t("dialogs.config.charSettings.orphanDetected", {
                      name: oname,
                      count: orphanCounts[oname] ?? 0,
                    })}
                  </span>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {selected && (
                      <RhineButton
                        size="compact"
                        variant="primary"
                        disabled={renameBusy}
                        onClick={() => void adoptOrphan(oname, selected)}
                      >
                        {t("dialogs.config.charSettings.adoptOrphanRename", { name: selected })}
                      </RhineButton>
                    )}
                    <RhineButton
                      size="compact"
                      disabled={renameBusy}
                      onClick={() => void adoptOrphan(oname)}
                    >
                      {t("dialogs.config.charSettings.adoptOrphanCreate")}
                    </RhineButton>
                  </div>
                </div>
              ))}
            </div>
          )}

          {addingChar && (
            <div className="flex items-center gap-2 pt-1 border-t border-[var(--border)]/60">
              <RhineInput
                label={t("dialogs.config.charSettings.newCharacterNameLabel")}
                value={newCharName}
                onChange={(e) => setNewCharName(e.target.value)}
                onKeyDown={(e) => {
                  if (!isImeEnter(e) && e.key === "Enter") confirmAddCharacter();
                }}
                placeholder={t("dialogs.config.charSettings.newCharacterNamePlaceholder")}
                className="w-48"
              />
              <RhineButton size="compact" variant="primary" onClick={confirmAddCharacter}>
                {t("dialogs.config.charSettings.confirmAdd")}
              </RhineButton>
              <RhineButton size="compact" onClick={() => { setAddingChar(false); setNewCharName(""); }}>
                {t("dialogs.config.charSettings.cancel")}
              </RhineButton>
            </div>
          )}

          {confirmDelete && canDelete && (
            <div
              className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] bg-[var(--accent-orange)]/10 border border-[var(--accent-orange)]"
              style={{ fontSize: "var(--fs-sm)" }}
            >
              <span className="text-[var(--accent-orange)]">
                {t("dialogs.config.charSettings.confirmDeleteMessage", { name: selected })}
              </span>
              <div className="flex items-center gap-1.5 shrink-0">
                <RhineButton size="compact" variant="danger" onClick={executeDeleteCharacter}>
                  {t("dialogs.config.charSettings.confirmDelete")}
                </RhineButton>
                <RhineButton size="compact" onClick={() => setConfirmDelete(false)}>
                  {t("dialogs.config.charSettings.cancel")}
                </RhineButton>
              </div>
            </div>
          )}

          {activeSkillQueue && (
            <div
              className={`flex flex-col gap-1 px-2.5 py-1.5 rounded-[2px] border ${
                activeSkillQueue.training
                  ? "bg-[var(--bg-surface-light)]/60 border-[var(--border)]"
                  : "bg-[var(--accent-red)]/10 border-[var(--accent-red)]/55"
              }`}
              style={{ fontSize: "var(--fs-xs)" }}
            >
              <div className="flex items-center justify-between gap-2">
                {activeSkillQueue.training ? (
                  <span className="text-[var(--text-bright)] truncate">
                    {t("dialogs.config.charSettings.skillQueueTraining")}<strong>{activeSkillQueue.skill_name}</strong> Lv.{activeSkillQueue.finished_level}
                    {typeof activeSkillQueue.queue_count === "number"
                      ? t("dialogs.config.charSettings.skillQueueCount", { count: activeSkillQueue.queue_count })
                      : ""}
                  </span>
                ) : (
                  <span className="text-[var(--accent-red)] font-semibold">
                    {t("dialogs.config.charSettings.skillQueueStopped")}
                  </span>
                )}
                {activeSkillQueue.training && (
                  <span className="text-[var(--text-secondary)] shrink-0 tabular-nums">
                    {t("dialogs.config.charSettings.skillQueueRemaining", {
                      remaining: activeSkillQueue.remaining_text || t("dialogs.config.charSettings.skillQueueCalculating"),
                      pct: Number(activeSkillQueue.progress_pct ?? 0).toFixed(1),
                    })}
                  </span>
                )}
              </div>
              {activeSkillQueue.training && (
                <div className="h-[5px] w-full bg-[var(--bg-hover)]/70 rounded-[1px] overflow-hidden">
                  <div
                    className="h-full bg-[var(--primary)] transition-all"
                    style={{
                      width: `${Math.max(0, Math.min(100, Number(activeSkillQueue.progress_pct ?? 0)))}%`,
                    }}
                  />
                </div>
              )}
            </div>
          )}
        </div>

        {/* 4 Tab 内嵌分段槽 */}
        <RhineTabs
          variant="segmented"
          value={String(tab)}
          onChange={(v) => setTab(v === "esi" ? "esi" : (Number(v) as 0 | 1 | 2))}
          items={[
            { key: "0", label: t("dialogs.config.charSettings.tabs.skills") },
            { key: "1", label: t("dialogs.config.charSettings.tabs.implants") },
            { key: "2", label: t("dialogs.config.charSettings.tabs.market") },
            { key: "esi", label: t("dialogs.config.charSettings.tabs.esi") },
          ]}
        />

        {/* Tab 正文 */}
        <div className="flex-1 min-h-0">
          {tab === "esi" ? (
            <EsiAuthTab
              selectedCharacterId={selected ? esiMeta[selected]?.esi_character_id : undefined}
              selectedCharacterName={selected ? (esiMeta[selected]?.esi_name || selected) : undefined}
              onAuthChanged={() => void reloadCharacters()}
            />
          ) : !currentChar ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              {t("dialogs.config.charSettings.selectOrAddCharacter")}
            </div>
          ) : tab === 0 ? (
            /* Tab 1: 技能（左分类 + 右滑杆） */
            <div className="flex h-full gap-2.5 min-h-0">
              <div className="w-[172px] shrink-0 p-1.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] flex flex-col gap-1 min-h-0">
                <div className="px-1 font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-base)" }}>
                  {t("dialogs.config.charSettings.skillCategories")}
                </div>
                {allSkillsZero && (
                  <div
                    className="px-1.5 py-1 rounded-[2px] bg-[var(--accent-orange)]/10 text-[var(--accent-orange)] leading-snug"
                    style={{ fontSize: "var(--fs-xs)" }}
                  >
                    {t("dialogs.config.charSettings.allSkillsZeroWarning")}
                  </div>
                )}
                <div className="flex-1 overflow-auto space-y-0.5 min-h-0">
                  {schema.categories.map((cat, idx) => {
                    const active = idx === catIndex;
                    return (
                      <button
                        key={cat.name}
                        type="button"
                        onClick={() => setCatIndex(idx)}
                        className={`w-full flex items-center gap-1.5 px-2 h-7 rounded-[2px] text-left cursor-pointer transition-colors ${
                          active
                            ? "bg-[var(--bg-surface-light)] text-[var(--text-bright)] font-medium"
                            : "text-[var(--text-primary)] hover:bg-[var(--bg-hover)]"
                        }`}
                        style={{ fontSize: "var(--fs-sm)" }}
                      >
                        <RhineIcon name={cat.icon} size={14} className="text-[var(--text-secondary)] shrink-0" />
                        <span className="truncate">{cat.name}</span>
                      </button>
                    );
                  })}
                  {schema.categories.length === 0 && (
                    <div className="p-2 text-[var(--text-secondary)]" style={{ fontSize: "var(--fs-xs)" }}>
                      {t("dialogs.config.charSettings.loadingSkillCategories")}
                    </div>
                  )}
                </div>
              </div>

              <div className="flex-1 p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] flex flex-col gap-2 min-h-0">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-md)" }}>
                    {activeCategory?.name || t("dialogs.config.charSettings.selectCategory")}
                  </div>
                  <div className="flex items-center gap-2">
                    {esiStatus && (
                      <span className="text-[var(--text-secondary)] truncate max-w-[260px]" style={{ fontSize: "var(--fs-xs)" }} title={esiStatus}>
                        {esiStatus}
                      </span>
                    )}
                    <RhineButton
                      size="compact"
                      disabled={esiBusy}
                      title={t("dialogs.config.charSettings.esiRefreshTooltip")}
                      onClick={() => void runEsiImport(false)}
                    >
                      {esiBusy ? t("dialogs.config.charSettings.syncing") : t("dialogs.config.charSettings.refreshSkillsFromEsi")}
                    </RhineButton>
                  </div>
                </div>
                <div className="flex-1 overflow-auto space-y-2 pr-1 min-h-0">
                  {(activeCategory?.skills || []).map((skillName) => {
                    const lv = Number(currentSkills[skillName] ?? 0);
                    return (
                      <div key={skillName} className="flex items-center gap-3">
                        <span className="w-[210px] shrink-0 truncate text-[var(--text-primary)]">{skillName}</span>
                        <input
                          type="range"
                          min={0}
                          max={5}
                          step={1}
                          value={lv}
                          onChange={(e) => setSkillLevel(skillName, Number(e.target.value))}
                          className="w-[140px] accent-[var(--primary)] cursor-pointer"
                        />
                        <span className="w-5 text-center font-bold text-[var(--primary)] tabular-nums">{lv}</span>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : tab === 1 ? (
            /* Tab 2: 增效体 */
            <div className="h-full overflow-auto space-y-3 pr-1">
              <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-lg)" }}>
                {t("dialogs.config.charSettings.implantSlots")}
              </div>
              <div className="text-[var(--text-secondary)]">
                {t("dialogs.config.charSettings.implantDescription")}
              </div>
              {[0, 1, 2].map((slotIdx) => {
                const selectedTid = currentImplants[slotIdx];
                const hit = schema.implants.find((imp) => imp.type_id === selectedTid);
                return (
                  <div
                    key={slotIdx}
                    className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2"
                  >
                    <div className="font-semibold text-[var(--text-bright)]">
                      {schema.slot_titles[slotIdx] || DEFAULT_SLOT_TITLES[slotIdx]}
                    </div>
                    <RhineSelect
                      value={selectedTid == null ? "" : String(selectedTid)}
                      onChange={(val) => setImplantSlot(slotIdx, val ? Number(val) : null)}
                      options={[
                        { value: "", label: t("dialogs.config.charSettings.noImplantOption") },
                        ...schema.implants.map((imp) => ({
                          value: String(imp.type_id),
                          label: imp.bonus_desc ? `${imp.zh_name} (${imp.bonus_desc})` : imp.zh_name,
                        })),
                      ]}
                      className="w-full"
                    />
                    {hit?.bonus_desc && (
                      <div className="text-[var(--accent-green)]" style={{ fontSize: "var(--fs-sm)" }}>
                        {hit.bonus_desc}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            /* Tab 3: 市场费率 */
            <div className="h-full overflow-auto space-y-3 pr-1">
              <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-lg)" }}>
                {t("dialogs.config.charSettings.marketFeeTitle")}
              </div>
              <div className="text-[var(--text-secondary)]">
                {t("dialogs.config.charSettings.marketFeeDescription")}
              </div>
              <div className="space-y-2.5">
                {schema.trade_hubs.map((hub) => {
                  const vals = currentMarket[hub.key] || { faction_standing: 5.0, corp_standing: 5.0 };
                  return (
                    <div
                      key={hub.key}
                      className="p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2"
                    >
                      <div className="font-semibold text-[var(--text-bright)]">{hub.name}</div>
                      <div className="grid grid-cols-[1fr_140px] gap-x-3 gap-y-2 items-center max-w-[480px]">
                        <span className="text-[var(--text-primary)]">{hub.faction_label}</span>
                        <input
                          type="number"
                          min={-10}
                          max={10}
                          step={0.1}
                          value={Number(vals.faction_standing ?? 5.0)}
                          onChange={(e) => setHubStanding(hub.key, "faction_standing", Number(e.target.value))}
                          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 tabular-nums outline-none focus:border-[var(--primary)]"
                        />
                        <span className="text-[var(--text-primary)]">{hub.corp_label}</span>
                        <input
                          type="number"
                          min={-10}
                          max={10}
                          step={0.1}
                          value={Number(vals.corp_standing ?? 5.0)}
                          onChange={(e) => setHubStanding(hub.key, "corp_standing", Number(e.target.value))}
                          className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 tabular-nums outline-none focus:border-[var(--primary)]"
                        />
                      </div>
                      <div className="text-[var(--accent-green)] tabular-nums" style={{ fontSize: "var(--fs-sm)" }}>
                        {marketResults[hub.key] || t("dialogs.config.charSettings.marketPending")}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>
    </RhineDialog>
  );

};
