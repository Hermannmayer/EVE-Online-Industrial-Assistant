/**
 * 人物设置对话框：3 Tab（技能 / 增效体 / 市场费率）与角色增删改。
 */

import React from "react";
import { RhineDialog } from "../../ui/RhineDialog";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { RhineIcon } from "../../ui/RhineIcon";
import { DEFAULT_SLOT_TITLES } from "./charSchema";
import { useCharSettings } from "./useCharSettings";

export const CharSettingsDialog: React.FC = () => {
  const {
    open,
    closeDialog,
    schema,
    schemaError,
    names,
    selected,
    setSelected,
    nameDraft,
    setNameDraft,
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
    commitRename,
    confirmAddCharacter,
    executeDeleteCharacter,
    runEsiImport,
    setSkillLevel,
    setImplantSlot,
    setHubStanding,
    saveAll,
  } = useCharSettings();

  return (
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title="人物设置"
      subtitle="CHARACTER CONFIGURATION"
      width={840}
      height={600}
      error={error || schemaError}
      footer={
        <>
          <RhineButton onClick={closeDialog}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving} onClick={() => void saveAll()}>
            {saving ? "保存中…" : "保存"}
          </RhineButton>
        </>
      }
    >
      <div className="flex flex-col h-full gap-3" style={{ fontSize: "var(--fs-base)" }}>
        {/* 顶部角色栏 */}
        <div className="shrink-0 p-2.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--text-primary)]">当前人物:</span>
            <select
              value={selected}
              onChange={(e) => {
                const next = e.target.value;
                setSelected(next);
                setNameDraft(next);
                setConfirmDelete(false);
                setCatIndex(0);
              }}
              className="w-[155px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            >
              {names.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
            <input
              value={nameDraft}
              onChange={(e) => setNameDraft(e.target.value)}
              onBlur={commitRename}
              onKeyDown={(e) => e.key === "Enter" && commitRename()}
              placeholder="角色名"
              className="w-[160px] bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1 outline-none focus:border-[var(--primary)]"
            />
            <RhineButton size="compact" onClick={() => setAddingChar((v) => !v)}>
              + 添加
            </RhineButton>
            <RhineButton
              size="compact"
              disabled={esiBusy}
              title="打开浏览器完成 EVE SSO 授权，支持一账号多角色逐个导入"
              onClick={() => void runEsiImport(true)}
            >
              {esiBusy ? "授权中…" : "+ 从 ESI"}
            </RhineButton>
            <RhineButton
              size="compact"
              variant="danger"
              disabled={!canDelete}
              title={canDelete ? "删除当前角色" : "至少需保留 1 个角色"}
              onClick={() => setConfirmDelete((v) => !v)}
            >
              删除
            </RhineButton>
          </div>

          {addingChar && (
            <div className="flex items-center gap-2 pt-1 border-t border-[var(--border)]/60">
              <RhineInput
                label="新角色名"
                value={newCharName}
                onChange={(e) => setNewCharName(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && confirmAddCharacter()}
                placeholder="输入角色名..."
                className="w-48"
              />
              <RhineButton size="compact" variant="primary" onClick={confirmAddCharacter}>
                确认添加
              </RhineButton>
              <RhineButton size="compact" onClick={() => { setAddingChar(false); setNewCharName(""); }}>
                取消
              </RhineButton>
            </div>
          )}

          {confirmDelete && canDelete && (
            <div
              className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-[2px] bg-[var(--accent-orange)]/10 border border-[var(--accent-orange)]"
              style={{ fontSize: "var(--fs-sm)" }}
            >
              <span className="text-[var(--accent-orange)]">确认删除角色「{selected}」及其全部技能/增效体/声望配置？</span>
              <div className="flex items-center gap-1.5 shrink-0">
                <RhineButton size="compact" variant="danger" onClick={executeDeleteCharacter}>
                  确认删除
                </RhineButton>
                <RhineButton size="compact" onClick={() => setConfirmDelete(false)}>
                  取消
                </RhineButton>
              </div>
            </div>
          )}
        </div>

        {/* 3 Tab 标签栏 */}
        <div className="shrink-0 flex items-center gap-1 border-b border-[var(--border)]">
          {["技能", "增效体", "市场费率"].map((label, idx) => {
            const active = tab === idx;
            return (
              <button
                key={label}
                type="button"
                onClick={() => setTab(idx as 0 | 1 | 2)}
                className={`px-3.5 py-1.5 border-b-2 transition-colors cursor-pointer ${
                  active
                    ? "border-[var(--primary)] text-[var(--text-bright)] font-semibold"
                    : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
                style={{ fontSize: "var(--fs-base)" }}
              >
                {label}
              </button>
            );
          })}
        </div>

        {/* Tab 正文 */}
        <div className="flex-1 min-h-0">
          {!currentChar ? (
            <div className="h-full flex items-center justify-center text-[var(--text-secondary)]">
              请选择或添加一个角色进行配置
            </div>
          ) : tab === 0 ? (
            /* Tab 1: 技能（左分类 + 右滑杆） */
            <div className="flex h-full gap-2.5 min-h-0">
              <div className="w-[172px] shrink-0 p-1.5 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] flex flex-col gap-1 min-h-0">
                <div className="px-1 font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-base)" }}>
                  技能分类
                </div>
                {allSkillsZero && (
                  <div
                    className="px-1.5 py-1 rounded-[2px] bg-[var(--accent-orange)]/10 text-[var(--accent-orange)] leading-snug"
                    style={{ fontSize: "var(--fs-xs)" }}
                  >
                    所有技能均为 0 级：制造/科研时长会偏长、利润偏低，请在右侧填写或同步 ESI。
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
                      正在加载技能分类…
                    </div>
                  )}
                </div>
              </div>

              <div className="flex-1 p-3 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] flex flex-col gap-2 min-h-0">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="font-bold text-[var(--primary)]" style={{ fontSize: "var(--fs-md)" }}>
                    {activeCategory?.name || "选择左侧分类"}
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
                      title="已有绑定则静默刷新当前角色技能与增效体，否则弹出浏览器授权"
                      onClick={() => void runEsiImport(false)}
                    >
                      {esiBusy ? "同步中…" : "从 ESI 刷新技能"}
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
                增效体插槽
              </div>
              <div className="text-[var(--text-secondary)]">
                选择植入的工业增效体（最多 3 个），每个提供不同的生产/贸易加成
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
                    <select
                      value={selectedTid ?? ""}
                      onChange={(e) => setImplantSlot(slotIdx, e.target.value ? Number(e.target.value) : null)}
                      className="w-full bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1.5"
                    >
                      <option value="">-- 无 --</option>
                      {schema.implants.map((imp) => (
                        <option key={imp.type_id} value={imp.type_id}>
                          {imp.bonus_desc ? `${imp.zh_name} (${imp.bonus_desc})` : imp.zh_name}
                        </option>
                      ))}
                    </select>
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
                市场费率配置
              </div>
              <div className="text-[var(--text-secondary)]">
                为每个交易中心设置派系声望和军团声望，自动计算经纪人费率和销售税率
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
                        {marketResults[hub.key] || "费率将在后端 calc-market 就绪后实时显示"}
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
