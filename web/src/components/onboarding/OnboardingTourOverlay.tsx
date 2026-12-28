/**
 * 轻量级 5 步聚光灯引导浮层：零第三方依赖，基于 data-tour-id 与 ResizeObserver 自动定位与跳过缺失锚点。
 */

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useOnboardingStore } from "../../stores/useOnboardingStore";
import { RhineButton } from "../ui/RhineControls";

interface TourStepDef {
  id: string;
  anchor: string;
  titleKey: string;
  bodyKey: string;
}

export const TOUR_STEPS: TourStepDef[] = [
  {
    id: "sidebar",
    anchor: "tour-sidebar-nav",
    titleKey: "onboarding.tour.steps.sidebar.title",
    bodyKey: "onboarding.tour.steps.sidebar.body",
  },
  {
    id: "sync",
    anchor: "tour-sync-center",
    titleKey: "onboarding.tour.steps.sync.title",
    bodyKey: "onboarding.tour.steps.sync.body",
  },
  {
    id: "primary",
    anchor: "tour-primary-entry",
    titleKey: "onboarding.tour.steps.primary.title",
    bodyKey: "onboarding.tour.steps.primary.body",
  },
  {
    id: "ai",
    anchor: "tour-ai-toggle",
    titleKey: "onboarding.tour.steps.ai.title",
    bodyKey: "onboarding.tour.steps.ai.body",
  },
  {
    id: "help",
    anchor: "tour-help-entry",
    titleKey: "onboarding.tour.steps.help.title",
    bodyKey: "onboarding.tour.steps.help.body",
  },
];

interface SpotlightRect {
  top: number;
  left: number;
  width: number;
  height: number;
}

export const OnboardingTourOverlay: React.FC = () => {
  const { t } = useTranslation();
  const tourOpen = useOnboardingStore((s) => s.tourOpen);
  const tourStep = useOnboardingStore((s) => s.tourStep);
  const nextTourStep = useOnboardingStore((s) => s.nextTourStep);
  const prevTourStep = useOnboardingStore((s) => s.prevTourStep);
  const skipTour = useOnboardingStore((s) => s.skipTour);

  const [rect, setRect] = useState<SpotlightRect | null>(null);
  const navDirRef = useRef<"next" | "prev">("next");

  const stepDef = TOUR_STEPS[tourStep] ?? null;

  const stepPastMissingAnchor = useCallback(() => {
    if (navDirRef.current === "prev" && tourStep > 0) {
      prevTourStep();
      return;
    }
    navDirRef.current = "next";
    nextTourStep(TOUR_STEPS.length);
  }, [tourStep, prevTourStep, nextTourStep]);

  const measureAnchor = useCallback(() => {
    if (!tourOpen || !stepDef) return;
    const el = document.querySelector(`[data-tour-id="${stepDef.anchor}"]`);
    if (!el) {
      stepPastMissingAnchor();
      return;
    }
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) {
      stepPastMissingAnchor();
      return;
    }
    setRect({ top: r.top, left: r.left, width: r.width, height: r.height });
  }, [tourOpen, stepDef, stepPastMissingAnchor]);

  useEffect(() => {
    if (!tourOpen) {
      setRect(null);
      return;
    }
    measureAnchor();
    const onResize = () => measureAnchor();
    window.addEventListener("resize", onResize);
    window.addEventListener("scroll", onResize, true);
    let ro: ResizeObserver | null = null;
    if (stepDef && typeof ResizeObserver !== "undefined") {
      const el = document.querySelector(`[data-tour-id="${stepDef.anchor}"]`);
      if (el) {
        ro = new ResizeObserver(() => measureAnchor());
        ro.observe(el);
      }
    }
    return () => {
      window.removeEventListener("resize", onResize);
      window.removeEventListener("scroll", onResize, true);
      ro?.disconnect();
    };
  }, [tourOpen, stepDef, measureAnchor]);

  useEffect(() => {
    if (!tourOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") {
        e.preventDefault();
        navDirRef.current = "next";
        nextTourStep(TOUR_STEPS.length);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        navDirRef.current = "prev";
        prevTourStep();
      } else if (e.key === "Escape") {
        e.preventDefault();
        skipTour();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [tourOpen, nextTourStep, prevTourStep, skipTour]);

  if (!tourOpen || !stepDef || !rect) return null;

  const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
  const vh = typeof window !== "undefined" ? window.innerHeight : 720;
  const cardWidth = 320;
  const preferAbove = rect.top + rect.height + 220 > vh && rect.top > 220;
  const cardTop = preferAbove
    ? Math.max(12, rect.top - 220)
    : Math.min(vh - 240, Math.max(12, rect.top + rect.height + 12));
  const cardLeft = Math.min(vw - cardWidth - 12, Math.max(12, rect.left));

  return (
    <div
      role="dialog"
      aria-modal="true"
      data-testid="onboarding-tour-overlay"
      className="fixed inset-0 z-[1000] pointer-events-auto"
    >
      <div
        className="fixed inset-0 bg-transparent"
        onClick={skipTour}
        aria-hidden="true"
      />
      <div
        className="fixed rounded-[4px] border-2 border-[var(--primary)] shadow-[0_0_0_9999px_rgba(0,0,0,0.55)] pointer-events-none transition-all duration-150"
        style={{
          top: Math.max(0, rect.top - 4),
          left: Math.max(0, rect.left - 4),
          width: rect.width + 8,
          height: rect.height + 8,
        }}
      />
      <div
        className="fixed z-[1001] w-[320px] rounded-[4px] border border-[var(--border)] bg-[var(--bg-elevated)] p-4 shadow-2xl space-y-3"
        style={{ top: cardTop, left: cardLeft }}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium text-[var(--primary)] tabular-nums">
            {t("onboarding.tour.stepCounter", { current: tourStep + 1, total: TOUR_STEPS.length })}
          </span>
          <button
            type="button"
            onClick={skipTour}
            className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-bright)] cursor-pointer"
          >
            {t("onboarding.tour.skip")}
          </button>
        </div>
        <div className="space-y-1">
          <h3 className="text-[14px] font-semibold text-[var(--text-bright)]">
            {t(stepDef.titleKey)}
          </h3>
          <p className="text-[12px] leading-relaxed text-[var(--text-secondary)]">
            {t(stepDef.bodyKey)}
          </p>
        </div>
        <div className="flex items-center justify-between gap-2 pt-1">
          <RhineButton size="compact" disabled={tourStep === 0} onClick={() => { navDirRef.current = "prev"; prevTourStep(); }}>
            {t("onboarding.tour.prev")}
          </RhineButton>
          <RhineButton
            size="compact"
            variant="primary"
            onClick={() => { navDirRef.current = "next"; nextTourStep(TOUR_STEPS.length); }}
          >
            {tourStep + 1 >= TOUR_STEPS.length
              ? t("onboarding.tour.finish")
              : t("onboarding.tour.next")}
          </RhineButton>
        </div>
      </div>
    </div>
  );
};
