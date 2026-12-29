# Developer Overview: Architecture, Setup & Quality Gates

<div class="rhine-meta-bar">
  <span>TRACK 02 · DEVELOPER</span>
  <span>STACK: ELECTRON · REACT 19 · FASTAPI · SQLITE / DUCKDB</span>
</div>

This page is the fast-track technical reference for developers running EVE Industrial Assistant from source, inspecting its architecture, or submitting pull requests.

## 1. High-Level Architecture

The app uses a **Desktop Shell + Local Python Sidecar** architecture so heavy EVE SDE/market analytics run natively in Python while the UI stays fast and modern in React:

- **Desktop Shell (`desktop-electron/`)**: Thin Electron wrapper (single-instance lock, system tray, popout always-on-top windows, secure preload bridge, Sidecar lifecycle management).
- **Web Frontend (`web/`)**: React 19 + TypeScript + Vite + Tailwind + TanStack Query, themed with Rhine Lab Dark/Light CSS tokens (`web/src/styles/rhine.css`) and `zh-CN` / `en-US` i18n.
- **Local API Sidecar (`api/`)**: FastAPI server bound to `127.0.0.1` with dynamically allocated loopback port and per-session token protection.
- **Domain Services & Storage (`services/`, `data/`, `core/`)**:
  - **4-database SQLite isolation**: `sde.db` (static game data), `market.db` (orders & history), `user.db` (plans, blueprints, watchlist, settings), and `cache.db` (ephemeral cache).
  - **DuckDB analytics layer**: High-throughput aggregation for market index and multi-region analytics.

## 2. Local Development Setup

### Prerequisites

- **Python 3.12+** managed with [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** (with `npm`)

### Install Dependencies

```bash
# 1. Python backend & test dependencies
uv sync --group dev

# 2. Frontend dependencies
cd web && npm ci

# 3. Electron desktop shell dependencies (optional, for desktop mode)
cd ../desktop-electron && npm ci
```

### Run in Development Mode

```bash
# Terminal 1: Start FastAPI backend
uv run uvicorn api.main:app --host 127.0.0.1 --port 8765 --reload

# Terminal 2: Start Vite frontend dev server
cd web && npm run dev
```

To preview the bilingual VitePress documentation site locally:

```bash
cd docs && npm ci && npm run docs:dev
```

## 3. Repository Guardrails & Automated Gates

Before opening a pull request, review `AGENTS.md` / `CONTRIBUTING.md` and make sure all automated gates pass:

- **Layering Rules**: Keep `core/` free of `services/` imports, keep `services/` independent of FastAPI/UI layers, and keep `desktop-electron/src/*.ts` thin (`<= 1,000` lines total).
- **Single-File Size Cap**: Source files should stay `<= 800` lines (enforced by architecture gates).
- **Schema & Packaging Red Lines**: Never regress packaged runtime / cold-start invariants or drop existing test assertions; never commit binary `.db`, `.sqlite`, `.zip`, or `.mp4` files.

### Verification Commands

```bash
# Docs links & version consistency
uv run python scripts/check_docs_links.py
uv run python scripts/check_version.py

# Architecture & release/cold-start gates
EVE_TEST_LEDGER=0 uv run pytest tests/test_architecture_gates.py tests/test_release_and_cold_start_gates.py -q

# Frontend type-check & production build
cd web && npx tsc --noEmit && npm run build
```

## 4. Deep-Dive Engineering Docs

Full Chinese engineering documentation is maintained under `/dev/`:

- [System Architecture (ZH)](/dev/architecture)
- [Feature Data Flows (ZH)](/dev/flows)
- [Database ER Diagram (ZH)](/dev/database-er)
- [Testing & Gates Specification (ZH)](/dev/testing)
- [Contribution Guide (ZH)](/dev/contribution)
