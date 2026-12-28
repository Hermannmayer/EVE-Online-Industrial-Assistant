/**
 * 新手引导持久化状态 Store：管理玩法分流、3 分钟上手清单与 5 步聚光灯导览状态。
 */

import { create } from "zustand";
import { apiSend } from "../lib/api";

export const ONBOARDING_STORAGE_KEY = "eve_onboarding_v1";

export type OnboardingPersona = "industry" | "trade" | "contract" | null;
export type OnboardingStepKey = "sync" | "char" | "hangar" | "first_action";

export interface OnboardingPersistedState {
  version: number;
  persona: OnboardingPersona;
  tourOpen: boolean;
  tourStep: number;
  tourCompleted: boolean;
  checklistDismissed: boolean;
  completedSteps: OnboardingStepKey[];
}

const DEFAULT_STATE: OnboardingPersistedState = {
  version: 1,
  persona: null,
  tourOpen: false,
  tourStep: 0,
  tourCompleted: false,
  checklistDismissed: false,
  completedSteps: [],
};

function normalizePersisted(raw: unknown): OnboardingPersistedState | null {
  if (!raw || typeof raw !== "object") return null;
  const parsed = raw as Partial<OnboardingPersistedState>;
  const persona =
    parsed.persona === "industry" || parsed.persona === "trade" || parsed.persona === "contract"
      ? parsed.persona
      : null;
  const completedSteps = Array.isArray(parsed.completedSteps)
    ? parsed.completedSteps.filter(
        (k): k is OnboardingStepKey =>
          k === "sync" || k === "char" || k === "hangar" || k === "first_action"
      )
    : [];
  return {
    version: typeof parsed.version === "number" ? parsed.version : 1,
    persona,
    tourOpen: Boolean(parsed.tourOpen),
    tourStep: typeof parsed.tourStep === "number" && parsed.tourStep >= 0 ? Math.floor(parsed.tourStep) : 0,
    tourCompleted: Boolean(parsed.tourCompleted),
    checklistDismissed: Boolean(parsed.checklistDismissed),
    completedSteps: Array.from(new Set(completedSteps)),
  };
}

function loadState(): OnboardingPersistedState {
  if (typeof window === "undefined") return { ...DEFAULT_STATE };
  try {
    const raw = window.localStorage.getItem(ONBOARDING_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_STATE };
    return normalizePersisted(JSON.parse(raw)) ?? { ...DEFAULT_STATE };
  } catch {
    return { ...DEFAULT_STATE };
  }
}

function saveState(state: OnboardingPersistedState): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(ONBOARDING_STORAGE_KEY, JSON.stringify(state));
  } catch {
    // 忽略隐私模式或配额异常
  }
}

function persistToBackend(state: OnboardingPersistedState): void {
  if (typeof window === "undefined" || typeof fetch !== "function") return;
  void apiSend("PATCH", "/api/system/settings", {
    ui_layout: { "onboarding.state": state },
  }).catch(() => undefined);
}

export interface OnboardingStore extends OnboardingPersistedState {
  setPersona: (persona: OnboardingPersona) => void;
  startTour: (step?: number) => void;
  nextTourStep: (totalSteps: number) => void;
  prevTourStep: () => void;
  skipTour: () => void;
  dismissChecklist: () => void;
  reopenChecklist: () => void;
  markStepCompleted: (step: OnboardingStepKey) => void;
  hydrateFromUiLayout: (uiLayout: Record<string, unknown> | undefined) => void;
  resetOnboarding: () => void;
}

function pickPersisted(s: OnboardingStore): OnboardingPersistedState {
  return {
    version: s.version,
    persona: s.persona,
    tourOpen: s.tourOpen,
    tourStep: s.tourStep,
    tourCompleted: s.tourCompleted,
    checklistDismissed: s.checklistDismissed,
    completedSteps: s.completedSteps,
  };
}

export const useOnboardingStore = create<OnboardingStore>((set, get) => ({
  ...loadState(),

  setPersona: (persona) => {
    set({ persona });
    const next = pickPersisted(get());
    saveState(next);
    persistToBackend(next);
  },

  startTour: (step = 0) => {
    set({ tourOpen: true, tourStep: Math.max(0, Math.floor(step)) });
    saveState(pickPersisted(get()));
  },

  nextTourStep: (totalSteps) => {
    const cur = get().tourStep;
    const finished = cur + 1 >= totalSteps;
    if (finished) {
      set({ tourOpen: false, tourStep: 0, tourCompleted: true });
    } else {
      set({ tourStep: cur + 1 });
    }
    const next = pickPersisted(get());
    saveState(next);
    if (finished) persistToBackend(next);
  },

  prevTourStep: () => {
    set((s) => ({ tourStep: Math.max(0, s.tourStep - 1) }));
    saveState(pickPersisted(get()));
  },

  skipTour: () => {
    set({ tourOpen: false, tourStep: 0, tourCompleted: true });
    const next = pickPersisted(get());
    saveState(next);
    persistToBackend(next);
  },

  dismissChecklist: () => {
    set({ checklistDismissed: true });
    const next = pickPersisted(get());
    saveState(next);
    persistToBackend(next);
  },

  reopenChecklist: () => {
    set({ checklistDismissed: false });
    const next = pickPersisted(get());
    saveState(next);
    persistToBackend(next);
  },

  markStepCompleted: (step) => {
    if (get().completedSteps.includes(step)) return;
    set((s) => ({ completedSteps: [...s.completedSteps, step] }));
    const next = pickPersisted(get());
    saveState(next);
    persistToBackend(next);
  },

  hydrateFromUiLayout: (uiLayout) => {
    const restored = normalizePersisted(uiLayout?.["onboarding.state"]);
    if (!restored) return;
    set({ ...restored });
    saveState(restored);
  },

  resetOnboarding: () => {
    set({ ...DEFAULT_STATE });
    saveState({ ...DEFAULT_STATE });
    persistToBackend({ ...DEFAULT_STATE });
  },
}));
