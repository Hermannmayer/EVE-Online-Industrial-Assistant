import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import enUS from "./locales/en-US.json";
import zhCN from "./locales/zh-CN.json";

export type AppLanguage = "zh-CN" | "en-US";

export const LANGUAGE_STORAGE_KEY = "eve_ui_language";

export function normalizeLanguage(value: unknown): AppLanguage {
  return String(value || "").toLowerCase().startsWith("en") ? "en-US" : "zh-CN";
}

function cachedLanguage(): AppLanguage {
  try {
    return normalizeLanguage(window.localStorage.getItem(LANGUAGE_STORAGE_KEY));
  } catch {
    return "zh-CN";
  }
}

export const initialLanguage = typeof window === "undefined" ? "zh-CN" : cachedLanguage();

void i18n.use(initReactI18next).init({
  resources: {
    "zh-CN": { translation: zhCN },
    "en-US": { translation: enUS },
  },
  lng: initialLanguage,
  fallbackLng: "zh-CN",
  supportedLngs: ["zh-CN", "en-US"],
  interpolation: { escapeValue: false },
  initAsync: false,
});

export function applyAppLanguage(value: unknown): AppLanguage {
  const language = normalizeLanguage(value);
  if (i18n.resolvedLanguage !== language) void i18n.changeLanguage(language);
  if (typeof document !== "undefined") document.documentElement.lang = language;
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // 存储禁用时仍保持本次会话语言。
  }
  return language;
}

if (typeof document !== "undefined") document.documentElement.lang = initialLanguage;

export default i18n;
