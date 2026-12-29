/**
 * 宣传片中英双语文案配置（占位骨架 — 直接修改本文件即可替换最终分镜大字与旁白文本）。
 */

export type PromoLang = "zh" | "en";

export interface SceneCopy {
  badge: string;
  headline: string;
  subtitle: string;
  voiceover: string;
}

export interface PromoCopy {
  brand: string;
  repoUrl: string;
  docsUrl: string;
  licenseBadge: string;
  scenes: {
    intro: SceneCopy;
    setup: SceneCopy & { metrics: [string, string, string] };
    manufacturing: SceneCopy;
    market: SceneCopy;
    themes: SceneCopy;
    outro: SceneCopy & { cta: string };
  };
}

export const PROMO_COPY: Record<PromoLang, PromoCopy> = {
  zh: {
    brand: "EVE Online 工业助手",
    repoUrl: "github.com/Hermannmayer/EVE-Online-Industrial-Assistant",
    docsUrl: "hermannmayer.github.io/EVE-Online-Industrial-Assistant",
    licenseBadge: "Apache 2.0 免费开源",
    scenes: {
      intro: {
        badge: "RL-IND // v1.0.4",
        headline: "还在用 Excel 算 T2 利润？",
        subtitle: "为新伊甸工业党打造的开源本地桌面工作台",
        voiceover: "还在用 Excel 算 T2 利润？EVE 工业助手，为新伊甸工业党打造的开源桌面工作台。",
      },
      setup: {
        badge: "01 // ZERO SETUP",
        headline: "双击安装，开箱即算",
        subtitle: "内置 SDE 静态种子库 · 免配置 Python · 本地零隐私上传",
        voiceover: "无需配置 Python，内置完整 SDE 种子包，双击安装即刻开算。",
        metrics: ["内置 SDE 种子", "中英双语界面", "100% 本地优先"],
      },
      manufacturing: {
        badge: "02 // MANUFACTURING",
        headline: "多层 BOM 与利润精准建模",
        subtitle: "BPO/BPC 绑定防冲突 · 净利/时薪 · 一键 Multibuy 缺口清单",
        voiceover: "多层 BOM 自动拆解，蓝图 ME/TE 与税率精准建模，利润与缺口一目了然。",
      },
      market: {
        badge: "03 // MARKET & HAULING",
        headline: "五贸易中心与安全避险跑商",
        subtitle: "实时盘口监控 · 快递低安/高危绕行 · 合约快评",
        voiceover: "五大贸易中心行情、安全避险快递路由、合约与估值一站搞定。",
      },
      themes: {
        badge: "04 // DESKTOP ERGONOMICS",
        headline: "莱茵生命暗/亮双主题与置顶小窗",
        subtitle: "独立工具窗悬浮游戏侧边 · 边看边买更高效",
        voiceover: "莱茵生命暗亮双主题，独立置顶小窗，切回游戏边看边买。",
      },
      outro: {
        badge: "05 // OPEN SOURCE",
        headline: "完全免费开源，欢迎 Star 支持",
        subtitle: "支持 Windows 安装版与免安装便携版",
        voiceover: "完全免费开源，支持中文与英文，立即前往 GitHub 下载体验。",
        cta: "前往 GitHub Releases 下载最新版",
      },
    },
  },
  en: {
    brand: "EVE Online Industrial Assistant",
    repoUrl: "github.com/Hermannmayer/EVE-Online-Industrial-Assistant",
    docsUrl: "hermannmayer.github.io/EVE-Online-Industrial-Assistant/en/",
    licenseBadge: "Apache 2.0 Open Source",
    scenes: {
      intro: {
        badge: "RL-IND // v1.0.4",
        headline: "Still tracking T2 margins in spreadsheets?",
        subtitle: "A local-first, open-source desktop workbench for New Eden",
        voiceover: "Still tracking T2 margins in spreadsheets? Meet EVE Industrial Assistant.",
      },
      setup: {
        badge: "01 // ZERO SETUP",
        headline: "Install and launch in seconds",
        subtitle: "Bundled SDE seed database · No Python setup · Local-first privacy",
        voiceover: "Zero Python setup. Bundled SDE seed database — install and launch in seconds.",
        metrics: ["Bundled SDE Seed", "Bilingual EN / CN", "100% Local-First"],
      },
      manufacturing: {
        badge: "02 // MANUFACTURING",
        headline: "Multi-tier BOM & true margin math",
        subtitle: "BPO/BPC binding · Net ISK/hr · Instant Multibuy shortages",
        voiceover: "Full multi-tier BOM breakdown, blueprint ME/TE modeling, and instant shortage lists.",
      },
      market: {
        badge: "03 // MARKET & HAULING",
        headline: "5-hub market & gank-avoidance routing",
        subtitle: "Order depth · Safer courier routes · Instant contract appraisals",
        voiceover: "Multi-hub market tracking, gank-avoidance courier routing, contracts and appraisals in one place.",
      },
      themes: {
        badge: "04 // DESKTOP ERGONOMICS",
        headline: "Rhine Lab themes & always-on-top windows",
        subtitle: "Pop out procurement, trade cart, or optional AI alongside EVE",
        voiceover: "Rhine Lab Dark and Light themes, with always-on-top tool windows built for overlay play.",
      },
      outro: {
        badge: "05 // OPEN SOURCE",
        headline: "Free & open-source forever",
        subtitle: "Windows Inno Setup installer & portable ZIP available",
        voiceover: "Free and open-source under Apache 2.0. Download on GitHub today.",
        cta: "Download from GitHub Releases",
      },
    },
  },
};
