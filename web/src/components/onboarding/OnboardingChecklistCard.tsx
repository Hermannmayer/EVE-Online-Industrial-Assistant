/**
 * 首页「3 分钟上手清单」卡片：按 EVE 玩法分流并提供 4 项实时状态自动打勾与直达入口。
 */

import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { useOnboardingStore, type OnboardingPersona } from "../../stores/useOnboardingStore";
import { useShellStore } from "../../stores/useShellStore";
import { RhineButton } from "../ui/RhineControls";
import { RhineIcon } from "../ui/RhineIcon";

export interface OnboardingChecklistCardProps {
  hasCharacters?: boolean;
  hasHangars?: boolean;
  onOpenSyncCenter?: () => void;
}

const PERSONA_OPTIONS: { key: Exclude<OnboardingPersona, null>; icon: string }[] = [
  { key: "industry", icon: "wrench" },
  { key: "trade", icon: "trend-up" },
  { key: "contract", icon: "file-text" },
];

export const OnboardingChecklistCard: React.FC<OnboardingChecklistCardProps> = ({
  hasCharacters = false,
  hasHangars = false,
  onOpenSyncCenter,
}) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(false);

  const priceFreshness = useShellStore((s) => s.priceFreshness);
  const openDialog = useShellStore((s) => s.openDialog);
  const persona = useOnboardingStore((s) => s.persona);
  const checklistDismissed = useOnboardingStore((s) => s.checklistDismissed);
  const completedSteps = useOnboardingStore((s) => s.completedSteps);
  const setPersona = useOnboardingStore((s) => s.setPersona);
  const startTour = useOnboardingStore((s) => s.startTour);
  const dismissChecklist = useOnboardingStore((s) => s.dismissChecklist);

  if (checklistDismissed) return null;

  const isSyncDone = priceFreshness.level === "fresh" || completedSteps.includes("sync");
  const isCharDone = hasCharacters || completedSteps.includes("char");
  const isHangarDone = hasHangars || completedSteps.includes("hangar");
  const isFirstDone = completedSteps.includes("first_action");

  const activePersona = persona ?? "default";
  const firstActionRoute =
    persona === "trade" ? "/trade" : persona === "contract" ? "/contract" : "/industry";

  const steps = [
    {
      key: "sync",
      done: isSyncDone,
      title: t("onboarding.checklist.steps.sync.title"),
      desc: t("onboarding.checklist.steps.sync.desc"),
      actionLabel: t("onboarding.checklist.steps.sync.action"),
      onAction: () => {
        if (onOpenSyncCenter) onOpenSyncCenter();
        else openDialog("sync-config");
      },
    },
    {
      key: "char",
      done: isCharDone,
      title: t("onboarding.checklist.steps.char.title"),
      desc: t("onboarding.checklist.steps.char.desc"),
      actionLabel: t("onboarding.checklist.steps.char.action"),
      onAction: () => openDialog("char-settings"),
    },
    ...(persona === null || persona === "industry"
      ? [
          {
            key: "hangar",
            done: isHangarDone,
            title: t("onboarding.checklist.steps.hangar.title"),
            desc: t("onboarding.checklist.steps.hangar.desc"),
            actionLabel: t("onboarding.checklist.steps.hangar.action"),
            onAction: () => openDialog("hangar-settings"),
          },
        ]
      : []),
    {
      key: "first_action",
      done: isFirstDone,
      title: t("onboarding.checklist.steps.first_action.title"),
      desc: t(`onboarding.checklist.steps.first_action.desc.${activePersona}`),
      actionLabel: t(`onboarding.checklist.steps.first_action.action.${activePersona}`),
      onAction: () => navigate(firstActionRoute),
    },
  ];

  const doneCount = steps.filter((s) => s.done).length;

  return (
    <section
      data-testid="onboarding-checklist"
      className="mb-3 rounded-[4px] border border-[var(--primary)]/40 bg-[var(--bg-surface)] px-4 py-3"
    >
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <RhineIcon name="compass" size={16} color="var(--primary)" />
          <h2 className="text-[14px] font-semibold text-[var(--text-bright)]">
            {t("onboarding.checklist.title")}
          </h2>
          <span className="px-2 py-0.5 text-[11px] rounded-[3px] bg-[var(--bg-surface-light)] border border-[var(--border)] text-[var(--text-secondary)] tabular-nums">
            {t("onboarding.checklist.progress", { done: doneCount, total: steps.length })}
          </span>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <RhineButton size="compact" variant="primary" onClick={() => startTour(0)}>
            {t("onboarding.checklist.startTour")}
          </RhineButton>
          <RhineButton size="compact" variant="ghost" onClick={() => setCollapsed((v) => !v)}>
            {collapsed ? t("onboarding.checklist.expand") : t("onboarding.checklist.collapse")}
          </RhineButton>
          <RhineButton size="compact" variant="ghost" onClick={dismissChecklist}>
            {t("onboarding.checklist.dismiss")}
          </RhineButton>
        </div>
      </div>

      {!collapsed && (
        <div className="mt-3 space-y-3">
          <div className="flex items-center gap-2 flex-wrap text-[12px]">
            <span className="text-[var(--text-secondary)]">{t("onboarding.checklist.personaLabel")}</span>
            {PERSONA_OPTIONS.map((opt) => {
              const active = persona === opt.key;
              return (
                <button
                  key={opt.key}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setPersona(opt.key)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[3px] border text-[12px] cursor-pointer transition-colors ${
                    active
                      ? "border-[var(--primary)] bg-[var(--primary)]/15 text-[var(--text-bright)] font-semibold"
                      : "border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  <RhineIcon name={opt.icon} size={13} />
                  <span>{t(`onboarding.checklist.persona.${opt.key}`)}</span>
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2">
            {steps.map((step) => (
              <div
                key={step.key}
                data-testid={`onboarding-step-${step.key}`}
                data-done={step.done ? "true" : "false"}
                className={`flex flex-col justify-between gap-2 p-2.5 rounded-[3px] border ${
                  step.done
                    ? "border-[var(--accent-green)]/40 bg-[var(--accent-green)]/5"
                    : "border-[var(--border)] bg-[var(--bg-dark)]/40"
                }`}
              >
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[12px] font-medium text-[var(--text-bright)]">
                      {step.title}
                    </span>
                    {step.done && (
                      <span className="shrink-0 text-[10px] px-1.5 py-0.5 rounded-[2px] bg-[var(--accent-green)]/15 text-[var(--accent-green)]">
                        {t("onboarding.checklist.doneBadge")}
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] leading-relaxed text-[var(--text-secondary)]">{step.desc}</p>
                </div>
                <RhineButton size="compact" onClick={step.onAction}>
                  {step.actionLabel}
                </RhineButton>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
};
