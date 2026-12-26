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
import tradeEn from "./locales/trade-en-US.json";
import tradeZh from "./locales/trade-zh-CN.json";
import windowsEn from "./locales/windows-en-US.json";
import windowsZh from "./locales/windows-zh-CN.json";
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
    "zh-CN": { translation: { ...zhCN, ...monitorZh, ...contractZh, ...tradeZh, ...estimateZh, ...dialogsZh, ...windowsZh, ...commonZh } },
    "en-US": { translation: { ...enUS, ...monitorEn, ...contractEn, ...tradeEn, ...estimateEn, ...dialogsEn, ...windowsEn, ...commonEn } },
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
