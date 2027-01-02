<div align="center">

# EVE Online Industrial Assistant

**English** | [简体中文](./README.zh-CN.md)

### Ditch fragile spreadsheets and laggy web tools — a local-first, zero-subscription open-source desktop workbench for EVE Online industrialists & traders

[![Release](https://img.shields.io/github/v/release/Hermannmayer/EVE-Online-Industrial-Assistant?label=Latest%20Release&color=ff6b2b&style=flat-square)](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Hermannmayer/EVE-Online-Industrial-Assistant/total?label=Downloads&color=3b82f6&style=flat-square)](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases)
[![CI](https://img.shields.io/github/actions/workflow/status/Hermannmayer/EVE-Online-Industrial-Assistant/ci.yml?branch=main&label=CI&style=flat-square)](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/actions/workflows/ci.yml)
[![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-141820?style=flat-square)](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest)
[![Language](https://img.shields.io/badge/UI-English%20%2F%20%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-2a3242?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-Apache%202.0-34d399?style=flat-square)](LICENSE)

[**⬇ Download Windows Installer**](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest) · [**📦 Portable ZIP**](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest) · [**📖 Documentation**](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/en/) · [**💬 Discussions**](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/discussions) · [**🐛 Report an Issue**](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues)

<br />

<!-- Tip: Can be replaced with a Dark/Light split hero image or 10s looping GIF -->
<img src="docs/public/screenshots/en/industry.png" alt="EVE Online Industrial Assistant — Rhine Lab Dark Theme" width="100%" />

</div>

## Why Switch from Spreadsheets or Web Calculators?

| Common Pain Point | How EVE Industrial Assistant Solves It |
| --- | --- |
| **Laggy web apps, paywalls, or dead servers** | **100% Local Engine**: Built-in SQLite + DuckDB analytics scan hundreds of thousands of market rows in milliseconds — zero subscriptions, zero third-party backend. |
| **Painful setup or Python dependency hell** | **Ready Out of the Box**: Ships with a bundled SDE seed database; deduplicated icon packs auto-restore from mirrors on first run (with per-icon fallback). Double-click to install and start calculating in seconds. |
| **Alt-tabbing between EVE and browser tabs** | **Always-on-Top Tool Windows**: Pop out Procurement Lists, Manufacturable Scanner, Trade Cart, or AI Assistant right alongside your EVE client for effortless Multibuy. |
| **Disconnected single-step calculators** | **End-to-End Industry Loop**: Blueprint binding, multi-tier BOM build-vs-buy, taxes & system cost indices, shortage aggregation, and weighted inventory costing in one place. |

## Built Around Real New Eden Workflows

### 1. End-to-End Manufacturing: From "What's Profitable?" to One-Click Multibuy

- **Multi-Tier BOM Build-vs-Buy**: Automatically expands nested components and compares build cost against live market prices so you immediately see what to build and what to buy.
- **Accurate Net Profit & ISK/Hour**: Models character skills, BPO/BPC ME & TE, structure & rig bonuses, system cost indices, broker fees, and sales tax.
- **Blueprint & Inventory Tracking**: Bind actual BPO/BPC copies (preventing double-allocation of BPCs across active lines), deduct on-hand materials, and copy missing inputs straight into EVE's **Multibuy** window.
- **Parallel Line Scheduling & Gantt View**: Track active slots, start gates, partial runs, and weighted cost upon completion.

<table>
  <tr>
    <td width="50%"><img src="docs/public/screenshots/en/manufacturable.png" alt="Manufacturable Profit Scanner" /><br /><sub><b>Manufacturable Scanner</b>: Filter profitable blueprints by net margin, ISK/hr, and daily volume</sub></td>
    <td width="50%"><img src="docs/public/screenshots/en/industry-gantt.png" alt="Production Gantt Schedule" /><br /><sub><b>Production Gantt & Slots</b>: Monitor parallel lines, finish times, and material coverage</sub></td>
  </tr>
</table>

### 2. Multi-Hub Market, Gank-Avoidance Hauling & Contract Appraisal

- **5-Hub Market Intelligence**: Compare Jita, Amarr, Dodixie, Rens, and Hek orderbooks, price history charts, turnover, and watchlist alerts side by side.
- **Gank-Avoidance Courier Routing**: Built-in stargate graph with Highsec, Shortest, and Safe Shortcut modes that penalize lowsec choke points and recent 1h high-kill gank systems.
- **Station Trading & Instant Appraisal**: Scan hub spreads and liquidity, or paste raw EVE inventories/contracts for instant multi-region valuation.

<table>
  <tr>
    <td width="50%"><img src="docs/public/screenshots/en/trade.png" alt="Cross-Region Arbitrage & Trade" /><br /><sub><b>Cross-Region Trade & Arbitrage</b>: Hub spreads, liquidity scores, and trade cart</sub></td>
    <td width="50%"><img src="docs/public/screenshots/en/contract.png" alt="Contract Scanner & Appraisal" /><br /><sub><b>Contract Scanner & Valuation</b>: Multi-region appraisal and item breakdown</sub></td>
  </tr>
</table>

### 3. Multi-Hangar Storage, Dual Themes & Optional AI Copilot

- **Hangar & Wallet Integration**: Organize personal/corp hangars, track weighted average material cost, import wallet purchases, and take asset snapshots.
- **Rhine Lab Dark & Light Themes + Bilingual UI**: Crisp industrial dark and warm-paper light themes with 4 accent colors and instant English / Simplified Chinese switching.
- **Always-on-Top Popouts & Optional AI**: Every calculation works **100% offline with no AI configured**. Optionally connect your own LLM API for natural-language inventory queries and structured profit analysis.

<table>
  <tr>
    <td width="50%"><img src="docs/public/screenshots/en/storage.png" alt="Hangar Inventory & Blueprints" /><br /><sub><b>Multi-Hangar & Blueprint Library</b>: Weighted cost tracking and BPO/BPC management</sub></td>
    <td width="50%"><img src="docs/public/screenshots/en/storage-ai.png" alt="Popout Windows & Optional AI Assistant" /><br /><sub><b>Popout Windows & Optional AI</b>: Keep tool windows on top while playing</sub></td>
  </tr>
</table>

## Get Started in 3 Steps

1. **Download**: Grab `EVE-Industrial-Assistant-*-x64.exe` (per-user Inno Setup installer, no UAC prompt, preserves user data on upgrade) or the portable `*-portable.zip` from [GitHub Releases](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest).
2. **Launch**: The bundled SDE seed initializes locally in seconds, and deduplicated icon packs auto-download via mirrors (with per-icon fallback). **No EVE login is required** to explore public market data and manufacturing math.
3. **Optional ESI Link**: Authorize via official EVE SSO in Settings whenever you want automatic blueprint, asset, wallet, and order sync.

> [!NOTE]
> **Windows SmartScreen Notice**: All releases are open-source and automatically built by GitHub Actions (verify checksums via `SHA256SUMS.txt` on the Releases page). Because this community project does not hold a commercial EV code-signing certificate, Windows may show *"Windows protected your PC"* on first launch — click **More info → Run anyway**. See [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md).

## Privacy, Security & EULA

- **Local-First by Design**: All SQLite/DuckDB databases and ESI tokens stay strictly on your machine. There is **no project-operated cloud backend** and zero telemetry.
- **Official ESI Only**: Uses standard EVE Online OAuth and public ESI endpoints. No data leaves your PC for AI unless you explicitly configure a model provider and send a prompt.
- **Transparent Builds**: Full source code and `.github/workflows/release.yml` are public and reproducible.
- **Disclaimer**: EVE Online, CCP, and ESI are trademarks of CCP hf. This is an independent community open-source tool not affiliated with CCP Games. Market prices and profit estimates are decision aids only.

## Documentation

- **For Players**: [Getting Started](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/en/guide/getting-started) · [Feature Overview](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/en/user/overview) · [Releases](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest)
- **For Developers**: [Developer Overview](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/en/dev/overview) · [Contributing Guide](CONTRIBUTING.md)

<details>
<summary><b>🛠 For Developers: Tech Stack, Local Dev & Building from Source</b> (click to expand)</summary>

### Architecture

- **Desktop Shell**: Thin zero-business Electron shell (`desktop-electron/`, ≤ 1,500 lines) managing an embedded Python Sidecar (`python-build-standalone`)
- **Frontend**: React 19 + TypeScript + Tailwind CSS v4 + TanStack Query/Virtual + ECharts (`web/`)
- **Backend & Storage**: FastAPI (`api/`) + pure domain formulas (`domain/`) + domain services (`services/`) + 4-DB SQLite (`reference` / `blueprint` / `market` / `user`) + DuckDB Parquet history store

### Local Setup

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node.js 22+.

```bash
git clone https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant.git
cd EVE-Online-Industrial-Assistant

uv sync --dev
cd web && npm ci && npm run build && cd ..
cd desktop-electron && npm ci && npm run build && cd ..

# Full-stack dev (Vite + Electron + FastAPI Sidecar)
cd desktop-electron && npm run dev
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Developer Documentation](https://hermannmayer.github.io/EVE-Online-Industrial-Assistant/en/dev/overview) for architecture rules, testing gates, and packaging instructions.

</details>

## License

Released under the [Apache License 2.0](LICENSE). If this tool saves you time in New Eden, consider giving it a ⭐ Star!
