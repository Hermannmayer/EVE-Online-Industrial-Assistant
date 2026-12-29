import DefaultTheme from 'vitepress/theme'
import type { Theme } from 'vitepress'
import './rhine.css'

const STORAGE_KEY = 'eve-docs-lang-pref'
const BASE = '/EVE-Online-Industrial-Assistant/'
const BOT_UA_RE = /bot|crawl|spider|slurp|mediapartners|facebookexternalhit|bingpreview|lighthouse/i

function isZhRootHome(pathname: string): boolean {
  return pathname === BASE || pathname === `${BASE}index.html` || pathname === '/' || pathname === '/index.html'
}

function getPreferredLang(): string {
  const langs = Array.isArray(navigator.languages) && navigator.languages.length > 0
    ? navigator.languages
    : [navigator.language]
  return String(langs[0] || '').toLowerCase()
}

function setupLocaleRedirect(): void {
  if (typeof window === 'undefined' || typeof document === 'undefined') return

  // 记录用户通过顶栏语言菜单进行的手动切换，后续访问不再自动跳转
  document.addEventListener(
    'click',
    (event) => {
      const target = event.target as HTMLElement | null
      const link = target?.closest?.('.VPNavBarTranslations a, .VPNavScreenTranslations a') as HTMLAnchorElement | null
      if (!link) return
      const href = link.getAttribute('href') || ''
      try {
        window.localStorage.setItem(STORAGE_KEY, href.includes('/en/') ? 'en' : 'zh')
      } catch {
        // 隐私模式禁用 storage 时静默跳过
      }
    },
    true,
  )

  // 放行搜索引擎爬虫，保证中英文首页均可被正常收录
  if (BOT_UA_RE.test(navigator.userAgent || '')) return

  // 仅在根首页首次访问时触发，不对 /dev/*、/guide/* 等深链强跳
  if (!isZhRootHome(window.location.pathname)) return

  let savedPref: string | null = null
  try {
    savedPref = window.localStorage.getItem(STORAGE_KEY)
  } catch {
    return
  }
  if (savedPref) return

  const primaryLang = getPreferredLang()
  if (primaryLang && !primaryLang.startsWith('zh')) {
    try {
      window.localStorage.setItem(STORAGE_KEY, 'auto-en')
    } catch {
      // ignore
    }
    const targetPrefix = window.location.pathname.startsWith(BASE) ? BASE : '/'
    window.location.replace(`${targetPrefix}en/${window.location.search}${window.location.hash}`)
  }
}

export default {
  extends: DefaultTheme,
  enhanceApp() {
    setupLocaleRedirect()
  },
} satisfies Theme
