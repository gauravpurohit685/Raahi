# Phase 4 Technical & Verification Report — Dynamic Delivery Management, Simulation & Failure Prevention

**Platform:** Raahi Last-Mile Delivery Optimisation Platform  
**Status:** Phase 4 Implemented & Verified  
**Verification Scope:** 40/40 automated Python tests, TypeScript/ESLint/Next.js build, Streamlit backup check, and Playwright Chromium E2E suite across desktop (`1440×900`), tablet (`768×1024`), and mobile (`390×844`).

---

## 1. Step 1 Verification: Routing, Financial Reconciliation & Benchmark Differences

### 1.1 OSRM Real-Road Routing & Mode Distinction
- Added explicit `cache_hit: bool` tracking on `TravelMatrix` ([raahi/models.py](raahi/models.py)) and route geometry cache responses ([raahi/travel.py](raahi/travel.py)), plus `classify_routing_mode()` distinguishing:
  - `osrm_live` — Real-road OSRM Table + Route network queries fetched live
  - `osrm_cached` — Cached OSRM road matrix and/or GeoJSON geometry (`data/cache/`)
  - `osrm_fallback_offline` — Automatic offline Haversine fallback when OSRM is unreachable
  - `offline_estimated` — Offline Haversine × detour (`1.30`) at `20.0 km/h`
- Exposed `routing_mode` and `cache_hit` in `/api/v1/health`, `/api/v1/routes/geometry`, `/api/v1/sim/state`, `AppShell.tsx`, `RouteMap.tsx`, and `routes/page.tsx`.
- **Fixture & Unverified Live Dependency Disclosure:** External network calls to `https://router.project-osrm.org` are blocked inside the isolated verification environment (`BypassSandbox: false`). Real-road OSRM Table asymmetric matrices, multi-point GeoJSON route geometry following, and live-vs-cached mode transitions were verified via mocked HTTP OSRM client fixtures in `tests/test_phase2b_features.py::test_osrm_table_route_and_offline_fallback` and `tests/test_phase4_simulation_and_disruptions.py::test_step1_osrm_live_vs_cached_distinction`. Live connectivity to a public or self-hosted `osrm-backend` container requires running outside the sandbox (documented in [SETUP.md](SETUP.md)).

### 1.2 Independent Cost & Ledger Reconciliation (`active_route` vs `fixed_shift`)
Verified on deterministic Seed-42 (`DEMO_SEED42`, 60 parcels, 4 riders, identical `ScenarioSettings` applied across `S1`, `C`, and `D`):

| Payment Model | Plan | Total Cost (₹) | Per-Order Ledger Sum Discrepancy |
|---|---|---|---|
| `active_route` | `S1` (Primary Baseline) | `₹2,354.00` | `₹0.00` |
| `active_route` | `Plan C` (PyVRP Grouped) | `₹1,773.91` | `₹0.00` |
| `active_route` | `Plan D` (Risk-Aware + Split) | `₹1,702.72` | `₹0.00` |
| `fixed_shift` | `S1` (Primary Baseline) | `₹5,581.67` | `₹0.00` |
| `fixed_shift` | `Plan C` (PyVRP Grouped) | `₹5,551.55` | `₹0.00` |
| `fixed_shift` | `Plan D` (Risk-Aware + Split) | `₹5,264.03` | `₹0.00` |

### 1.3 Differences Between Phase 2A and Current Benchmark Results
- **Phase 2A Report (`BENCHMARK_REPORT.md`):** Seed-42 `Plan D` without parcel splitting (`allow_parcel_split=False`) moved whole `VisitGroup`s only, producing **`₹1,715.69`** (30-seed mean **`₹1,584.48 ± ₹107.62`**).
- **Current Phase 2B/3/4 Runtime (`Plan D` with Parcel Splitting):** Enabling `allow_parcel_split=True` accepts 5 risk-reducing moves including **2 parcel splits** on Seed 42, lowering active `Plan D` cost from `₹1,715.69` to **`₹1,702.72`** (`₹12.97` improvement) while preserving `60/60` coverage and replay feasibility. Note that the static 30-seed reference table in `get_benchmark_summary()` preserves the audited Phase 2A/2B 30-seed benchmark snapshot separately from the live scenario.

---

## 2. Phase 4 Architecture Implemented

| Capability | Backend Modules | Frontend & Routes |
|---|---|---|
| Authoritative Simulation Clock & State | `raahi/live/models.py`, `raahi/storage.py` (`simulations`, `simulation_events`) | `app/live/page.tsx`, SSE `/api/v1/sim/stream` + controlled polling |
| Smooth Route-Geometry Rider Interpolation | `raahi/live/movement.py` (`slice_route_leg_geometries`, cumulative distance interpolation, wait/service stop locks) | `components/RouteMap.tsx` (in-place animated rider markers, completed vs remaining route polylines, click inspector) |
| 7 Interactive Disruptions | `raahi/live/disruptions.py` (`customer_unavailable`, `traffic_congestion`, `rider_breakdown`, `road_closure`, `urgent_order`, `order_cancellation`, `failed_delivery`) | Disruption Control Centre in `app/live/page.tsx` |
| Rolling-Horizon Optimisation & Cost Analysis | `raahi/live/replanning.py` (frozen completed history, `CUR_<rider>` anchors, `HANDOVER_<rider>` transfer stops, Scenarios A/B/C) | Proposed Route Reoptimisation & Cost Comparison panel (`Accept`, `Reject`, `Restore Previous`) |
| Token-Isolated Customer Portal | `raahi/live/customer_portal.py`, `raahi/storage.py` (`customer_tokens`) | `app/customer/track/[token]/page.tsx` (isolated layout without dispatcher sidebar) |
| Explainable Decisions & Timeline | `raahi/live/replanning.py`, `raahi/live/models.py` | Decision Explanation Card & Event Timeline in `app/live/page.tsx` |
| 12-Step Demo Mode | `raahi/live/demo_mode.py` | Collapsible 12-Step Interactive Walkthrough drawer in `app/live/page.tsx` |

---

## 3. Measured Live Disruption & Cost Analysis Results

During Playwright Chromium verification on `DEMO_SEED42` (`active_route` payment, simulated clock advanced to `10:15 IST` with `2/60` parcels delivered and frozen):

- **Trigger:** `Rider Breakdown: R2` at `(12.9296, 77.6350)` with `13` pending parcels stranded onboard.
- **Scenario A (Pre-Disruption Baseline):** `43.52 km`, `322.6` paid min, `0` unassigned, total cost **`₹1,683.83`**.
- **Scenario B (Unoptimised Fallback):** `35.82 km`, `732.5` paid min, `13` unassigned parcels stranded (incurring fallback retry penalties), total cost **`₹3,177.01`** (`Disruption Impact B − A = ₹1,493.18`).
- **Scenario C (Dynamically Optimised Rolling Rescue):** `59.81 km`, `969.9` paid min, `₹75.00` physical parcel handover charges across rescuing riders, **`9` of `13` stranded parcels rescued** within `15 kg` capacity and `18:00 IST` shift return; remaining `4` unplaceable parcels flagged via **Operational Exception** rather than silently dropped; total cost **`₹3,378.14`** (`Loss Avoided B − C = -₹201.13`, `Residual Cost C − A = ₹1,694.31`).
- **Coverage Suppression Guard:** Because coverage differs (`Scenario B: 13 unassigned` vs `Scenario C: 4 unassigned`), pure per-order percentage savings are explicitly suppressed while displaying rescued obligations and full financial trade-offs without fabricating positive savings.

---

## 4. Verification Summary & Measured Runtimes

| Check | Command | Result | Runtime |
|---|---|---|---|
| Complete Python Test Suite (Phases 1–4) | `.\.venv\Scripts\python.exe -m pytest -v` | **`40 passed`**, `0` failed (`1` Starlette `TestClient` deprecation warning) | `123.12s` |
| Phase 4 Dedicated Tests | `tests/test_phase4_simulation_and_disruptions.py` | **`5 passed`**, `0` failed | `32.04s` |
| Streamlit Backup App Smoke Check | `AppTest.from_file('app.py').run()` | **Passed** (`5` tabs, `0` exceptions) | `18.0s` |
| TypeScript & ESLint & Next.js Build | `npm run typecheck; npm run lint; npm run build` | **Passed** (`0` TS errors, `0` lint warnings, `12/12` routes compiled) | `90.0s` |
| Playwright Chromium E2E (Phase 4 flows) | `run_phase4_playwright.py` | **Passed** (`0` JS page errors; Desktop `1440×900`, Tablet `768×1024`, Mobile `390×844`, Live sim controls, reload persistence, moving `R2` marker & inspector, breakdown proposal acceptance, Customer Portal isolation & mobile, API failure banner) | `~180s` (test phases completed cleanly with screenshots saved in `docs/screenshots/`) |

---

## 5. Remaining Limitations

1. **Live External OSRM Endpoint Unverified in Sandbox:** External calls to `https://router.project-osrm.org` cannot execute in this network-isolated environment; OSRM integration is proven via mocked local HTTP client tests and graceful offline fallback tests.
2. **Simulated Road Closures & Traffic:** Because standard OSRM routing does not support arbitrary per-edge live turn exclusions offline without rebuilding `.osrm` graphs, `road_closure` events apply matrix edge exclusions and Floyd-Warshall shortest open-graph detours while explicitly labeling `"Simulated local road-graph exclusion"`.
3. **Simulated Customer Notifications & Pre-Dispatch Scope:** Customer Portal updates (`SIMULATED_PORTAL`) write only to local SQLite and in-app timeline feeds—no real SMS, WhatsApp, email, or external GPS hardware integrations exist.
4. **Synthetic Seed-42 Assumptions:** All order batches, Bengaluru hub locations, unit rates, and 90-day historical attempts remain synthetic unless CSV data is uploaded.
