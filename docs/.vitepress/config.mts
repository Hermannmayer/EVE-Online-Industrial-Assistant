import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitepress'
import { withMermaid } from 'vitepress-plugin-mermaid'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

function readAppVersion(): string {
  try {
    const versionFile = path.resolve(__dirname, '../../core/version.py')
    const raw = fs.readFileSync(versionFile, 'utf-8')
    const match = raw.match(/^__version__\s*=\s*["']([^"']+)["']/m)
    if (match?.[1]) return match[1]
  } catch {
    // 回退默认版本，避免孤立构建失败
  }
  return '1.0.4'
}

const APP_VERSION = readAppVersion()

// VitePress 配置 — EVE 工业助手 中英双语文档站（莱茵生命设计风格 · 玩家/开发者双轨）
// GitHub Pages 站点根路径为 /EVE-Online-Industrial-Assistant/（仓库名），base 必须匹配
export default withMermaid(
  defineConfig({
    base: '/EVE-Online-Industrial-Assistant/',

    head: [
      ['meta', { name: 'theme-color', content: '#ff6b2b' }],
      ['meta', { name: 'og:type', content: 'website' }],
    ],

    // 构建时自动同步 core/version.py 版本到首页下载按钮（无需每次发版手改 docs/index.md）
    transformPageData(pageData) {
      const actions = pageData.frontmatter?.hero?.actions
      if (Array.isArray(actions)) {
        for (const action of actions) {
          if (
            action &&
            typeof action.link === 'string' &&
            action.link.includes('/releases/latest') &&
            typeof action.text === 'string'
          ) {
            action.text = /\(v\d+\.\d+\.\d+\)/.test(action.text)
              ? action.text.replace(/\(v\d+\.\d+\.\d+\)/, `(v${APP_VERSION})`)
              : `${action.text} (v${APP_VERSION})`
          }
        }
      }
    },

    // 构建时自动同步文档页内莱茵生命档案条版本号（DOC-INDEX // vX.Y.Z、VERSION: vX.Y.Z）
    vite: {
      plugins: [
        {
          name: 'rhine-sync-app-version',
          enforce: 'pre',
          transform(code, id) {
            if (!id.endsWith('.md')) return null
            const updated = code
              .replace(/DOC-INDEX \/\/ v\d+\.\d+\.\d+/g, `DOC-INDEX // v${APP_VERSION}`)
              .replace(/VERSION: v\d+\.\d+\.\d+/g, `VERSION: v${APP_VERSION}`)
            return updated === code ? null : { code: updated, map: null }
          },
        },
      ],
    },

    locales: {
      root: {
        label: '简体中文',
        lang: 'zh-CN',
        title: 'EVE 工业助手',
        description:
          '面向 EVE Online 工业玩家与贸易商的本地开源桌面工作台 — 多区域行情、多层 BOM 制造核算、避险跑商、仓储与可选 AI 参谋',
        themeConfig: {
          siteTitle: 'EVE 工业助手',
          nav: [
            { text: '首页', link: '/' },
            {
              text: '玩家文档',
              items: [
                { text: '项目简介', link: '/guide/intro' },
                { text: '安装与启动', link: '/guide/install' },
                { text: '快速开始', link: '/guide/quickstart' },
                { text: '用户手册总览', link: '/user/overview' },
                { text: '工业制造手册', link: '/user/industry' },
                { text: '常见问题 FAQ', link: '/guide/faq' },
              ],
            },
            {
              text: '开发者文档',
              items: [
                { text: '开发环境搭建', link: '/dev/setup' },
                { text: '系统架构说明', link: '/dev/architecture' },
                { text: '功能链路速查', link: '/dev/flows' },
                { text: 'API 参考', link: '/dev/api-reference' },
                { text: '测试与门禁规范', link: '/dev/testing' },
                { text: '贡献指南', link: '/dev/contribution' },
              ],
            },
            { text: 'EVE 知识库', link: '/eve_wiki_knowledge_base' },
            { text: '更新日志', link: '/guide/changelog' },
            {
              text: '下载客户端',
              link: 'https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest',
            },
          ],
          sidebar: {
            '/guide/': [
              {
                text: '玩家上手指南',
                items: [
                  { text: '项目简介', link: '/guide/intro' },
                  { text: '安装与启动', link: '/guide/install' },
                  { text: '快速开始', link: '/guide/quickstart' },
                  { text: '常见问题 FAQ', link: '/guide/faq' },
                  { text: '更新日志', link: '/guide/changelog' },
                ],
              },
            ],
            '/user/': [
              {
                text: '玩家功能手册',
                items: [
                  { text: '界面总览', link: '/user/overview' },
                  { text: '工业制造', link: '/user/industry' },
                  { text: '物流规划', link: '/user/logistics' },
                  { text: 'BOM 管理', link: '/user/bom' },
                  { text: '精炼计算', link: '/user/refining' },
                  { text: '库存管理', link: '/user/inventory' },
                  { text: '价格与评分', link: '/user/pricing' },
                ],
              },
            ],
            '/dev/': [
              {
                text: '开发者文档',
                items: [
                  { text: '开发环境', link: '/dev/setup' },
                  { text: '任务导航', link: '/dev/task-nav' },
                  { text: '架构说明', link: '/dev/architecture' },
                  { text: '界面结构规范图', link: '/dev/ui-blueprint' },
                  { text: '功能链路速查', link: '/dev/flows' },
                  { text: '数据格式', link: '/dev/data' },
                  { text: '大盘指数口径', link: '/dev/market-index' },
                  { text: '实现说明附录', link: '/dev/implementation-notes' },
                  { text: '模块说明附录', link: '/dev/module-notes' },
                  { text: '数据库 ER 图', link: '/dev/database-er' },
                  { text: '测试与规范', link: '/dev/testing' },
                  { text: '版本管理', link: '/dev/versioning' },
                  { text: '贡献指南', link: '/dev/contribution' },
                  { text: '决策记录', link: '/dev/decisions' },
                  { text: '缺陷台账', link: '/dev/backlog' },
                  { text: 'AI 功能方案', link: '/dev/ai-plan' },
                  { text: 'API 参考', link: '/dev/api-reference' },
                  { text: '审计报告与待办', link: '/dev/audit-report' },
                  { text: '术语表', link: '/dev/glossary' },
                ],
              },
            ],
          },
          outline: { level: [2, 3], label: '本页目录' },
          editLink: {
            pattern: 'https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/edit/main/docs/:path',
            text: '在 GitHub 上编辑本页',
          },
          docFooter: { prev: '上一页', next: '下一页' },
          lastUpdated: { text: '最后更新', formatOptions: { dateStyle: 'short', timeStyle: 'medium' } },
        },
      },

      en: {
        label: 'English',
        lang: 'en-US',
        link: '/en/',
        title: 'EVE Industrial Assistant',
        description:
          'Local-first open-source desktop workbench for EVE Online industrialists & traders — multi-hub pricing, BOM build-vs-buy, gank-avoidance hauling, inventory & optional AI copilot',
        themeConfig: {
          siteTitle: 'EVE Industrial Assistant',
          nav: [
            { text: 'Home', link: '/en/' },
            { text: 'Player Guide', link: '/en/guide/getting-started' },
            { text: 'Feature Manual', link: '/en/user/overview' },
            { text: 'Developers', link: '/en/dev/overview' },
            {
              text: 'Download',
              link: 'https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest',
            },
          ],
          sidebar: {
            '/en/guide/': [
              {
                text: 'Player Guide',
                items: [
                  { text: 'Getting Started & Install', link: '/en/guide/getting-started' },
                  { text: 'Feature Overview', link: '/en/user/overview' },
                ],
              },
            ],
            '/en/user/': [
              {
                text: 'Player Manual',
                items: [
                  { text: 'Feature Overview', link: '/en/user/overview' },
                  { text: 'Getting Started & Install', link: '/en/guide/getting-started' },
                ],
              },
            ],
            '/en/dev/': [
              {
                text: 'Developer Docs',
                items: [{ text: 'Architecture & Local Setup', link: '/en/dev/overview' }],
              },
            ],
          },
          outline: { level: [2, 3], label: 'On this page' },
          editLink: {
            pattern: 'https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/edit/main/docs/:path',
            text: 'Edit this page on GitHub',
          },
          docFooter: { prev: 'Previous', next: 'Next' },
          lastUpdated: { text: 'Last updated', formatOptions: { dateStyle: 'short', timeStyle: 'medium' } },
        },
      },
    },

    themeConfig: {
      search: { provider: 'local' },
      socialLinks: [
        {
          icon: 'github',
          link: 'https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant',
        },
      ],
    },

    mermaidPlugin: {
      class: 'mermaid',
    },

    markdown: {
      lineNumbers: true,
    },
  }),
)
