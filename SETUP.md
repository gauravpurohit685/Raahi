# Raahi · Setup & Operations Guide

Raahi runs as a full-stack local logistics platform with:
- **Backend API (`backend/`)**: FastAPI `/api/v1/*` service wrapping `raahi/` optimisation, ML risk prediction, OSRM road-network integration, cost evaluation, and SQLite persistence (`data/raahi.sqlite3`).
- **Operations Dashboard (`frontend/`)**: Next.js 15 App Router, React, TypeScript (strict mode), Tailwind CSS, MapLibre GL JS, Recharts, and TanStack Query.
- **Backup Streamlit Prototype (`app.py`)**: Preserved standalone offline interface.

---

## 1. Prerequisites

- **Python 3.11+** (verified on Python 3.13.4)
- **Node.js 20+** and **npm** (verified on Next.js 15.5.x + React 19 + TypeScript 5.9)
- *(Optional)* **Docker / local OSRM instance** for real OpenStreetMap road-network matrices and turn-by-turn road geometry. Without OSRM, Raahi works 100% offline using Haversine × detour simulation and cached matrices.

---

## 2. Backend Setup & Launch (Windows PowerShell)

```powershell
# From repository root (e:\lastmile)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Start the FastAPI backend (default port 8000)
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs` and health status at `http://127.0.0.1:8000/api/v1/health`.

### Optional Backup Streamlit App (Windows PowerShell)

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

---

## 3. Frontend Setup & Launch (Windows PowerShell)

Open a second PowerShell terminal in `e:\lastmile\frontend`:

```powershell
cd e:\lastmile\frontend
npm install

# Optional: override backend URL (defaults to http://127.0.0.1:8000)
# $env:NEXT_PUBLIC_API_BASE_URL = "http://127.0.0.1:8000"

# Development server (port 3000)
npm run dev
```

Open `http://127.0.0.1:3000` in your browser.

For a production Next.js build:

```powershell
cd e:\lastmile\frontend
npm run typecheck
npm run lint
npm run build
npm run start
```

---

## 4. Optional Local OSRM Road Network Setup

Raahi supports any OSRM Table + Route API endpoint (default configurable in the **Cost Simulator** UI or `PATCH /api/v1/scenarios/{scenario_id}/settings`):

1. Download Karnataka / Bengaluru OpenStreetMap `.osm.pbf` extract from Geofabrik.
2. Pre-process with `osrm-backend` (Docker):
   ```powershell
   docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-extract -p /opt/car.lua /data/karnataka-latest.osm.pbf
   docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-partition /data/karnataka-latest.osrm
   docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-customize /data/karnataka-latest.osrm
   docker run -t -i -p 5000:5000 -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-routed --algorithm mld /data/karnataka-latest.osrm
   ```
3. In Raahi **Cost Simulator**, set **Routing Provider** to **OSRM OpenStreetMap Road Network**, set **OSRM Endpoint** (e.g. `http://127.0.0.1:5000`), and click **Recalculate All Plans**.
4. If the OSRM server is unreachable, times out, or returns unreachable coordinates (`null`), Raahi automatically falls back to offline Haversine simulation and displays **OSRM Fallback -> Offline** in the UI without losing any active routes or snapshots.

*(Note: OSRM static routing models road geometry and nominal speeds; it does not provide live Bengaluru traffic feeds or motorcycle lane filtering.)*

---

## 5. Automated Verification Commands

```powershell
# Complete Python unit + benchmark + FastAPI integration test suite
.\.venv\Scripts\python.exe -m pytest -v

# Frontend TypeScript check, ESLint, and production Next.js build
cd e:\lastmile\frontend
npm run typecheck; npm run lint; npm run build
```
