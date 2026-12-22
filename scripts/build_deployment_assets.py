"""Build trusted synthetic model and verified OSRM caches for the seed-42 demo.

Run explicitly with network access. Never replace road geometry with schematic output.
"""

from __future__ import annotations

import os
import json
import pickle
import tempfile
import time
from pathlib import Path

import pandas as pd

from backend.services.engine import BASE_DIR, DEFAULT_HISTORY_CSV, RaahiService
from raahi.fixtures import generate_demo_orders
from raahi.models import ScenarioSettings
from raahi.risk import train_risk_model
from raahi.travel import build_travel_matrix, get_route_geometry


def main() -> None:
    target = BASE_DIR / "data" / "precomputed"
    target.mkdir(parents=True, exist_ok=True)

    bundle = train_risk_model(pd.read_csv(DEFAULT_HISTORY_CSV), review_threshold=0.40)
    if not bundle.available:
        raise RuntimeError("Synthetic risk training failed; model artifact was not written.")
    with (target / "risk_seed42.pkl").open("wb") as output:
        pickle.dump(bundle, output, protocol=pickle.HIGHEST_PROTOCOL)

    orders = generate_demo_orders(seed=42)
    settings = ScenarioSettings(routing_provider="osrm")
    matrix = build_travel_matrix(orders, settings, generated_date=orders[0].date, cache_dir=target)
    if matrix.is_estimated or matrix.fallback_used:
        raise RuntimeError(f"OSRM table unavailable: {matrix.fallback_reason}")

    os.environ["RAAHI_PUBLIC_DEMO"] = "1"
    os.environ["RAAHI_BUILD_ASSETS"] = "1"
    with tempfile.TemporaryDirectory() as temporary:
        service = RaahiService(db_path=Path(temporary) / "assets.sqlite3")
        context = service.get_active_context()
        if len(context["orders"]) != 60:
            raise RuntimeError("Seed-42 demo did not contain 60 orders.")
        route_count = 0
        for plan_name, plan in context["plans"].items():
            for route in plan.routes:
                waypoints = [(settings.depot_lat, settings.depot_lon)]
                waypoints.extend((stop.lat, stop.lon) for stop in route.stops)
                waypoints.append((settings.depot_lat, settings.depot_lon))
                geometry = get_route_geometry(waypoints, settings, cache_dir=target)
                if geometry["geometry_source"] != "osrm_road" or geometry["fallback_used"]:
                    raise RuntimeError(f"OSRM geometry unavailable for {plan_name}/{route.rider_id}: {geometry['fallback_reason']}")
                route_count += 1
                time.sleep(0.35)
        latest = service.storage.load_latest_snapshot("DEMO_SEED42")
        if latest is None:
            raise RuntimeError("Default synthetic plan snapshot was not created.")
        (target / "demo_seed42_plans.json").write_text(
            json.dumps({"fixture": "demo60", "seed": 42, "routing_provider": "osrm", "plans": latest["plans_raw"]}, separators=(",", ":")),
            encoding="utf-8",
        )
    print(f"Bundled model, OSRM matrix, and {route_count} verified road geometries in {target}")


if __name__ == "__main__":
    main()
