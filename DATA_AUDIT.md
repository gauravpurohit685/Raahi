# Deployment data audit

This inventory describes the data included in the proposed Git tree. The checked-out source files and assets are staged for Git; no commit or deployment was made.

## Bundled in Git

| Files | Purpose |
| --- | --- |
| `data/demo/historical_attempts.csv` | 9,000 synthetic delivery attempts with generated `CUST_` IDs, used to train the default risk model artifact and to retrain when the artifact is absent or nondefault prevalence is selected. |
| `data/demo/demo_orders.csv` | Human-readable Seed-42 60-order reference; normal startup generates the same fixture from `raahi/fixtures.py`. |
| `data/demo/stress_orders.csv`, `three_parcel_fixture.csv`, `orders_template.csv` | Synthetic stress, regression, and example upload data. |
| `data/demo/malformed_examples/*.csv` (4 files) | CSV validation regression fixtures. |
| `data/templates/*.csv` (4 files) | Downloadable orders, historical attempts, riders, and delivery outcomes templates. The API also generates `/orders/template` in code. |
| `data/final_benchmark_30seed.json` | Archived 30-seed benchmark results for reporting. The dashboard benchmark API uses the audited summary values embedded in `backend/services/engine.py`; it does not read this JSON at request time. |
| `data/precomputed/risk_seed42.pkl` | Synthetic scikit-learn model and evaluation data. Loaded once per process for the default settings; only load this trusted repository artifact. |
| `data/precomputed/demo_seed42_plans.json` | Synthetic default 60-order plan snapshots for plans A, B, C, D, S1, S2, and S3. Startup imports them into a newly created SQLite database. |
| `data/precomputed/matrix_osrm_afc13cc041711399.json` | Verified default OSRM distance and duration matrix, keyed by the ordered locations and routing settings. |
| `data/precomputed/route_osrm_*.json` (28 files) | Verified road geometry for all default plan routes, keyed by route waypoints. Cached road labels appear only for actual `osrm_road` data. |
| `data/precomputed/manifest.json` | Exact filename and SHA-256 inventory for every bundled model, plan, matrix, and route asset. |

The entire `data/precomputed` directory is under 1 MB. These files are explicitly staged and are not ignored. Source packages, their exact capitalization, and data paths are checked in `tests/test_data_audit.py`.

## Generated after startup

The API creates the SQLite schema, synthetic Seed-42 batch, plan snapshot, and an empty simulation on a fresh database path. In public demo mode it resets the template database on each process start, then copies the clean template into an independent database for each visitor. Customer tracking tokens are random and created per session when needed. Delivery attempts, simulation events, uploads outside public mode, and runtime routing caches remain local to the running service. SQLite files, tokens, private data, credentials, and `.env` files are excluded from Git.

## External services

The default Seed-42 dashboard, plans, financial calculations, and road geometry use bundled assets when OSRM is unavailable. Changed routes or scenario settings may call an approved OSRM provider and fall back to estimated offline routing if it is unavailable. CARTO basemap tiles are optional; the map retains its schematic fallback. Neither external service is needed to start the default API.

## Verification

The audit uses a new database and rejects all outbound HTTP calls in `tests/test_data_audit.py`. It exercises the default API calls used by the dashboard pages, benchmarks, customer tracking, exports, and downloadable templates. `tests/test_deployment_demo_assets.py` compares local and public financial totals under identical settings and verifies cached matrix and geometry behavior during an OSRM outage. Exact-case path checks catch mismatched names that would fail on Linux.

Verified from a clean copy of the staged Git tree, with no SQLite database and dependencies supplied separately: **50 Python tests passed**; frontend typecheck, lint, and production build passed; all ten dashboard routes and the customer tracking route returned HTTP 200 from `next start`. The audit test passed again after the manifest and relative-path checks were added. A native Linux runtime and live Render/Vercel deployment were not available in this workspace, so those environments still need their own smoke check after deployment.
