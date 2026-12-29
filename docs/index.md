---
layout: home
hero:
  name: EVE 工业助手
  text: 新伊甸工业与贸易桌面工作台
  tagline: 本地优先 · 多层 BOM 自制/外购核算 · 五大商区行情与避险跑商 · 独立浮窗与可选 AI 参谋
  actions:
    - theme: brand
      text: 下载客户端 (v1.0.4)
      link: https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest
    - theme: alt
      text: 玩家快速上手
      link: /guide/quickstart
    - theme: alt
      text: 开发者文档
      link: /dev/setup
features:
  - icon: 🏭
    title: 多层 BOM 与自制/外购决策
    details: 递归展开 T1/T2/T3 与反应原料树，计入系统成本指数、建筑 ME/TE、税率与安装费，附带产线甘特图与齐套开工面板。
  - icon: 📈
    title: 五大商区行情与避险跑商
    details: 吉他、艾玛、多迪谢、伦斯、赫克全量挂单实时拉取，支持体积利润率测算、多跳避险规划与价格异动监控。
  - icon: 🗂️
    title: 仓储估价、合同核验与浮窗联动
    details: 粘贴游戏内资产一键估价、筛选高价物品合同、支持窗口拆出置顶与剪贴板联动，双屏/单屏切换零打断。
  - icon: 🛰️
    title: 离线可用与完全本地化
    details: 首次启动自动导入内置 SDE 种子库，无需注册账号；不绑 ESI 也能算单查价，资产、配方与 API Key 全部留在本地。
  - icon: 🎨
    title: 莱茵生命双主题工业界面
    details: 内置莱茵生命暗色终端与暖白实验档案纸浅色主题，支持中英双语切换、键盘快捷键与系统托盘常驻。
  - icon: 🤖
    title: 可选 BYOK AI 工业参谋
    details: 可按需接入自带模型 Key，基于本地行情与仓单数据辅助分析造价异常、利润瓶颈与采买清单；不配置也能 100% 使用核心功能。
---

<div class="rhine-meta-bar">
  <span>DOC-INDEX // v1.0.4</span>
  <span>TRACK: PLAYER &amp; DEVELOPER</span>
  <span>THEME: RHINE LAB DUAL</span>
  <span>LOCALE: ZH-CN / EN-US</span>
</div>

## 选择你的阅读轨道

本站同时服务 **EVE 工业/贸易玩家** 与 **参与二次开发或研究架构的开发者**。你可以按身份直接进入对应入口：

<div class="rhine-track-grid">

<div class="rhine-track-card">

<span class="rhine-track-badge">TRACK 01 · PLAYER</span>

### 玩家上手与功能手册

只想下载使用、算造价、查行情、做排产或排查 Windows 启动问题，从这里进入即可，无需接触任何代码。

- [安装与首次启动](/guide/install) — 安装版/绿色便携版区别、SmartScreen 放行与离线 SDE 初始化
- [五分钟快速开始](/guide/quickstart) — 从查价、拉 BOM 到完成第一笔制造利润核算
- [界面总览与浮窗联动](/user/overview) — 主工作台布局、独立拆窗置顶与主题/语言切换
- [工业制造与甘特图](/user/industry) — 蓝图搜索、多层 BOM、自制/外购对比与开工监控
- [物流规划与避险跑商](/user/logistics) — 五大商区差价、装货体积与安全路径核算
- [常见问题 FAQ](/guide/faq) — 端口占用、ESI 授权、代理网络与数据备份

</div>

<div class="rhine-track-card">

<span class="rhine-track-badge">TRACK 02 · DEVELOPER</span>

### 开发者架构与工程规范

面向想本地拉起前后端、提交 PR、研究 Electron + FastAPI Sidecar 架构或查看数据库结构的开发者。

- [开发环境搭建](/dev/setup) — `uv` + Node.js 环境初始化与本地前后端联调
- [系统架构说明](/dev/architecture) — Electron 壳、Python Sidecar、4 库分离 SQLite 与 DuckDB 分析层
- [功能链路速查](/dev/flows) — 核心业务从 UI 到后端服务与数据库的数据流
- [测试与质量门禁](/dev/testing) — 架构门禁、冷启动测试、打包自检与提交前验收
- [API 参考与 ER 图](/dev/api-reference) — 函数级文档索引与 [数据库 ER 图](/dev/database-er)
- [贡献指南](/dev/contribution) — 分支规范、代码红线与文档同步要求

</div>

</div>

## 知识库与版本动态

- [EVE 工业知识库](/eve_wiki_knowledge_base) — SDE 字段口径、制造/精炼公式验证记录与游戏机制速查
- [更新日志](/guide/changelog) — 从早期版本到 **v1.0.4** 的完整变更与发布记录
- [项目简介](/guide/intro) — 为什么做成重型本地桌面工作台而非纯网页工具
