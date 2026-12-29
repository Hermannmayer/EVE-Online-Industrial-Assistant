# Feature Overview (Player Manual)

<div class="rhine-meta-bar">
  <span>TRACK 01 · PLAYER MANUAL</span>
  <span>VERSION: v1.0.4</span>
  <span>WORKFLOW: INDUSTRY · TRADE · HAULING</span>
</div>

EVE Industrial Assistant is organized around real New Eden industrial and trading loops so you can move from **market check → build-vs-buy costing → shopping & hauling → production scheduling** in one desktop workspace.

## 1. Manufacturing, Multi-Layer BOM & Production Schedule

- **Blueprint & Recipe Expansion**: Search any T1, T2, T3, or reaction blueprint in English or Chinese and recursively expand its full Bill of Materials (BOM).
- **True Net Margin Calculation**: Factors in **System Cost Index (SCI)**, structure bonuses (ME/TE/rig multipliers), broker fees, sales tax, and job installation costs instead of raw material sums.
- **Build-vs-Buy Decisions**: Compare making intermediate components in-house versus buying them directly in Jita or another hub at current buy/sell prices.
- **Startable Check & Gantt Timeline**: Track which queued jobs have complete materials in your hangar and monitor active production timelines at a glance.

![Manufacturing & Production Workspace](/screenshots/en/industry.png)

## 2. 5-Hub Market, Watchlist & Gank-Avoidance Hauling

- **Multi-Hub Order Depth**: Inspect live buy/sell orders, spreads, and price history across **Jita, Amarr, Dodixie, Rens, and Hek**.
- **Trade & Hauling Planner**: Rank cross-hub opportunities by net profit, ROI, and **ISK/m³** capacity so you fill your DST, blockade runner, or freighter efficiently.
- **Safer Routing**: Avoid high-risk gank bottlenecks along your haul route and export clean shopping lists.
- **Watchlist Alerts**: Pin key minerals, moon goo, or finished hulls to spot sudden price spikes or dips.

![5-Hub Market & Trade Scanner](/screenshots/en/trade.png)

## 3. Hangar Storage, Paste Appraisal & Contracts

- **Instant Paste Appraisal**: Copy items directly from your EVE hangar, cargo hold, or contract window and paste to get Jita buy/sell totals and volume (`m³`) immediately.
- **Contract Verification**: Cross-check public or private item-exchange contracts against live hub prices to spot underpriced bargains or scams.
- **Blueprint & Inventory Tracking**: Keep tabs on stock levels, blueprint ME/TE research states, and shortfall quantities for upcoming manufacturing runs.

![Hangar Storage & Inventory](/screenshots/en/storage.png)

## 4. Desktop Ergonomics: Popout Windows & Optional BYOK AI

- **Popout Always-on-Top Windows**: Detach key panels (such as appraisal, market query, or shopping list) into floating windows pinned above your EVE client—no constant `Alt+Tab` back to a browser.
- **Local Performance**: Powered by local SQLite & DuckDB storage so filtering tens of thousands of items stays responsive even during heavy market refreshes.
- **Optional BYOK AI Copilot**: Optionally plug in your own OpenAI-compatible API key to ask questions about margin bottlenecks, cost anomalies, or shopping plans grounded in your local workspace data. Leave it unconfigured if you prefer a purely deterministic workbench.

## Need Help or Want to Dig Deeper?

- Review installation & SmartScreen steps in [Getting Started](/en/guide/getting-started).
- Explore the [Chinese detailed module manuals](/user/overview) if you read Chinese, or open an issue on [GitHub](https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/issues).
