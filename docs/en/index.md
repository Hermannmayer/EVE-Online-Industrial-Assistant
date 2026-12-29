---
layout: home
hero:
  name: EVE Industrial Assistant
  text: Local-First Desktop Workbench for New Eden
  tagline: Multi-layer BOM build-vs-buy costing · 5-hub market & gank-avoidance hauling · Popout always-on-top windows & optional AI copilot
  actions:
    - theme: brand
      text: Download Client (v1.0.4)
      link: https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest
    - theme: alt
      text: Player Quick Start
      link: /en/guide/getting-started
    - theme: alt
      text: Developer Docs
      link: /en/dev/overview
features:
  - icon: 🏭
    title: Multi-Layer BOM & Build-vs-Buy
    details: Recursively expands T1/T2/T3 and reaction trees with real System Cost Index, structure ME/TE, taxes, installation fees, Gantt timelines, and startable-job checks.
  - icon: 📈
    title: 5-Hub Market & Safer Hauling
    details: Pulls live order books across Jita, Amarr, Dodixie, Rens, and Hek with ISK/m³ scoring, gank-avoidance routing, and watchlist price alerts.
  - icon: 🗂️
    title: Appraisal, Contracts & Popout Windows
    details: Paste in-game assets for instant appraisal, filter profitable item contracts, and detach any panel into an always-on-top window beside your EVE client.
  - icon: 🛰️
    title: Offline-Ready & 100% Local Data
    details: Ships with an embedded SDE seed database on first launch. No account registration required—ESI OAuth is strictly optional, and all data stays on your PC.
  - icon: 🎨
    title: Rhine Lab Dual-Theme UI
    details: Clean industrial dark terminal and archival light paper themes, instant English / Chinese language switch, keyboard shortcuts, and system tray support.
  - icon: 🤖
    title: Optional BYOK AI Copilot
    details: Bring your own API key to audit margin bottlenecks, cost spikes, and shopping lists against local data—every core workflow runs 100% without AI.
---

<div class="rhine-meta-bar">
  <span>DOC-INDEX // v1.0.4</span>
  <span>TRACK: PLAYER &amp; DEVELOPER</span>
  <span>THEME: RHINE LAB DUAL</span>
  <span>LOCALE: EN-US / ZH-CN</span>
</div>

## Choose Your Track

This documentation is split into two clear paths—one for **EVE Online industrialists & traders** who just want to install and run the app, and one for **developers** building from source or contributing.

<div class="rhine-track-grid">

<div class="rhine-track-card">

<span class="rhine-track-badge">TRACK 01 · PLAYER</span>

### Player Guide & Feature Manual

Download the desktop app, launch with offline SDE data, and start calculating manufacturing margins or trade routes—no coding required.

- [Getting Started & Installation](/en/guide/getting-started) — Installer vs. Portable ZIP, Windows SmartScreen note, first-launch SDE seed & optional ESI OAuth
- [Feature Overview](/en/user/overview) — Manufacturing/BOM, 5-Hub Market & Hauling, Appraisal & Contracts, Hangar Storage, Popout Windows & BYOK AI
- [Latest Releases](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest) — Download Windows Installer (`.exe`) or Portable `.zip`

</div>

<div class="rhine-track-card">

<span class="rhine-track-badge">TRACK 02 · DEVELOPER</span>

### Developer Architecture & Setup

Run the Electron + React 19 + FastAPI Sidecar stack locally, inspect the 4-database SQLite + DuckDB layout, and verify automated gates before opening a PR.

- [Architecture, Local Setup & Gates](/en/dev/overview) — Stack overview, layer boundaries, `uv` + Node setup, and required `pytest` gates
- [Chinese Full Engineering Docs](/dev/architecture) — Deep-dive Chinese specs for flows, ER diagrams, schema migrations, and decision logs
- [GitHub Repository](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant) — Source code, issue tracker, and CI workflows

</div>

</div>
