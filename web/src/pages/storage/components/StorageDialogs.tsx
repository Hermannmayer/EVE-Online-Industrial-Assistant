/**
 * 仓库管理页弹窗触发区：导入审阅、批量成本、蓝图规划、清空确认、库存数量与蓝图参数编辑、研究分析。
 */

import React, { useEffect, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { RhineButton, RhineInput, RhineSelect } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { useTableVirtualizer } from "../../../components/table/useTableVirtualizer";
import {
  BatchCostPriceDialog,
  BlueprintPlanDialog,
  getHangarDisplayLabel,
  HangarPickDialog,
  ImportReviewDialog,
  WalletPurchaseImportDialog,
} from "../../../components/dialogs/StorageDialogs";
import { BlueprintImportReviewDialog } from "../../../components/dialogs/ExtendedDialogs";
import { EsiImportDialog } from "./EsiImportDialog";
import { fmtNum } from "../../../lib/api";
import {
  bpDisplayName,
  itemDisplayName,
  type StorageAiActions,
  type StorageDialogsActions,
  type StorageDialogsData,
} from "../types";

export interface StorageDialogsProps {
  data: StorageDialogsData;
  actions: StorageDialogsActions;
  ai: StorageAiActions;
}

export const StorageDialogs: React.FC<StorageDialogsProps> = ({ data, actions, ai }) => {
  const { t } = useTranslation();
  const {
    importOpen,
    importMode,
    setImportOpen,
    walletImportOpen,
    setWalletImportOpen,
    esiImportOpen,
    esiImportKind,
    setEsiImportOpen,
    coverageOpen,
    setCoverageOpen,
    bpImportOpen,
    setBpImportOpen,
    clearBpOpen,
    setClearBpOpen,
    clearingBps,
    batchCostItems,
    batchCostOpen,
    setBatchCostOpen,
    pickSourceHangar,
    setPickSourceHangar,
    pickSourceSelectOpen,
    setPickSourceSelectOpen,
    planBp,
    planActivity,
    planOpen,
    setPlanOpen,
    editQtyRow,
    setEditQtyRow,
    editQtyVal,
    setEditQtyVal,
    editBpTargets,
    setEditBpTargets,
    editBpMode,
    setEditBpMode,
    bpMe,
    setBpMe,
    bpTe,
    setBpTe,
    bpRuns,
    setBpRuns,
    bpCostRun,
    setBpCostRun,
    bpTargetHangar,
    setBpTargetHangar,
    researchTarget,
    setResearchTarget,
    handleSaveQty,
    handleClearHangarBlueprints,
    handlePickConfirm,
    handlePickSourceSelect,
    handleSaveBpEdit,
    handleItemsApplied,
    handleBlueprintImportApplied,
    handleBlueprintImportError,
    handlePlanCreated,
  } = actions;
  const { hangars, hangarId, currentHangarLabel, otherHangarsForPick, bpSummary, shortageItems } = data;
  const {
    scrollRef: coverageScrollRef,
    indices: coverageIndices,
    topPad: coverageTopPad,
    bottomPad: coverageBottomPad,
  } = useTableVirtualizer(shortageItems.length, { estimateSize: 30 });

  const [qtyDraft, setQtyDraft] = useState("");
  const [meDraft, setMeDraft] = useState("");
  const [teDraft, setTeDraft] = useState("");
  const [runsDraft, setRunsDraft] = useState("");
  const [costDraft, setCostDraft] = useState("");

  useEffect(() => {
    if (editQtyRow) setQtyDraft(String(editQtyVal));
  }, [editQtyRow]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (editBpMode && editBpTargets.length > 0) {
      setMeDraft(String(bpMe));
      setTeDraft(String(bpTe));
      setRunsDraft(String(bpRuns));
      setCostDraft(String(bpCostRun));
    }
  }, [editBpMode, editBpTargets]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      {/* 物品剪贴板导入审阅弹窗（含增量/全量 missing_row、9 项右键菜单、ImportChangeDialog） */}
      <ImportReviewDialog
        open={importOpen}
        onOpenChange={setImportOpen}
        hangars={hangars}
        defaultHangarId={hangarId ?? hangars[0]?.id ?? null}
        initialMode={importMode}
        onApplied={handleItemsApplied}
      />

      {/* 钱包交易记录导入弹窗 */}
      <WalletPurchaseImportDialog
        open={walletImportOpen}
        onOpenChange={setWalletImportOpen}
        hangars={hangars}
        defaultHangarId={hangarId ?? hangars[0]?.id ?? null}
        onApplied={handleItemsApplied}
      />

      {/* 个人 / 小军团 ESI 同步导入弹窗 */}
      <EsiImportDialog
        open={esiImportOpen}
        onOpenChange={setEsiImportOpen}
        kind={esiImportKind}
        hangars={hangars}
        defaultHangarId={hangarId ?? hangars[0]?.id ?? null}
        onApplied={esiImportKind === "items" ? handleItemsApplied : handlePlanCreated}
      />

      {/* 批量设置成本价弹窗（market / manual） */}
      <BatchCostPriceDialog
        open={batchCostOpen}
        onOpenChange={setBatchCostOpen}
        items={batchCostItems}
        onUpdated={handleItemsApplied}
      />

      {/* 蓝图剪贴板导入审核弹窗 */}
      <BlueprintImportReviewDialog
        open={bpImportOpen}
        hangars={hangars.map((h) => ({ id: h.id, name: getHangarDisplayLabel(h) }))}
        defaultHangarId={hangarId ?? hangars[0]?.id}
        onOpenChange={setBpImportOpen}
        onApplied={handleBlueprintImportApplied}
        onError={handleBlueprintImportError}
      />

      {/* 清空当前机库蓝图二次确认 */}
      <RhineDialog
        open={clearBpOpen}
        onOpenChange={setClearBpOpen}
        title={t("storage.dialogs.clear.title")}
        subtitle={t("storage.dialogs.clear.subtitle", {
          hangar: currentHangarLabel,
          count: bpSummary.total,
        })}
        width={420}
        footer={
          <div className="flex items-center justify-end gap-2 w-full">
            <RhineButton onClick={() => setClearBpOpen(false)} disabled={clearingBps}>
              {t("storage.common.cancel")}
            </RhineButton>
            <RhineButton
              variant="danger"
              disabled={clearingBps}
              onClick={() => void handleClearHangarBlueprints()}
            >
              {clearingBps
                ? t("storage.dialogs.clear.clearing")
                : t("storage.dialogs.clear.confirm")}
            </RhineButton>
          </div>
        }
      >
        <p className="text-[12px] text-[var(--text-primary)] leading-relaxed">
          <Trans
            i18nKey="storage.dialogs.clear.body"
            values={{ hangar: currentHangarLabel, count: bpSummary.total }}
            components={{ bold: <b /> }}
          />
        </p>
      </RhineDialog>

      {/* 蓝图规划录入弹窗 */}
      <BlueprintPlanDialog
        open={planOpen}
        onOpenChange={setPlanOpen}
        blueprint={planBp}
        initialActivity={planActivity}
        hangars={hangars}
        onCreated={handlePlanCreated}
      />

      {/* 选择源机库并跨库移入 */}
      <RhineDialog
        open={pickSourceSelectOpen}
        onOpenChange={setPickSourceSelectOpen}
        title={t("storage.dialogs.pickSource.title")}
        subtitle={t("storage.dialogs.pickSource.subtitle")}
        width={420}
        height={220}
        footer={
          <RhineButton onClick={() => setPickSourceSelectOpen(false)}>
            {t("storage.common.cancel")}
          </RhineButton>
        }
      >
        <div className="flex flex-col gap-1.5">
          {otherHangarsForPick.map((h) => (
            <RhineButton
              key={h.id}
              onClick={() => handlePickSourceSelect(h)}
              className="justify-start"
            >
              {getHangarDisplayLabel(h)}
            </RhineButton>
          ))}
        </div>
      </RhineDialog>

      <HangarPickDialog
        open={Boolean(pickSourceHangar)}
        onOpenChange={(o) => !o && setPickSourceHangar(null)}
        sourceHangar={pickSourceHangar}
        onConfirm={(picked) => void handlePickConfirm(picked)}
      />

      {/* 查看规划缺失材料弹窗 */}
      <RhineDialog
        open={coverageOpen}
        onOpenChange={setCoverageOpen}
        title={t("storage.dialogs.coverage.title")}
        subtitle={t("storage.dialogs.coverage.subtitle", {
          hangar: currentHangarLabel,
          count: shortageItems.length,
        })}
        width={680}
        height={460}
        footer={
          <>
            <RhineButton
              disabled={shortageItems.length === 0}
              onClick={ai.handleCopyShortageMultibuy}
            >
              {t("storage.dialogs.coverage.copyMultibuy")}
            </RhineButton>
            <RhineButton
              disabled={shortageItems.length === 0}
              onClick={() => ai.handleAskAiForShortage(() => setCoverageOpen(false))}
            >
              {t("storage.dialogs.coverage.askAi")}
            </RhineButton>
            <RhineButton variant="primary" onClick={() => setCoverageOpen(false)}>
              {t("storage.common.close")}
            </RhineButton>
          </>
        }
      >
        <div ref={coverageScrollRef} className="h-full overflow-auto border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)]">
          <table className="w-full border-collapse" style={{ fontSize: "var(--fs-base)" }}>
            <thead className="sticky top-0 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]">
              <tr>
                <th className="px-2.5 py-1.5 text-left font-medium">
                  {t("storage.dialogs.coverage.colName")}
                </th>
                <th className="px-2.5 py-1.5 text-right font-medium w-24">
                  {t("storage.dialogs.coverage.colStock")}
                </th>
                <th className="px-2.5 py-1.5 text-right font-medium w-24">
                  {t("storage.dialogs.coverage.colUsage")}
                </th>
                <th className="px-2.5 py-1.5 text-right font-medium w-24">
                  {t("storage.dialogs.coverage.colShortage")}
                </th>
              </tr>
            </thead>
            <tbody>
              {shortageItems.length === 0 ? (
                <tr>
                  <td colSpan={4} className="p-8 text-center text-[var(--text-secondary)]">
                    {t("storage.dialogs.coverage.empty")}
                  </td>
                </tr>
              ) : (
                <>
                  {coverageTopPad > 0 && (
                    <tr aria-hidden="true">
                      <td colSpan={4} style={{ height: coverageTopPad, padding: 0, border: 0 }} />
                    </tr>
                  )}
                  {coverageIndices.map((idx) => {
                    const r = shortageItems[idx];
                    return (
                      <tr
                        key={r.id}
                        className={`border-b border-[var(--border)]/40 ${idx % 2 === 1 ? "bg-[var(--row-stripe-bg)]" : ""}`}
                      >
                        <td className="px-2.5 py-1.5">{itemDisplayName(r)}</td>
                        <td className="px-2.5 py-1.5 text-right tabular-nums">{fmtNum(r.quantity)}</td>
                        <td className="px-2.5 py-1.5 text-right tabular-nums">{fmtNum(r.plan_usage)}</td>
                        <td className="px-2.5 py-1.5 text-right tabular-nums text-[var(--accent-red)] font-medium">
                          {t("storage.itemColumns.shortageValue", { qty: fmtNum(r.shortage) })}
                        </td>
                      </tr>
                    );
                  })}
                  {coverageBottomPad > 0 && (
                    <tr aria-hidden="true">
                      <td colSpan={4} style={{ height: coverageBottomPad, padding: 0, border: 0 }} />
                    </tr>
                  )}
                </>
              )}
            </tbody>
          </table>
        </div>
      </RhineDialog>

      {/* 编辑单条库存数量弹窗 */}
      <RhineDialog
        open={Boolean(editQtyRow)}
        onOpenChange={(o) => !o && setEditQtyRow(null)}
        title={t("storage.dialogs.editQty.title")}
        subtitle={editQtyRow ? itemDisplayName(editQtyRow) : ""}
        width={380}
        height={220}
        footer={
          <>
            <RhineButton onClick={() => setEditQtyRow(null)}>
              {t("storage.common.cancel")}
            </RhineButton>
            <RhineButton variant="primary" onClick={() => void handleSaveQty()}>
              {t("storage.common.save")}
            </RhineButton>
          </>
        }
      >
        <RhineInput
          label={t("storage.dialogs.editQty.label")}
          type="number"
          min={0}
          value={qtyDraft}
          onChange={(e) => {
            const raw = e.target.value;
            setQtyDraft(raw);
            setEditQtyVal(raw.trim() === "" ? Number.NaN : Number(raw));
          }}
        />
      </RhineDialog>

      {/* 编辑/批量编辑蓝图参数弹窗 */}
      <RhineDialog
        open={Boolean(editBpMode && editBpTargets.length > 0)}
        onOpenChange={(o) => {
          if (!o) {
            setEditBpMode(null);
            setEditBpTargets([]);
          }
        }}
        title={
          editBpMode === "hangar"
            ? t("storage.dialogs.editBp.titleHangar")
            : editBpMode === "cost"
            ? t("storage.dialogs.editBp.titleCost")
            : editBpMode === "levels"
            ? t("storage.dialogs.editBp.titleLevels")
            : editBpMode === "runs"
            ? t("storage.dialogs.editBp.titleRuns")
            : t("storage.dialogs.editBp.title")
        }
        subtitle={
          editBpTargets.length === 1
            ? bpDisplayName(editBpTargets[0])
            : t("storage.dialogs.editBp.subtitleMulti", { count: editBpTargets.length })
        }
        width={440}
        height={editBpMode === "full" ? 360 : 250}
        footer={
          <>
            <RhineButton
              onClick={() => {
                setEditBpMode(null);
                setEditBpTargets([]);
              }}
            >
              {t("storage.common.cancel")}
            </RhineButton>
            <RhineButton variant="primary" onClick={() => void handleSaveBpEdit()}>
              {t("storage.dialogs.editBp.save")}
            </RhineButton>
          </>
        }
      >
        <div className="space-y-3" style={{ fontSize: "var(--fs-base)" }}>
          {(editBpMode === "full" || editBpMode === "levels") && (
            <div className="grid grid-cols-2 gap-2">
              <RhineInput
                label="ME (0-10)"
                type="number"
                min={0}
                max={10}
                value={meDraft}
                onChange={(e) => {
                  const raw = e.target.value;
                  setMeDraft(raw);
                  setBpMe(raw.trim() === "" ? Number.NaN : Number(raw));
                }}
              />
              <RhineInput
                label="TE (0-20)"
                type="number"
                min={0}
                max={20}
                value={teDraft}
                onChange={(e) => {
                  const raw = e.target.value;
                  setTeDraft(raw);
                  setBpTe(raw.trim() === "" ? Number.NaN : Number(raw));
                }}
              />
            </div>
          )}

          {(editBpMode === "full" || editBpMode === "runs") && (
            <RhineInput
              label={
                editBpTargets.length === 1 && editBpTargets[0].is_bpo
                  ? t("storage.dialogs.editBp.runsBpo")
                  : t("storage.dialogs.editBp.runs")
              }
              type="number"
              min={editBpTargets.some((r) => !r.is_bpo) ? 1 : 0}
              disabled={editBpTargets.length === 1 && editBpTargets[0].is_bpo}
              value={runsDraft}
              onChange={(e) => {
                const raw = e.target.value;
                setRunsDraft(raw);
                setBpRuns(raw.trim() === "" ? Number.NaN : Number(raw));
              }}
            />
          )}

          {(editBpMode === "full" || editBpMode === "cost") && (
            <RhineInput
              label={t("storage.dialogs.editBp.cost")}
              type="number"
              min={0}
              value={costDraft}
              onChange={(e) => {
                const raw = e.target.value;
                setCostDraft(raw);
                setBpCostRun(raw.trim() === "" ? Number.NaN : Number(raw));
              }}
            />
          )}

          {(editBpMode === "full" || editBpMode === "hangar") && (
            <div className="flex flex-col gap-1">
              <span className="text-[var(--text-secondary)]">
                {t("storage.dialogs.editBp.targetHangar")}
              </span>
              <RhineSelect
                value={bpTargetHangar ? String(bpTargetHangar) : ""}
                onChange={(val) => setBpTargetHangar(Number(val))}
                options={hangars.map((h) => ({
                  value: String(h.id),
                  label: getHangarDisplayLabel(h),
                }))}
                ariaLabel={t("storage.dialogs.editBp.targetHangar")}
                className="w-full"
              />
            </div>
          )}
        </div>
      </RhineDialog>

      {/* 蓝图研究分析弹窗 */}
      <RhineDialog
        open={Boolean(researchTarget)}
        onOpenChange={(o) => !o && setResearchTarget(null)}
        title={t("storage.dialogs.research.title")}
        subtitle={researchTarget ? bpDisplayName(researchTarget) : ""}
        width={480}
        height={320}
        footer={
          <>
            <RhineButton
              onClick={() => {
                if (!researchTarget) return;
                ai.handleAskAiResearch(researchTarget, () => setResearchTarget(null));
              }}
            >
              {t("storage.dialogs.research.askAi")}
            </RhineButton>
            <RhineButton variant="primary" onClick={() => setResearchTarget(null)}>
              {t("storage.common.close")}
            </RhineButton>
          </>
        }
      >
        {researchTarget && (
          <div className="grid grid-cols-2 gap-2.5 text-[12px]">
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">
                {t("storage.dialogs.research.product")}
              </div>
              <div className="font-semibold text-[var(--text-bright)] mt-0.5">{researchTarget.product_name}</div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">
                {t("storage.dialogs.research.typeTech")}
              </div>
              <div className="font-semibold mt-0.5">
                {researchTarget.is_bpo
                  ? t("storage.dialogs.research.bpo")
                  : t("storage.dialogs.research.bpc", { runs: researchTarget.runs })}
                {" · "}
                {researchTarget.tech_level}
              </div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">ME / TE</div>
              <div className="font-semibold tabular-nums mt-0.5">
                ME {researchTarget.me_level} / TE {researchTarget.te_level}
              </div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">
                {t("storage.dialogs.research.materialCost")}
              </div>
              <div className="font-semibold tabular-nums mt-0.5">
                {researchTarget.material_cost != null ? `${fmtNum(researchTarget.material_cost, 0)} ISK` : "-"}
              </div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">
                {t("storage.dialogs.research.profit")}
              </div>
              <div
                className={`font-semibold tabular-nums mt-0.5 ${
                  (researchTarget.profit_per_run ?? 0) >= 0
                    ? "text-[var(--accent-green)]"
                    : "text-[var(--accent-red)]"
                }`}
              >
                {researchTarget.profit_per_run != null
                  ? `${fmtNum(researchTarget.profit_per_run, 0)} ISK (${(researchTarget.margin_pct ?? 0).toFixed(1)}%)`
                  : "-"}
              </div>
            </div>
            <div className="p-2 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]">
              <div className="text-[var(--text-secondary)]">
                {t("storage.dialogs.research.blueprintCost")}
              </div>
              <div className="font-semibold tabular-nums mt-0.5">{researchTarget.cost_per_run_text || "—"}</div>
            </div>
          </div>
        )}
      </RhineDialog>
    </>
  );
};
