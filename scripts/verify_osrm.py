"""Standalone OSRM real-road connectivity, matrix, geometry, cache, and fallback verifier.

Usage (Windows PowerShell):
    .\\.venv\\Scripts\\python.exe scripts\\verify_osrm.py --endpoint https://router.project-osrm.org
    .\\.venv\\Scripts\\python.exe scripts\\verify_osrm.py --endpoint http://127.0.0.1:5000
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from raahi.costs import compute_plan_cost
from raahi.fixtures import generate_historical_attempts
from raahi.models import Order, ScenarioSettings, ist_to_seconds
from raahi.planning import run_plan_c, run_plan_d
from raahi.risk import train_risk_model
from raahi.travel import (
    build_travel_matrix,
    classify_routing_mode,
    clear_matrix_cache,
    get_route_geometry,
)


def build_bengaluru_verification_orders() -> list[Order]:
    """Small 4-point representative Bengaluru route well within public OSRM demo limits."""
    return [
        Order(
            order_id="VER01",
            date="2026-12-15",
            entrance_id="ENT_HSR_S2",
            lat=12.9089,
            lon=77.6416,
            weight_g=800,
            window_start_s=ist_to_seconds("10:00"),
            window_end_s=ist_to_seconds("13:00"),
            payment="prepaid",
            address_type="home",
            address_complete=1,
            prior_attempts=0,
            prior_failures=0,
            preferred_slot="morning",
        ),
        Order(
            order_id="VER02",
            date="2026-12-15",
            entrance_id="ENT_KRM_4B",
            lat=12.9344,
            lon=77.6269,
            weight_g=1100,
            window_start_s=ist_to_seconds("11:00"),
            window_end_s=ist_to_seconds("15:00"),
            payment="COD",
            address_type="office",
            address_complete=1,
            prior_attempts=1,
            prior_failures=0,
            preferred_slot="afternoon",
        ),
        Order(
            order_id="VER03",
            date="2026-12-15",
            entrance_id="ENT_BTM_2S",
            lat=12.9166,
            lon=77.6101,
            weight_g=950,
            window_start_s=ist_to_seconds("14:00"),
            window_end_s=ist_to_seconds("17:30"),
            payment="COD",
            address_type="home",
            address_complete=1,
            prior_attempts=2,
            prior_failures=1,
            preferred_slot="evening",
        ),
    ]


def run_osrm_diagnostics(endpoint: str, profile: str = "driving") -> dict:
    """Execute live matrix, geometry, cache, solver integration, and offline fallback checks."""
    orders = build_bengaluru_verification_orders()
    clear_matrix_cache()
    tmp_cache = Path(tempfile.mkdtemp(prefix="raahi_osrm_diag_"))

    settings_live = ScenarioSettings(
        num_riders=2,
        routing_provider="osrm",
        osrm_base_url=endpoint,
        osrm_profile=profile,
    )

    # 1. Live Table API check
    mat_live = build_travel_matrix(orders, settings_live, generated_date="2026-12-15", cache_dir=tmp_cache)
    mode_live = classify_routing_mode(
        settings_live.routing_provider, mat_live.is_estimated, mat_live.fallback_used, mat_live.cache_hit
    )

    asymmetric_pairs = 0
    for i in range(len(mat_live.location_ids)):
        for j in range(i + 1, len(mat_live.location_ids)):
            if mat_live.distance_m[i][j] != mat_live.distance_m[j][i] or mat_live.duration_s[i][j] != mat_live.duration_s[j][i]:
                asymmetric_pairs += 1

    # 2. Live Route API geometry check
    waypoints = [
        (settings_live.depot_lat, settings_live.depot_lon),
        (orders[0].lat, orders[0].lon),
        (orders[1].lat, orders[1].lon),
        (orders[2].lat, orders[2].lon),
        (settings_live.depot_lat, settings_live.depot_lon),
    ]
    geom_live = get_route_geometry(waypoints, settings_live, cache_dir=tmp_cache)

    # 3. Cached read check
    mat_cached = build_travel_matrix(orders, settings_live, generated_date="2026-12-15", cache_dir=tmp_cache)
    geom_cached = get_route_geometry(waypoints, settings_live, cache_dir=tmp_cache)
    mode_cached = classify_routing_mode(
        settings_live.routing_provider, mat_cached.is_estimated, mat_cached.fallback_used, mat_cached.cache_hit
    )

    # 4. Optimisation + Financial Integration
    rb = train_risk_model(generate_historical_attempts(seed=42), settings_live.review_threshold)
    plan_c = run_plan_c(orders, mat_live, settings_live, rb)
    plan_d = run_plan_d(plan_c, orders, mat_live, settings_live, rb, allow_parcel_split=True)
    cost_d = compute_plan_cost(plan_d, len(orders), 0, settings_live, risk_available=rb.available)

    # 5. Unreachable endpoint offline fallback check
    clear_matrix_cache()
    settings_unreachable = ScenarioSettings(
        num_riders=2,
        routing_provider="osrm",
        osrm_base_url="http://127.0.0.1:59999",
        osrm_profile=profile,
    )
    mat_fb = build_travel_matrix(orders, settings_unreachable, generated_date="2026-12-15", cache_dir=tmp_cache / "fb")
    geom_fb = get_route_geometry(waypoints, settings_unreachable, cache_dir=tmp_cache / "fb")

    live_verified = (not mat_live.is_estimated) and (not mat_live.fallback_used) and (geom_live["geometry_source"] == "osrm_road")

    return {
        "live_osrm_verified": live_verified,
        "status": "VERIFIED_LIVE" if live_verified else "UNVERIFIED_EXTERNAL_ENDPOINT_FALLBACK_VERIFIED",
        "endpoint": endpoint,
        "profile": profile,
        "live_matrix": {
            "source": mat_live.source,
            "profile": mat_live.profile,
            "units": mat_live.units,
            "routing_mode": mode_live,
            "cache_hit": mat_live.cache_hit,
            "is_estimated": mat_live.is_estimated,
            "fallback_used": mat_live.fallback_used,
            "fallback_reason": mat_live.fallback_reason,
            "asymmetric_pairs_detected": asymmetric_pairs,
            "hub_to_first_dist_m": mat_live.dist(settings_live.depot_id, orders[0].entrance_id),
            "hub_to_first_dur_s": mat_live.dur(settings_live.depot_id, orders[0].entrance_id),
        },
        "live_geometry": {
            "geometry_source": geom_live["geometry_source"],
            "point_count": len(geom_live["coordinates"]),
            "waypoint_count": len(waypoints),
            "road_following_polyline": len(geom_live["coordinates"]) > len(waypoints),
            "cache_hit": geom_live.get("cache_hit", False),
            "fallback_used": geom_live["fallback_used"],
        },
        "cached_verification": {
            "matrix_routing_mode": mode_cached,
            "matrix_cache_hit": mat_cached.cache_hit,
            "geometry_cache_hit": geom_cached.get("cache_hit", False),
        },
        "solver_and_financial_flow": {
            "plan_d_feasible": plan_d.is_feasible,
            "plan_d_complete": plan_d.is_complete,
            "total_km": round(cost_d.total_km, 2),
            "total_paid_minutes": round(cost_d.total_paid_minutes, 1),
            "expected_total_rs": round(cost_d.expected_total_rs, 2),
        },
        "offline_fallback_verification": {
            "fallback_used": mat_fb.fallback_used,
            "is_estimated": mat_fb.is_estimated,
            "geometry_source": geom_fb["geometry_source"],
            "fallback_reason": mat_fb.fallback_reason,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Raahi Standalone OSRM Connectivity & Financial Integration Verifier")
    parser.add_argument("--endpoint", default="https://router.project-osrm.org", help="OSRM base URL")
    parser.add_argument("--profile", default="driving", help="OSRM profile (e.g. driving)")
    args = parser.parse_args()

    report = run_osrm_diagnostics(args.endpoint, args.profile)
    print(json.dumps(report, indent=2))
    if not report["live_osrm_verified"]:
        print(
            "\nNOTE: Live OSRM endpoint was unreachable in this environment; "
            "offline fallback verified, live integration remains UNVERIFIED.",
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
