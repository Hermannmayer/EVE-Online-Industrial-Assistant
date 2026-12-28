import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import commonEn from "./locales/common-en-US.json";
import commonZh from "./locales/common-zh-CN.json";
import contractEn from "./locales/contract-en-US.json";
import contractZh from "./locales/contract-zh-CN.json";
import dialogsEn from "./locales/dialogs-en-US.json";
import dialogsZh from "./locales/dialogs-zh-CN.json";
import enUS from "./locales/en-US.json";
import estimateEn from "./locales/estimate-en-US.json";
import estimateZh from "./locales/estimate-zh-CN.json";
import monitorEn from "./locales/monitor-en-US.json";
import monitorZh from "./locales/monitor-zh-CN.json";
import onboardingEn from "./locales/onboarding-en-US.json";
import onboardingZh from "./locales/onboarding-zh-CN.json";
import tradeEn from "./locales/trade-en-US.json";
import tradeZh from "./locales/trade-zh-CN.json";
import windowsEn from "./locales/windows-en-US.json";
import windowsZh from "./locales/windows-zh-CN.json";
import zhCN from "./locales/zh-CN.json";

export type AppLanguage = "zh-CN" | "en-US";
export type LanguagePreference = "auto" | AppLanguage;

export const LANGUAGE_STORAGE_KEY = "eve_ui_language";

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

export const initialLanguage = typeof window === "undefined" ? "zh-CN" : cachedLanguage();

void i18n.use(initReactI18next).init({
  resources: {
    "zh-CN": { translation: { ...zhCN, ...monitorZh, ...contractZh, ...tradeZh, ...estimateZh, ...dialogsZh, ...windowsZh, ...commonZh, ...onboardingZh } },
    "en-US": { translation: { ...enUS, ...monitorEn, ...contractEn, ...tradeEn, ...estimateEn, ...dialogsEn, ...windowsEn, ...commonEn, ...onboardingEn } },
  },
  lng: initialLanguage,
  fallbackLng: "zh-CN",
  supportedLngs: ["zh-CN", "en-US"],
  interpolation: { escapeValue: false },
  initAsync: false,
});

/** 保存原始语言偏好（auto | zh-CN | en-US）并切换当前实际界面语言。 */
export function applyAppLanguage(value: unknown): AppLanguage {
  const pref = normalizeLanguagePreference(value);
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, pref);
  } catch {
    // 存储禁用时仍保持本次会话语言。
  }
  const language = normalizeLanguage(pref);
  if (i18n.resolvedLanguage !== language) void i18n.changeLanguage(language);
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
