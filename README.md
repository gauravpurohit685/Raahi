# Raahi · Intelligent Last-Mile Delivery Optimisation Platform

**Raahi** is a full-stack last-mile logistics optimisation, failure prevention, and live fleet simulation platform built for dense Indian urban delivery hubs. It combines time-windowed vehicle routing (`PyVRP`), shared-gate parcel consolidation, chronological ML first-attempt failure risk scoring, real-road OpenStreetMap routing (`OSRM` with automatic offline fallback), CARTO vector basemaps (`MapLibre GL JS`), dynamic disruption recovery, and auditable rupee (`INR`) financial accounting.

> **Synthetic Prototype Notice:** The included Bengaluru HSR Layout dataset (`seed=42`, depot `12.9116, 77.6389`), historical attempts, customer tracking tokens, and simulated notifications use **synthetic prototype data** unless you upload anonymised logistics data using the schemas in [REAL_DATA_GUIDE.md](REAL_DATA_GUIDE.md) or connect a live OSRM server.

---

## Key Features

- **Time-Windowed Route Optimisation (`PyVRP` + Risk-Aware Plan D):** Benchmarks sequential time-aware nearest neighbour (`S1`), distance-optimal singletons (`Plan B`), shared-gate visits (`Plan C`), and risk-aware slot/route rescheduling with parcel-level splitting (`Plan D`). Independently verified for feasibility, capacity (`15 kg`), shift completion, and depot return via `replay_route()`.
- **Shared-Entrance Gate Consolidation:** Groups compatible parcels sharing a verified residential/apartment gate entrance (`3 min` shared gate entry + `2 min × parcels`), rejecting and explaining incompatible time-window, capacity, or confirmation merges.
- **ML First-Attempt Failure Prevention:** Chronological `60 / 15 / 15` day `LogisticRegression` risk model (zero target leakage) predicting slot-level failure risk, surfacing feature explanations, and enabling pre-dispatch customer availability confirmation with snapshot undo/restore.
- **Real-Road OSRM Integration + Offline Haversine Fallback:** Supports OSRM Table + Route geometries (`osrm_live`, `osrm_cached`, `osrm_fallback_offline`, `offline_estimated`), asymmetric road distances, proxy-safe local Docker endpoints, and standalone diagnostics ([scripts/verify_osrm.py](scripts/verify_osrm.py)).
- **CARTO Vector Basemaps & Layered MapLibre Visualisation:** Supports **CARTO Voyager** (default), **CARTO Positron (Light)**, **CARTO Dark Matter**, and **Offline Schematic** modes with strict bottom-to-top rendering (`basemap → geo analytics → white route outlines → 4.5px coloured routes → directional arrows → stop/hub/rider markers`) and graceful auth/offline fallback.
- **Live Fleet Simulation & 7 Disruption Handlers:** Backend-authoritative simulation clock (`1x–60x`), route-polyline movement interpolation, rolling-horizon rescue (`Customer Unavailable`, `Traffic Congestion`, `Rider Breakdown`, `Road Closure`, `Urgent Order`, `Order Cancellation`, `Failed Delivery`), **Service Recovery Economics**, deterministic **Explainable Decisions**, and **12-Step Demo Mode**.
- **Business Impact & Financial Governance:** Full per-order INR ledger (`active_route` vs. `fixed_shift` payroll), Conservative/Central/Optimistic ROI sensitivity calculator, optional Tailpipe vs. Well-to-Wheel emissions calculator (no invented factors), and 6 selectable Geographical Analytics map layers.
- **Customer & Rider Interfaces:** Mobile-friendly rider handover manifest (`/rider`) and token-isolated Customer Tracking Portal (`/customer/track/[token]`).

---

## Architecture

```text
Next.js 15 App Router (frontend/)         <--->  FastAPI REST API (backend/)
 ├─ Dispatcher Dashboard (10 pages)              ├─ /api/v1/orders, /scenarios, /optimise, /plans/compare
 ├─ Customer Portal (/customer/track/[token])    ├─ /api/v1/sim/*, /disruptions/*, /demo-mode/*
 ├─ CARTO GL / MapLibre GL JS + Recharts         ├─ /api/v1/business/roi, /analytics/geo, /templates/*
 └─ TanStack Query State Sync                    └─ Core Engine (raahi/ + raahi/live/) + SQLite
```

### Repository Structure

```text
raahi/                 Core Python engine (inputs, travel, grouping, risk, planning, replay, costs, business, benchmarks)
raahi/live/            Simulation state, clock, polyline interpolation, 7 disruptions, rolling-horizon replanning
backend/               FastAPI app, Pydantic schemas, routers (/api/v1/*), SQLite service wrapper
frontend/              Next.js 15 + TypeScript + Tailwind CSS + MapLibre GL JS + Recharts dashboard
data/demo/             Deterministic seed-42 demo orders, historical attempts, malformed CSV fixtures
data/templates/        Clean CSV schemas for replacing synthetic data with real anonymised batches
scripts/               OSRM diagnostic utility (verify_osrm.py) and 30-seed benchmark runner
tests/                 46 pytest unit, API integration, financial reconciliation, and live-simulation tests
docs/final_screenshots/ Desktop (1440×900) and mobile (390×844) application screenshots
app.py                 Preserved backup Streamlit UI prototype
```

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js `15.2+` (App Router), React `19`, TypeScript (`strict`), Tailwind CSS `4`, MapLibre GL JS `5`, Recharts `2`, TanStack Query `5`, Lucide React |
| **Basemaps & Routing** | CARTO Vector GL Styles (`Voyager`, `Positron`, `Dark Matter`), OpenStreetMap OSRM (`Table` + `Route` API) |
| **Backend API** | FastAPI `0.168`, Uvicorn, Pydantic v2, HTTPX, SQLite |
| **Optimisation & ML** | Python `3.11+`, PyVRP `0.14.1`, scikit-learn `1.10.0`, NumPy, SciPy, Pandas |
| **Verification** | pytest, FastAPI `TestClient`, Playwright (Chromium), ESLint, `tsc --noEmit` |

---

## Screenshots

| Dispatch Overview | Route Planner & Geo Analytics |
|---|---|
| ![Dispatch Overview](docs/final_screenshots/01_overview_desktop.png) | ![Route Planner](docs/final_screenshots/02_route_planner_geo_desktop.png) |

| Live Operations & Recovery | Business Impact & ROI |
|---|---|
| ![Live Operations](docs/final_screenshots/03_live_operations_desktop.png) | ![Business Impact](docs/final_screenshots/08_business_impact_desktop.png) |

All 22 desktop and mobile captures across 11 pages are stored in [`docs/final_screenshots/`](docs/final_screenshots/).

---

## Installation & Quick Start (Windows PowerShell)

### 1. Environment Variables

Copy the example templates and optionally add your CARTO Basemaps API key:

```powershell
Copy-Item frontend\.env.example frontend\.env.local
```

Inside `frontend/.env.local`:

```env
NEXT_PUBLIC_CARTO_API_KEY=your_carto_api_key_here
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

*(If `NEXT_PUBLIC_CARTO_API_KEY` is omitted or fails authentication, Raahi automatically falls back to its offline schematic map while keeping all routes, arrows, and markers functional.)*

### 2. Backend Setup (`http://127.0.0.1:8000`)

```powershell
cd E:\lastmile
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Launch FastAPI server
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

API documentation is served at `http://127.0.0.1:8000/docs`.

### 3. Frontend Setup (`http://127.0.0.1:3000`)

Open a second PowerShell terminal:

```powershell
cd E:\lastmile\frontend
npm install
npm run dev
```

Open `http://127.0.0.1:3000` in your browser. See [SETUP.md](SETUP.md) for local Docker OSRM setup and [DEMO.md](DEMO.md) for the live 12-step presentation walkthrough.

### 4. Verification Commands

```powershell
# Complete Python backend, solver, and API test suite
.\.venv\Scripts\python.exe -m pytest -v

# Standalone real-road OSRM diagnostic check
.\.venv\Scripts\python.exe scripts\verify_osrm.py --endpoint https://router.project-osrm.org

# Frontend static checks & production build
cd E:\lastmile\frontend
npm run typecheck; npm run lint; npm run build
```

---

## Benchmark Summary (30 Seeds, 60 Orders/Seed)

Measured across 30 independent synthetic Bengaluru seeds (`seeds 100..129`, `4` riders, `15 kg` capacity, `09:00–18:00 IST`) in [FINAL_BENCHMARK_REPORT.md](FINAL_BENCHMARK_REPORT.md):

| Billing Model | Method | Mean Total Cost | 95% CI (₹) | Est. Fail Rate | Coverage | End-to-End Runtime | Negative Savings vs `S1` |
|---|---|---:|---:|---:|---:|---:|---:|
| **Active-Route** (`₹2/min` + `₹4/km` + `₹60/fail`) | **S1** (Baseline) | `₹2,415.71` | `[2,351.63, 2,479.79]` | `33.19%` | `30/30` | `185.5 ms` | `—` |
| **Active-Route** | **Plan C** (Grouped) | `₹1,754.59` | `[1,704.06, 1,805.13]` | `29.42%` | `30/30` | `268.8 ms` | `0/30 (0.0%)` |
| **Active-Route** | **Plan D** (Split) | `₹1,584.65` | `[1,545.61, 1,623.69]` | `22.98%` | `30/30` | `350.5 ms` | `0/30 (0.0%)` |
| **Fixed-Shift** (`₹4,320` shift + `₹4/km` + `₹60/fail`) | **S1** (Baseline) | `₹5,670.74` | `[5,616.02, 5,725.45]` | `32.21%` | `30/30` | `195.7 ms` | `—` |
| **Fixed-Shift** | **Plan C** (Grouped) | `₹5,594.79` | `[5,551.14, 5,638.44]` | `32.11%` | `30/30` | `157.8 ms` | `9/30 (30.0%)` |
| **Fixed-Shift** | **Plan D** (Split) | `₹5,235.07` | `[5,201.33, 5,268.82]` | `21.10%` | `30/30` | `241.0 ms` | `0/30 (0.0%)` |

Detailed phase audits and data guides: [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md) · [FINAL_BENCHMARK_REPORT.md](FINAL_BENCHMARK_REPORT.md) · [PHASE4_REPORT.md](PHASE4_REPORT.md) · [PHASE5_REPORT.md](PHASE5_REPORT.md) · [REAL_DATA_GUIDE.md](REAL_DATA_GUIDE.md).

---

## Limitations & Scope

- **Synthetic Demo Defaults:** All preloaded orders, customer availability histories, and cost-saving benchmarks are generated synthetically; real-world financial savings depend on actual field delivery outcomes.
- **Static Road Geometry:** OSRM routing models static OpenStreetMap distances and nominal car speeds rather than live two-wheeler traffic speeds or real-time road closures.
- **Local Pre-Production Deployment:** Designed for local single-hub evaluation with SQLite persistence (`data/raahi.sqlite3`, excluded from Git) and simulated customer portal notifications.
