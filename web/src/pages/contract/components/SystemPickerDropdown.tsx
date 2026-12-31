/**
 * 公开跑快递模块的起终点星系联想检索下拉选择组件。
 */

import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet } from "../../../lib/api";
import { RhineBadge, RhineSearchField } from "../../../components/ui/RhineControls";
import type { ManagedSystem } from "./CourierSystemManagerModal";
import { getSecurityTone, type SystemSearchItem } from "./courierTypesAndPrefs";

export interface SystemPickerDropdownProps {
  label: string;
  system: ManagedSystem | null;
  placeholder: string;
  clearable?: boolean;
  onSelect: (sys: ManagedSystem) => void;
  onClear?: () => void;
}

export const SystemPickerDropdown: React.FC<SystemPickerDropdownProps> = ({
  label,
  system,
  placeholder,
  clearable = false,
  onSelect,
  onClear,
}) => {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SystemSearchItem[]>([]);
  const [searching, setSearching] = useState(false);
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onDocKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onDocKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onDocKey);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const q = query.trim();
    if (!q) {
      setResults([]);
      return;
    }
    let active = true;
    const t = window.setTimeout(() => {
      setSearching(true);
      void apiGet<{ items: SystemSearchItem[] }>(
        `/api/commerce/contracts/courier/systems/search?q=${encodeURIComponent(q)}&limit=15`
      )
        .then((res) => {
          if (active) setResults(res.items || []);
        })
        .catch(() => {
          if (active) setResults([]);
        })
        .finally(() => {
          if (active) setSearching(false);
        });
    }, 200);
    return () => {
      active = false;
      window.clearTimeout(t);
    };
  }, [open, query]);

  return (
    <div ref={ref} className="relative flex items-center gap-1">
      <span className="text-[var(--text-secondary)]">{label}</span>
      <div className="inline-flex items-center">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className={`inline-flex items-center gap-1.5 px-2 py-0.5 border border-[var(--border)] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] cursor-pointer min-w-[112px] max-w-[160px] justify-between ${
            clearable && system ? "rounded-l-[2px] border-r-0" : "rounded-[2px]"
          }`}
        >
          {system ? (
            <>
              <span className="font-medium truncate">{system.name}</span>
              <RhineBadge tone={getSecurityTone(system.security)}>
                {system.security.toFixed(1)}
              </RhineBadge>
            </>
          ) : (
            <span className="text-[var(--text-secondary)] truncate">{placeholder}</span>
          )}
        </button>
        {clearable && system && onClear && (
          <button
            type="button"
            title={t("contract.sysPicker.clearTitle", { label })}
            aria-label={t("contract.sysPicker.clearTitle", { label })}
            onClick={onClear}
            className="px-1.5 py-0.5 h-full rounded-r-[2px] border border-[var(--border)] bg-[var(--bg-surface-light)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--accent-red)] cursor-pointer"
          >
            ×
          </button>
        )}
      </div>
      {open && (
        <div className="absolute left-0 top-full mt-1 z-50 w-[260px] border border-[var(--border)] bg-[var(--bg-elevated)] rounded-[2px] shadow-2xl p-1.5 space-y-1.5">
          <RhineSearchField
            value={query}
            onChange={setQuery}
            placeholder={t("contract.sysPicker.placeholder", { label })}
            className="w-full"
          />
          <div className="max-h-[200px] overflow-auto divide-y divide-[var(--border)]/40">
            {searching ? (
              <div className="p-2 text-center text-[var(--text-secondary)]">{t("contract.sysPicker.searching")}</div>
            ) : query.trim() && results.length === 0 ? (
              <div className="p-2 text-center text-[var(--text-secondary)]">{t("contract.sysPicker.noResults")}</div>
            ) : !query.trim() ? (
              <div className="p-2 text-center text-[var(--text-secondary)]">{t("contract.sysPicker.hint", { label })}</div>
            ) : (
              results.map((sys) => (
                <button
                  key={sys.solar_system_id}
                  type="button"
                  onClick={() => {
                    onSelect({
                      system_id: sys.solar_system_id,
                      name: sys.name,
                      security: sys.security,
                    });
                    setOpen(false);
                    setQuery("");
                  }}
                  className="w-full flex items-center justify-between px-2 py-1 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
                >
                  <div className="min-w-0">
                    <div className="font-medium truncate">{sys.name}</div>
                    <div className="text-[10px] text-[var(--text-secondary)] truncate">
                      {sys.region_name}
                    </div>
                  </div>
                  <RhineBadge tone={getSecurityTone(sys.security)}>
                    {sys.security.toFixed(1)}
                  </RhineBadge>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};
