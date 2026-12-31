/**
 * 合同主表列定义：物品交换 / 拍卖双口径套利工作台（含构成标签、蓝图拆账差值与实盘出价次数）。
 */

import type { ColumnDef } from "@tanstack/react-table";
import type { TFunction } from "i18next";
import { RhineBadge } from "../../../components/ui/RhineControls";
import { ContractItemCell } from "./ContractItemCell";
import {
  COMPOSITION_LABELS,
  DASH,
  RISK_FLAG_LABELS,
  contentCellText,
  fmtCompactIsk,
  fmtCompactIskUnsigned,
  fmtIskInt,
  fmtPctSigned,
  fmtPlace,
  fmtRemaining,
  type ContractTabKey,
} from "../types";

function renderSignedCompact(val: unknown) {
  if (val === null || val === undefined || val === "") {
    return <span className="text-[var(--text-secondary)]">{DASH}</span>;
  }
  const v = Number(val);
  if (Number.isNaN(v)) return <span className="text-[var(--text-secondary)]">{DASH}</span>;
  return (
    <span className={v > 0 ? "text-[var(--accent-green)] font-semibold" : v < 0 ? "text-[var(--accent-red)]" : ""}>
      {fmtCompactIsk(v)}
    </span>
  );
}

function renderRiskBadges(row: Record<string, unknown>, t?: TFunction) {
  const flags = (row.risk_flags as string[] | undefined) ?? [];
  if (!flags.length) return <RhineBadge tone="green">{t ? t("contract.mainCols.normal") : "OK"}</RhineBadge>;
  const top = flags.filter((f) => f !== "no_items").slice(0, 2);
  if (!top.length) return <RhineBadge tone="neutral">{t ? t("contract.mainCols.pendingFill") : "Pending"}</RhineBadge>;
  return (
    <div className="flex items-center gap-1 flex-wrap">
      {top.map((flag) => {
        if (flag === "buy_inverted" && t) {
          return (
            <RhineBadge key={flag} tone="red">
              {t("contract.audit.buyInvertedBadge")}
            </RhineBadge>
          );
        }
        const meta = RISK_FLAG_LABELS[flag];
        return (
          <RhineBadge key={flag} tone={meta?.tone ?? "neutral"}>
            {meta?.zh && t ? t(meta.zh) : (meta?.zh ?? flag)}
          </RhineBadge>
        );
      })}
    </div>
  );
}

function renderCompositionAndBp(row: Record<string, unknown>, t?: TFunction) {
  const composition = String(row.composition ?? "");
  const hasBpo = Boolean(row.has_bpo);
  const hasBpc = Boolean(row.has_bpc);
  const hasBp = Boolean(row.has_blueprint || hasBpo || hasBpc);

  if (composition === "mixed") {
    const verdict = row.bp_verdict_profit_retail;
    const vNum = verdict !== null && verdict !== undefined && verdict !== "" ? Number(verdict) : null;
    return (
      <div className="flex items-center gap-1 min-w-0 text-[11px] tabular-nums">
        <RhineBadge tone="yellow">{t ? t(COMPOSITION_LABELS.mixed.zh) : "Mixed"}</RhineBadge>
        {vNum !== null && !Number.isNaN(vNum) ? (
          <span className={vNum >= 0 ? "text-[var(--accent-green)] font-semibold" : "text-[var(--accent-red)] font-semibold"}>
            {t ? t("contract.mainCols.bpPrefix") : "BP "}{fmtCompactIsk(vNum)}
          </span>
        ) : (
          <span className="text-[var(--text-secondary)]">{t ? t("contract.mainCols.pendingEval") : "TBD"}</span>
        )}
      </div>
    );
  }

  if (composition === "blueprints_only" || hasBp) {
    const mfg = row.mfg_profit;
    const mfgNum = mfg !== null && mfg !== undefined && mfg !== "" ? Number(mfg) : null;
    const bpoRef = row.bpo_single_run_ref ?? row.bpo_mfg_ref_profit;
    const bpoRefNum = bpoRef !== null && bpoRef !== undefined && bpoRef !== "" ? Number(bpoRef) : null;
    const fallbackVal = hasBpo
      ? `BPO ${fmtCompactIskUnsigned(row.bpo_market_value)}`
      : hasBpc
        ? `${t ? t("contract.mainCols.mfgPrefix") : "Mfg "}${fmtCompactIsk(row.bpc_mfg_value)}`
        : DASH;
    return (
      <div className="flex items-center gap-1 min-w-0 text-[11px] tabular-nums">
        <RhineBadge tone="cyan">{t ? t(COMPOSITION_LABELS.blueprints_only.zh) : "BP"}</RhineBadge>
        {hasBpc && mfgNum !== null && !Number.isNaN(mfgNum) ? (
          <span className={mfgNum >= 0 ? "text-[var(--accent-green)] font-semibold" : "text-[var(--accent-red)] font-semibold"}>
            {t ? t("contract.audit.netShort") : "Net "}{fmtCompactIsk(mfgNum)}
          </span>
        ) : hasBpo && !hasBpc && bpoRefNum !== null && !Number.isNaN(bpoRefNum) ? (
          <span className="text-[var(--text-secondary)]">
            {t ? t("contract.audit.singleRefShort") : "1-run"}{fmtCompactIsk(bpoRefNum)}
          </span>
        ) : (
          <span>{fallbackVal}</span>
        )}
      </div>
    );
  }

  return <span className="text-[var(--text-secondary)]">{DASH}</span>;
}

const buildItemExchangeColumns = (t: TFunction): ColumnDef<Record<string, unknown>, unknown>[] => [
  {
    header: t("contract.columns.item"),
    id: "content",
    accessorFn: (r) => contentCellText(r),
    size: 220,
    meta: { align: "left", stretch: true },
    cell: (c) => <ContractItemCell row={c.row.original} />,
  },
  {
    header: t("contract.mainCols.totalCost"),
    id: "effective_cost",
    accessorFn: (r) => r.effective_cost ?? r.entry_cost ?? 0,
    size: 122,
    meta: { numeric: true },
    cell: (c) => {
      const r = c.row.original;
      const ask = Number(r.buyer_ask_value ?? 0);
      return (
        <div className="flex flex-col items-end leading-tight tabular-nums">
          <span>{fmtIskInt(c.getValue())}</span>
          {ask > 0 && <span className="text-[10px] text-[var(--accent-red)]">{t("contract.mainCols.inclAsk", { val: fmtCompactIskUnsigned(ask) })}</span>}
        </div>
      );
    },
  },
  {
    header: t("contract.mainCols.instantProfit"),
    accessorKey: "instant_profit",
    size: 112,
    meta: { numeric: true },
    cell: (c) => {
      const r = c.row.original;
      const ek = String(r.entry_kind || "");
      if (ek !== "buyout" && ek !== "bid") return renderSignedCompact(c.getValue());
      const basis = ek === "buyout" ? t("contract.audit.byBuyout") : t("contract.audit.byBid");
      return (
        <div className="flex flex-col items-end leading-tight tabular-nums">
          {renderSignedCompact(c.getValue())}
          <span className="text-[9px] text-[var(--text-secondary)]">{basis}</span>
        </div>
      );
    },
  },
  {
    header: t("contract.mainCols.retailProfit"),
    accessorKey: "retail_profit",
    size: 108,
    meta: { numeric: true },
    cell: (c) => renderSignedCompact(c.getValue()),
  },
  {
    header: t("contract.mainCols.instantRoi"),
    accessorKey: "instant_roi_pct",
    size: 82,
    meta: { numeric: true },
    cell: (c) => {
      const v = c.getValue();
      if (v === null || v === undefined || v === "") return <span className="text-[var(--text-secondary)]">{DASH}</span>;
      const num = Number(v);
      return <span className={num > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtPctSigned(num)}</span>;
    },
  },
  {
    header: t("contract.mainCols.compositionBp"),
    id: "bp_range",
    accessorFn: (r) =>
      String(r.composition ?? "") === "mixed"
        ? Number(r.bp_verdict_profit_retail ?? 0)
        : Number(r.mfg_profit ?? r.bpc_mfg_value ?? r.bpo_market_value ?? 0),
    size: 152,
    cell: (c) => renderCompositionAndBp(c.row.original, t),
  },
  {
    header: t("contract.mainCols.riskStatus"),
    id: "risk_flags",
    accessorFn: (r) => ((r.risk_flags as string[] | undefined) ?? []).join(","),
    size: 146,
    cell: (c) => renderRiskBadges(c.row.original, t),
  },
  { header: t("contract.columns.remaining"), accessorKey: "remaining_seconds", size: 84, cell: (c) => fmtRemaining(c.getValue(), t) },
  { header: t("contract.columns.issuer"), accessorKey: "issuer_name", size: 120, cell: (c) => String(c.getValue() || DASH) },
  {
    header: t("contract.columns.location"),
    id: "place",
    accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security, t),
    size: 190,
    cell: (c) => String(c.getValue() || t("contract.place.unknown")),
  },
];

const buildAuctionColumns = (t: TFunction): ColumnDef<Record<string, unknown>, unknown>[] => [
  {
    header: t("contract.columns.item"),
    id: "content",
    accessorFn: (r) => contentCellText(r),
    size: 220,
    meta: { align: "left", stretch: true },
    cell: (c) => <ContractItemCell row={c.row.original} />,
  },
  {
    header: t("contract.columns.currentBid"),
    id: "current_bid",
    accessorFn: (r) => r.current_bid ?? r.price ?? 0,
    size: 124,
    meta: { numeric: true },
    cell: (c) => {
      const r = c.row.original;
      const verified = Boolean(r.bid_verified);
      const bidCount = Number(r.bid_count ?? 0);
      const statusText = verified
        ? t("contract.mainCols.verifiedBids", { count: bidCount })
        : bidCount > 0
          ? t("contract.mainCols.liveBids", { count: bidCount })
          : t("contract.mainCols.startingUnverified");
      return (
        <div className="flex flex-col items-end leading-tight tabular-nums">
          <span>{fmtIskInt(c.getValue())}</span>
          <span
            className={`text-[9px] ${
              verified || bidCount > 0 ? "text-[var(--accent-green)]" : "text-[var(--text-secondary)]"
            }`}
          >
            {statusText}
          </span>
        </div>
      );
    },
  },
  { header: t("contract.columns.buyout"), accessorKey: "buyout", size: 112, meta: { numeric: true }, cell: (c) => fmtIskInt(c.getValue()) },
  {
    header: t("contract.mainCols.instantProfit"),
    accessorKey: "instant_profit",
    size: 112,
    meta: { numeric: true },
    cell: (c) => {
      const r = c.row.original;
      const ek = String(r.entry_kind || "");
      if (ek !== "buyout" && ek !== "bid") return renderSignedCompact(c.getValue());
      const basis = ek === "buyout" ? t("contract.audit.byBuyout") : t("contract.audit.byBid");
      return (
        <div className="flex flex-col items-end leading-tight tabular-nums">
          {renderSignedCompact(c.getValue())}
          <span className="text-[9px] text-[var(--text-secondary)]">{basis}</span>
        </div>
      );
    },
  },
  {
    header: t("contract.mainCols.retailProfit"),
    accessorKey: "retail_profit",
    size: 108,
    meta: { numeric: true },
    cell: (c) => renderSignedCompact(c.getValue()),
  },
  {
    header: t("contract.mainCols.instantRoi"),
    accessorKey: "instant_roi_pct",
    size: 82,
    meta: { numeric: true },
    cell: (c) => {
      const v = c.getValue();
      if (v === null || v === undefined || v === "") return <span className="text-[var(--text-secondary)]">{DASH}</span>;
      const num = Number(v);
      return <span className={num > 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]"}>{fmtPctSigned(num)}</span>;
    },
  },
  {
    header: t("contract.mainCols.compositionBp"),
    id: "bp_range",
    accessorFn: (r) =>
      String(r.composition ?? "") === "mixed"
        ? Number(r.bp_verdict_profit_retail ?? 0)
        : Number(r.mfg_profit ?? r.bpc_mfg_value ?? r.bpo_market_value ?? 0),
    size: 152,
    cell: (c) => renderCompositionAndBp(c.row.original, t),
  },
  {
    header: t("contract.mainCols.riskStatus"),
    id: "risk_flags",
    accessorFn: (r) => ((r.risk_flags as string[] | undefined) ?? []).join(","),
    size: 146,
    cell: (c) => renderRiskBadges(c.row.original, t),
  },
  { header: t("contract.columns.remaining"), accessorKey: "remaining_seconds", size: 84, cell: (c) => fmtRemaining(c.getValue(), t) },
  { header: t("contract.columns.issuer"), accessorKey: "issuer_name", size: 120, cell: (c) => String(c.getValue() || DASH) },
  {
    header: t("contract.columns.location"),
    id: "place",
    accessorFn: (r) => fmtPlace(r.start_station, r.start_system, r.start_security, t),
    size: 190,
    cell: (c) => String(c.getValue() || t("contract.place.unknown")),
  },
];

export function buildMainColumns(
  t: TFunction
): Record<Exclude<ContractTabKey, "public_courier" | "my_contracts">, ColumnDef<Record<string, unknown>, unknown>[]> {
  return {
    item_exchange: buildItemExchangeColumns(t),
    auction: buildAuctionColumns(t),
  };
}
