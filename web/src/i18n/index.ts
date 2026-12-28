import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import commonZh from "./locales/common-zh-CN.json";
import contractZh from "./locales/contract-zh-CN.json";
import dialogsZh from "./locales/dialogs-zh-CN.json";
import estimateZh from "./locales/estimate-zh-CN.json";
import monitorZh from "./locales/monitor-zh-CN.json";
import onboardingZh from "./locales/onboarding-zh-CN.json";
import tradeZh from "./locales/trade-zh-CN.json";
import windowsZh from "./locales/windows-zh-CN.json";
import zhCN from "./locales/zh-CN.json";

export type AppLanguage = "zh-CN" | "en-US";
export type LanguagePreference = "auto" | AppLanguage;

export const LANGUAGE_STORAGE_KEY = "eve_ui_language";

let englishLoaded = false;
let englishLoadPromise: Promise<void> | null = null;

/** 检测浏览器/操作系统首选语言，以 zh 开头返回 zh-CN，否则返回 en-US。 */
export function detectSystemLanguage(): AppLanguage {
  if (typeof navigator === "undefined") return "zh-CN";
  const raw = String(navigator.languages?.[0] || navigator.language || "").trim().toLowerCase();
  return raw.startsWith("zh") ? "zh-CN" : "en-US";
}

/** 读取本地缓存的语言偏好设置（未配置或非法值回退为 auto）。 */
export function getStoredLanguagePreference(): LanguagePreference {
  try {
    const raw = window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
    if (raw === "zh-CN" || raw === "en-US") return raw;
  } catch {
    // 存储不可用时回退跟随系统。
  }
  return "auto";
}

function normalizeLanguagePreference(value: unknown): LanguagePreference {
  const s = String(value || "").trim();
  if (!s || s === "auto") return "auto";
  if (s.toLowerCase().startsWith("en")) return "en-US";
  return "zh-CN";
}

/** 将语言偏好或语言码解析为实际应用的界面语言。 */
export function normalizeLanguage(value: unknown): AppLanguage {
  const s = String(value || "").trim();
  if (!s || s === "auto") return detectSystemLanguage();
  return s.toLowerCase().startsWith("en") ? "en-US" : "zh-CN";
}

function cachedLanguage(): AppLanguage {
  return normalizeLanguage(getStoredLanguagePreference());
}

/** 按需异步加载英文资源包并注册到 i18next，减小默认中文首包体积。 */
export async function ensureLanguageLoaded(language: AppLanguage): Promise<void> {
  if (language !== "en-US" || englishLoaded) return;
  if (!englishLoadPromise) {
    englishLoadPromise = Promise.all([
      import("./locales/en-US.json"),
      import("./locales/monitor-en-US.json"),
      import("./locales/contract-en-US.json"),
      import("./locales/trade-en-US.json"),
      import("./locales/estimate-en-US.json"),
      import("./locales/dialogs-en-US.json"),
      import("./locales/windows-en-US.json"),
      import("./locales/common-en-US.json"),
      import("./locales/onboarding-en-US.json"),
    ])
      .then(
        ([
          enUS,
          monitorEn,
          contractEn,
          tradeEn,
          estimateEn,
          dialogsEn,
          windowsEn,
          commonEn,
          onboardingEn,
        ]) => {
          const merged = {
            ...enUS.default,
            ...monitorEn.default,
            ...contractEn.default,
            ...tradeEn.default,
            ...estimateEn.default,
            ...dialogsEn.default,
            ...windowsEn.default,
            ...commonEn.default,
            ...onboardingEn.default,
          };
          i18n.addResourceBundle("en-US", "translation", merged, true, true);
          englishLoaded = true;
        }
      )
      .catch((err) => {
        englishLoadPromise = null;
        throw err;
      });
  }
  await englishLoadPromise;
}

export const initialLanguage = typeof window === "undefined" ? "zh-CN" : cachedLanguage();

void i18n.use(initReactI18next).init({
  resources: {
    "zh-CN": {
      translation: {
        ...zhCN,
        ...monitorZh,
        ...contractZh,
        ...tradeZh,
        ...estimateZh,
        ...dialogsZh,
        ...windowsZh,
        ...commonZh,
        ...onboardingZh,
      },
    },
  },
  lng: "zh-CN",
  fallbackLng: "zh-CN",
  supportedLngs: ["zh-CN", "en-US"],
  interpolation: { escapeValue: false },
  initAsync: false,
});

if (initialLanguage === "en-US") {
  void ensureLanguageLoaded("en-US")
    .then(() => {
      if (i18n.resolvedLanguage !== "en-US") void i18n.changeLanguage("en-US");
    })
    .catch(() => {
      // 加载失败时保持回退中文资源，不阻塞应用启动。
    });
}

/** 保存原始语言偏好（auto | zh-CN | en-US）并切换当前实际界面语言。 */
export function applyAppLanguage(value: unknown): AppLanguage {
  const pref = normalizeLanguagePreference(value);
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, pref);
  } catch {
    // 存储禁用时仍保持本次会话语言。
  }
  const language = normalizeLanguage(pref);
  if (language === "en-US" && !englishLoaded) {
    void ensureLanguageLoaded("en-US")
      .then(() => {
        if (i18n.resolvedLanguage !== "en-US") void i18n.changeLanguage("en-US");
      })
      .catch(() => {
        // 加载失败时保持当前语言。
      });
  } else if (i18n.resolvedLanguage !== language) {
    void i18n.changeLanguage(language);
  }
  if (typeof document !== "undefined") document.documentElement.lang = language;
  return language;
}

/** 按当前语言同步浏览器标题与 html lang，供启动与语言切换时调用。 */
function syncDocumentLanguage(): void {
  if (typeof document === "undefined") return;
  document.title = `${i18n.t("app.title")} ${i18n.t("app.subtitle")}`;
  document.documentElement.lang = normalizeLanguage(i18n.resolvedLanguage);
}

i18n.on("languageChanged", syncDocumentLanguage);

if (typeof document !== "undefined") syncDocumentLanguage();

if (typeof document !== "undefined") document.documentElement.lang = initialLanguage;

export default i18n;
