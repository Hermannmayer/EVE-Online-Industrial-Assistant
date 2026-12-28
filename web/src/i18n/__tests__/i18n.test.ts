import { describe, it, expect, vi, beforeEach } from "vitest";

vi.unmock("react-i18next");

describe("i18n normalization, language switching and onboarding locale merge", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("normalizes languages, applies document lang/title, and resolves onboarding keys", async () => {
    const mod = await import("../index");
    expect(mod.normalizeLanguage("en")).toBe("en-US");
    expect(mod.normalizeLanguage("en-GB")).toBe("en-US");
    expect(mod.normalizeLanguage("zh")).toBe("zh-CN");
    expect(mod.normalizeLanguage("zh-TW")).toBe("zh-CN");

    const applied = mod.applyAppLanguage("en-US");
    expect(applied).toBe("en-US");
    expect(window.localStorage.getItem(mod.LANGUAGE_STORAGE_KEY)).toBe("en-US");
    expect(document.documentElement.lang).toBe("en-US");

    await mod.ensureLanguageLoaded("en-US");
    const i18n = mod.default;
    expect(i18n.t("onboarding.checklist.title")).toBe("3-Minute Quick Start");
    expect(i18n.t("onboarding.tour.stepCounter", { current: 1, total: 5 })).toBe("Step 1 / 5");

    mod.applyAppLanguage("zh-CN");
    expect(i18n.t("onboarding.checklist.title")).toBe("3 分钟上手清单");
    expect(document.documentElement.lang).toBe("zh-CN");
  });
});
