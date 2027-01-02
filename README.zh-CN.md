<div align="center">

# EVE Online 商人助手

[English](./README.md) | **简体中文**

### 告别折腾 Excel 与卡顿网页站——为新伊甸工业党与贸易商打造的全本地、零订阅开源桌面工作台

[![Release](https://img.shields.io/github/v/release/Hermannmayer/EVE-Online-Industrial-Assistant?label=最新版本&color=ff6b2b&style=flat-square)](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Hermannmayer/EVE-Online-Industrial-Assistant/total?label=总下载量&color=3b82f6&style=flat-square)](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/Hermannmayer/EVE-Online-Industrial-Assistant/ci.yml?branch=main&label=CI&style=flat-square)](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/actions/workflows/ci.yml)
[![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-141820?style=flat-square)](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest)
[![Language](https://img.shields.io/badge/语言-简体中文%20%2F%20English-2a3242?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-Apache%202.0-34d399?style=flat-square)](LICENSE)

[**⬇ 下载 Windows 安装包**](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest) · [**📦 免安装便携版**](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest) · [**📖 在线文档站**](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/) · [**💬 讨论区**](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/discussions) · [**🐛 问题反馈**](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues)

<br />

<!-- 提示：后续可替换为暗/亮双主题拼图或 10 秒核心流程 GIF -->
<img src="docs/public/screenshots/industry.png" alt="EVE Online 商人助手主界面 — 莱茵生命暗色主题" width="100%" />

</div>

## 为什么选择它？（而不是 Excel 或网页小工具）

| 痛点 | 商人助手的解法 |
| --- | --- |
| **网页站卡顿、收费或断连** | **纯本地桌面算力**：内置 SQLite + DuckDB 分析引擎，几十万条市场行情毫秒级筛选，无任何订阅费或自营云端。 |
| **装软件还得配 Python / 挂梯子** | **开箱即用**：内置完整 SDE 静态种子库，首次启动通过多条国内加速镜像自动恢复去重图标包（失败可回退逐个拉取），双击安装即可开算。 |
| **网页工具切回游戏极不顺手** | **游戏叠加置顶小窗**：采购清单、可制造筛选、交易车、AI 助手均可独立拆窗置顶，切回 EVE 边看边一键多买。 |
| **只算单步利润，实操对不上账** | **完整工业闭环**：从蓝图绑定、多层 BOM 自制/外购决策、税费与系统系数、采购缺口到完工入库成本一条龙核算。 |

## 按你的游戏日常，看看它能帮你干什么

### 1. 工业制造全闭环：从“造什么最赚”到“一键多买”

不只是算一张蓝图，而是把整条产线管起来：

- **多层 BOM 自动拆解**：自动对比每一级中间产物的「自制成本 vs 市场直购」，直观标出红绿差价与最优路线。
- **真实利润与时薪建模**：结合角色技能、蓝图 ME/TE、建筑与插槽加成、系统成本指数与税率，算出真实的净利、利润率与 ISK/小时。
- **库存与蓝图占用管理**：直接绑定你的 BPO/BPC 库存（防止同一张 BPC 被多条产线重复占用），自动扣除已有原料，一键汇总缺口并复制为游戏 **Multibuy（批量购买）** 格式。
- **多线排产与甘特图**：清晰掌握产线槽位、开工门禁、部分开工、拆解与完工入库加权成本。

<!-- 推荐后续替换为带局部放大框的 BOM 自制/外购差价特写图 -->
<table>
  <tr>
    <td width="50%"><img src="docs/public/screenshots/manufacturable.png" alt="可制造利润筛选" /><br /><sub><b>全星系可制造筛选</b>：按净利、利润率、日成交额快速挖出高收益蓝图</sub></td>
    <td width="50%"><img src="docs/public/screenshots/industry-gantt.png" alt="产线甘特图排产" /><br /><sub><b>产线甘特图与排产</b>：直观追踪并行槽位、完工时间与原料覆盖度</sub></td>
  </tr>
</table>

### 2. 五大贸易中心、避险跑商与合约快评

- **多星域行情与异动监测**：一屏对比吉他（Jita）等五大贸易中心实时盘口、K 线走势、历史成交额与关注清单异动提醒。
- **快递安全路由（避险绕行）**：内置完整星门图，支持纯高安、最短路与安全捷径三档路由，自动识别并惩罚绕开低安与近 1 小时高损强暴星系。
- **站内倒卖与合约估值**：自动筛选高流动性价差机会；游戏内任意复制资产/合同列表粘贴即可毫秒级多星域估值。

<!-- 推荐后续替换为带局部放大框的快递避险路由与盘口差价特写图 -->
<table>
  <tr>
    <td width="50%"><img src="docs/public/screenshots/trade.png" alt="跨区贸易与跑商" /><br /><sub><b>行情与跨区套利</b>：多贸易中心价差、流动性评分与交易车</sub></td>
    <td width="50%"><img src="docs/public/screenshots/contract.png" alt="合同市场筛选与估值" /><br /><sub><b>合同筛选与资产快评</b>：批量拉取、多星域估值与物品明细透视</sub></td>
  </tr>
</table>

### 3. 多机库仓储、莱茵生命双主题与可选 AI 参谋

- **多机库库存与钱包导入**：支持角色/军团机库分类管理、加权平均成本核算、钱包采购记录导入与资产快照。
- **莱茵生命（Rhine Lab）双主题 + 完整中英双语**：内置深炭黑 / 暖米白实验室双主题与 4 套强调色，支持运行时一键切换简体中文 / English。
- **独立置顶工具窗 + 可选 AI 助手**：支持把常用工具窗置顶悬浮在游戏一侧；未配置 AI 时 100% 功能可离线使用，接入你自己的模型 API 后可用自然语言查库存、问利润、生成结构化研判提案。

<table>
  <tr>
    <td width="50%"><img src="docs/public/screenshots/storage.png" alt="多机库仓储与蓝图库" /><br /><sub><b>多机库仓储与蓝图管理</b>：加权成本追踪、蓝图库存与一键核对</sub></td>
    <td width="50%"><img src="docs/public/screenshots/storage-ai.png" alt="独立置顶窗口与可选 AI 助手" /><br /><sub><b>独立置顶窗与可选 AI 参谋</b>：边玩游戏边查账，支持多协议模型</sub></td>
  </tr>
</table>

## 3 步快速上手

1. **下载安装包**：前往 [GitHub Releases 最新版本](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest)，下载 Windows 安装器 `EVE-Industrial-Assistant-*-x64.exe`（免 UAC 每用户安装，覆盖升级保留全部数据），或免安装便携版 `*-portable.zip`。
2. **双击启动初始化**：软件内置完整 SDE 种子库，首次启动自动经镜像拉取去重图标包并完成初始化即可直接离线算账，**无需登录 EVE 账号也能先体验全部公共市场与制造计算**。
3. **按需绑定 ESI（可选）**：需要自动同步角色蓝图、资产、钱包与订单时，在设置中通过 EVE 官方 OAuth 授权即可。

> [!NOTE]
> **关于 Windows SmartScreen 提示**：本项目完全开源且所有发行包均由 GitHub Actions 公开自动构建（Release 页附 `SHA256SUMS.txt` 可核验）。因个人开源项目未购买商业 EV 代码签名证书，首次运行若弹出「Windows 已保护你的电脑」，点击 **「更多信息」→「仍要运行」** 即可。详情见 [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md)。

## 安全、隐私与 EULA 说明

- **100% 本地优先（Local-first）**：所有库存、计划、蓝图、行情与 ESI Token 均仅保存在本机 `userData` 目录，**无自营云端服务器，不收集任何玩家数据**。
- **合规官方接口**：仅调用 EVE Online 官方 OAuth 与公开 ESI 接口，未配置 AI 模型时无任何第三方数据外发；配置 AI 后仅在你主动提问时与所选模型服务商通信。
- **开源透明可验证**：全部源码与打包工作流（`.github/workflows/release.yml`）公开透明，支持自行从源码构建。
- **社区工具声明**：EVE Online、CCP、ESI 及相关名称与图标归其权利人所有；本项目为独立社区开源工具，与 CCP Games 无隶属关系，所有价格与利润结果仅供决策参考。

## 在线文档与支持

- **普通玩家**：[安装与启动](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/guide/install) · [快速开始](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/guide/quickstart) · [工业制造手册](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/user/industry) · [常见问题 FAQ](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/guide/faq)
- **开发者**：[开发环境搭建](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/dev/setup) · [系统架构](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/dev/architecture) · [贡献指南](CONTRIBUTING.md)

<details>
<summary><b>🛠 开发者通道：技术栈、本地联调与从源码打包</b>（点击展开）</summary>

### 架构速览

- **桌面壳**：Electron（`desktop-electron/`，零业务逻辑极薄壳，总行数 ≤ 1,500）+ 嵌入式 Python Sidecar（`python-build-standalone`）
- **前端**：React 19 + TypeScript + Tailwind CSS v4 + TanStack Query/Virtual + ECharts（`web/`）
- **后端与存储**：FastAPI（`api/`）+ 纯公式领域层（`domain/`）+ 业务服务（`services/`）+ 4 库分离 SQLite（`reference` / `blueprint` / `market` / `user`）+ DuckDB Parquet 历史分析

### 本地开发与验收

环境要求：Python 3.12+、[uv](https://docs.astral.sh/uv/)、Node.js 22+。

```bash
git clone https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant.git
cd EVE-Online-Industrial-Assistant

# 安装依赖并构建前端与桌面壳
uv sync --dev
cd web && npm ci && npm run build && cd ..
cd desktop-electron && npm ci && npm run build && cd ..

# 启动全栈联调（Vite + Electron + FastAPI Sidecar）
cd desktop-electron && npm run dev
```

常用门禁检查：

```bash
uv run ruff check .
uv run mypy . --ignore-missing-imports
uv run python scripts/check_version.py
uv run python scripts/check_docs_links.py
uv run python scripts/check_i18n_keys.py
```

详细架构、数据流与 PR 规范请参阅 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [在线开发者文档](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/dev/setup)。

</details>

## 许可证

基于 [Apache License 2.0](LICENSE) 开源。如果这个工具帮你在新伊甸省下了算账的时间，欢迎点一颗 ⭐ Star 支持！
