# Phase 5 Technical & Product Finalisation Report (`PHASE5_REPORT.md`)

**Platform:** Raahi Last-Mile Delivery Optimisation Platform  
**Status:** Phase 5 Implemented, Audited & Verified (Not Deployed)  
**Scope:** Real-road OSRM verifier, Business ROI Calculator, Optional Environmental Accounting, Service Recovery Economics, Geographical Analytics, Real-Data Schemas & Templates, 30-Seed Final Benchmarks, Product Review, 22 Full-Resolution Screenshots (`docs/final_screenshots.zip`), and Final Test Verification.

---

## 1. Workstreams Completed

1. **Standalone OSRM Verification Utility ([scripts/verify_osrm.py](scripts/verify_osrm.py)):**
   - Verifies OSRM Table API distances/durations, asymmetry, GeoJSON road-following geometry, live vs cached state (`osrm_live` → `osrm_cached`), end-to-end solver + cost propagation, and unreachable endpoint fallback (`osrm_fallback_offline`) on 4 real Bengaluru coordinates.
   - Executed against `https://router.project-osrm.org` inside the offline sandbox: returned `403 Forbidden` fallback and cleanly exited with status `UNVERIFIED_EXTERNAL_ENDPOINT_FALLBACK_VERIFIED` — **never** misreporting external OSRM as live-verified. Also updated [raahi/travel.py](raahi/travel.py) to bypass env proxy (`trust_env=False`) for `localhost` / `127.0.0.1` OSRM instances.

2. **Business ROI & Optional Environmental Calculator ([raahi/business.py](raahi/business.py), [app/business/page.tsx](frontend/app/business/page.tsx), `/api/v1/business/roi`):**
   - Supports Current Active Scenario, 30-Seed Historical Benchmark, and Custom Assumptions with Conservative (`70% × 0.75`), Central (`100% × 1.00`), and Optimistic (`100% × 1.15`) presets, explicit provenance ledger for every input, synthetic-benchmark disclaimer, and safe edge-case handling (zero/negative savings -> `"Not achievable"` payback; zero software cost -> `"N/A"` ROI).
   - Environmental Impact section strictly separates **Tailpipe (Tank-to-Wheel)** from **Total Energy-Related (Well-to-Wheel)** CO₂e emissions, remains **disabled until verified factors + source + vehicle category + unit + publication date** are manually entered (no invented defaults), and flags increases when optimised routes add km.

3. **Service Recovery Economics ([raahi/live/replanning.py](raahi/live/replanning.py), [app/live/page.tsx](frontend/app/live/page.tsx), `POST /api/v1/disruptions/proposal/{id}/recalculate`):**
   - Separates immediate operational recovery expenditure from projected future retry expenditure (`Estimated Future Retry Exp.`), computes `rescued_orders`, `recovery_pct`, `additional_recovery_expenditure_rs`, `additional_cost_per_rescued_parcel_rs`, and supports interactive adjustment of `unresolved_future_cost_rs`.
   - On live breakdown fixture (`R2` at `10:15 IST`, `13` stranded parcels): rescues `9` parcels (`69.2%`), flags `4` remaining unassigned via explicit Operational Exception (`Scenario B: ₹3,958.22` vs `Scenario C: ₹3,619.06` at `₹120` unresolved future cost; immediate recovery spend `₹645.26` = `₹71.70/rescued parcel`, handover spend `₹75.00`), and prevents Scenario B from appearing superior merely by abandoning deliveries.

4. **Geographical Analytics ([raahi/business.py](raahi/business.py), [RouteMap.tsx](frontend/components/RouteMap.tsx), [routes/page.tsx](frontend/app/routes/page.tsx), `GET /api/v1/analytics/geo`):**
   - Adds 6 selectable MapLibre analytical layers (`Order Density Heatmap`, `Predicted Failure Risk`, `Observed Failed Deliveries`, `Consolidation Opportunities`, `Reattempt Frequency`, `Operational Cost Density`), interactive legend, rider & minimum-sample-size filters (`n >= 1 | 3 | 5`), and area/sector summary table explicitly separating Predicted ML risk from Observed handover outcomes (`Insufficient sample (0/3)` muted in gray when below threshold).

5. **Dataset Readiness ([REAL_DATA_GUIDE.md](REAL_DATA_GUIDE.md), `data/templates/*.csv`, [app/orders/page.tsx](frontend/app/orders/page.tsx), `/api/v1/templates/{kind}`):**
   - Provides downloadable `orders_template.csv`, `historical_attempts_template.csv`, `riders_template.csv`, and `delivery_outcomes_template.csv`, strict PII-free validation rules, and automatic **Post-Upload Data Quality Report** explicitly marking uploaded CSVs as user-provided data.

6. **Final 30-Seed Benchmarks ([FINAL_BENCHMARK_REPORT.md](FINAL_BENCHMARK_REPORT.md), [scripts/run_final_benchmarks.py](scripts/run_final_benchmarks.py)):**
   - Executed 30 seeds (`100..129`) across `active_route` and `fixed_shift`: parcel splitting leaves `active_route` essentially parity (`₹1,584.65` vs `₹1,584.48`) due to the `₹6` gate-entry penalty, while under `fixed_shift` payroll it saves an additional **`₹29.79/batch`** (`₹5,235.07` vs `₹5,264.86`, `21.10%` failure rate, `0/30` negative savings vs `Plan B`/`C`'s `30.0%` negative-savings frequency).

---

## 2. Product Review & Usability Fix Applied

Visual inspection of the first Phase 5 full-page screenshots caught a layout issue in [AppShell.tsx](frontend/components/AppShell.tsx): `sticky top-0 h-14` caused the top status header to overlap mid-page cards during tall Playwright stitches and clipped wrapped status badges on `390 px` mobile. Replaced with `<header className="min-h-14 py-2 ...">` in normal flex flow, rebuilt Next.js (`13/13` routes), and re-verified zero clipping and zero horizontal overflow across all 22 desktop + mobile captures (`docs/final_screenshots/` & `docs/final_screenshots.zip`).

---

## 3. Final Verification Results

| Check | Result | Measured Output / Notes |
|---|---|---|
| Complete Python Test Suite (`pytest -v`) | **Passed (`44/44`)** | `44 passed, 1 warning in 104.57s` across Phases 1–5 |
| Streamlit Backup Smoke Check (`AppTest`) | **Passed** | `5` tabs rendered, `0` exceptions (`18s`) |
| TypeScript & ESLint & Next.js Build | **Passed** | `0` TS errors, `0` ESLint warnings, `13/13` routes built (`91s`) |
| Playwright Product Review (All 11 Pages, Desktop + Mobile) | **Passed** | `22` PNG screenshots + `docs/final_screenshots.zip`, `0` horizontal overflows, `0` JS page errors (`57s`) |
| Standalone OSRM Verifier (`scripts/verify_osrm.py`) | **Offline Fallback Verified / Live Unverified** | Public `router.project-osrm.org` blocked in sandbox (`403`); solver + financial integration & unreachable fallback verified (`13s`) |

---

## 4. Remaining Limitations

1. **External OSRM Connectivity Unverified Live:** Public `router.project-osrm.org` is blocked by sandbox network rules; run `.\.venv\Scripts\python.exe scripts\verify_osrm.py` outside the sandbox or against a local Docker OSRM instance (`http://127.0.0.1:5000`) to confirm live external connectivity.
2. **Static Road & Simulated Traffic Scope:** OSRM models static road distances/nominal car speeds rather than live two-wheeler Bengaluru congestion; disruption traffic multipliers and Floyd-Warshall road closures remain scenario simulations.
3. **Pre-Production Synthetic Data & Notifications:** Seed-42 batches, ROI projections derived from synthetic benchmarks, and `SIMULATED_PORTAL` customer notifications are strictly for pre-production demonstration until anonymised CSV batches are uploaded.
4. **Deployment:** Application remains local (not deployed), per specification.
