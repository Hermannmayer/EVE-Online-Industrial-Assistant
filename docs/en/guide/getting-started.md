# Getting Started & Installation

<div class="rhine-meta-bar">
  <span>TRACK 01 · PLAYER</span>
  <span>VERSION: v1.0.4</span>
  <span>PLATFORM: WINDOWS 10 / 11 (x64)</span>
</div>

EVE Industrial Assistant is a **local-first desktop application**. You do not need to install Python, Node.js, or register an account to use it.

## 1. Download a Release

Go to the [GitHub Releases](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest) page and choose one of the two Windows packages:

| Package | Best For | Notes |
| --- | --- | --- |
| **Windows Installer (`Setup.exe`)** | Daily desktop use | Creates Start Menu & desktop shortcuts; clean upgrades while keeping your local database intact |
| **Portable Archive (`.zip`)** | USB / multi-machine / zero-install | Extract to any writable folder (avoid `C:\Program Files`) and launch directly |

::: tip Windows SmartScreen Warning
Because this is an independent open-source project without a paid commercial code-signing certificate, Windows Defender SmartScreen may display *"Windows protected your PC"* on first launch. Click **More info → Run anyway** to continue, or verify the SHA-256 checksum on the Release page.
:::

## 2. First Launch & Offline SDE Seed

On your first launch:

1. The embedded local backend starts automatically on a local loopback port (`127.0.0.1`).
2. The bundled **EVE Static Data Export (SDE)** seed and icon cache unpack automatically—no multi-gigabyte manual download is required before you can search items or blueprints.
3. You can immediately switch the UI language (**English / 简体中文**) and theme (**Rhine Lab Dark / Light**) from the top bar or Settings.

## 3. Optional: Connect EVE ESI OAuth

Core features—including **item lookup, 5-hub market prices, multi-layer BOM costing, haul routing, and paste-to-appraise**—work **without** logging into EVE ESI.

Connect ESI only when you want to sync character-specific data:

- Character skills & standings (accurate broker fees, sales tax, and manufacturing time)
- Active industry jobs & personal/corp blueprints
- Hangar assets & wallet/contract sync

::: info Privacy & EULA
All ESI tokens, cached market orders, production plans, and optional AI API keys are stored **strictly on your local machine**. The application only communicates with official EVE ESI endpoints (and any market/AI endpoint you explicitly enable) and never reads game memory or automates in-game inputs.
:::

## Next Steps

- Read the [Feature Overview](/en/user/overview) to walk through Manufacturing, Market & Hauling, Contracts, and Popout Windows.
- Looking to build from source or contribute? Jump to the [Developer Overview](/en/dev/overview).
