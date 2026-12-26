/** PLEX 与 SP 面板的税费口径与会计税开关条。 */

import React from "react";
import type { Dispatch, SetStateAction } from "react";
import { useTranslation } from "react-i18next";
import { fmtIsk } from "../../../../lib/api";
import { RhineBadge, RhineButton } from "../../../../components/ui/RhineControls";
import type { PlexResponse } from "../../types/plexSp";

interface PlexSpTaxBarProps {
  data: PlexResponse | null;
  useAccountingTax: boolean;
  setUseAccountingTax: Dispatch<SetStateAction<boolean>>;
  accountingLevel: number;
  setAccountingLevel: Dispatch<SetStateAction<number>>;
  brokerLevel: number;
  setBrokerLevel: Dispatch<SetStateAction<number>>;
}

export const PlexSpTaxBar: React.FC<PlexSpTaxBarProps> = ({
  data,
  useAccountingTax,
  setUseAccountingTax,
  accountingLevel,
  setAccountingLevel,
  brokerLevel,
  setBrokerLevel,
}) => {
  const { t } = useTranslation();
  return (
    <div
      className="shrink-0 flex items-center flex-wrap gap-2 px-2.5 py-1.5 bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px]"
      style={{ fontSize: "var(--fs-sm)" }}
    >
      <label className="inline-flex items-center gap-1.5 cursor-pointer select-none text-[var(--text-primary)]">
        <input
          type="checkbox"
          checked={useAccountingTax}
          onChange={(e) => setUseAccountingTax(e.target.checked)}
          className="accent-[var(--primary)]"
        />
        <span>{t("monitor.plex.applyAccountingTax")}</span>
      </label>

      <div className="flex items-center gap-1">
        <span className="text-[var(--text-secondary)]">{t("monitor.plex.accountingLabel")}</span>
        {[0, 4, 5].map((lv) => (
          <RhineButton
            key={lv}
            size="compact"
            disabled={!useAccountingTax}
            variant={useAccountingTax && accountingLevel === lv ? "primary" : "default"}
            onClick={() => setAccountingLevel(lv)}
          >
            Lv{lv}
          </RhineButton>
        ))}
        <select
          value={accountingLevel}
          disabled={!useAccountingTax}
          onChange={(e) => setAccountingLevel(Number(e.target.value))}
          className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none disabled:opacity-45"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {[0, 1, 2, 3, 4, 5].map((lv) => (
            <option key={lv} value={lv}>
              Lv{lv}
            </option>
          ))}
        </select>
      </div>

      <div className="flex items-center gap-1">
        <span className="text-[var(--text-secondary)]">{t("monitor.plex.brokerFeeLabel")}</span>
        <select
          value={brokerLevel}
          onChange={(e) => setBrokerLevel(Number(e.target.value))}
          className="bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] px-1.5 py-0.5 text-[var(--text-primary)] outline-none"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {[0, 1, 2, 3, 4, 5].map((lv) => (
            <option key={lv} value={lv}>
              Lv{lv}
            </option>
          ))}
        </select>
      </div>

      <RhineBadge tone={useAccountingTax ? "green" : "yellow"}>
        {t("monitor.common.salesTax")} {data ? `${data.sales_tax_pct.toFixed(2)}%` : "—"}{" "}
        {t("monitor.common.brokerFeeDot")} {data ? `${data.broker_fee_pct.toFixed(2)}%` : "—"}
      </RhineBadge>

      <div className="ml-auto text-[var(--text-secondary)] tabular-nums">
        {t("monitor.plex.breakeven500", { price: fmtIsk(data?.breakeven_plex_500, 2) })}
      </div>
    </div>
  );
};
