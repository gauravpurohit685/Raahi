"""Tests for Plan A-C routing, independent replay, hand-checked route math, and stress partial plans."""

from __future__ import annotations

import json
from dataclasses import replace

from raahi.fixtures import generate_demo_orders, generate_stress_orders, three_parcel_fixture_orders
from raahi.models import Order, ScenarioSettings, VisitGroup, ist_to_seconds
from raahi.planning import run_plan_a, run_plan_b, run_plan_c
from raahi.replay import replay_route, verify_plan_coverage
from raahi.travel import build_travel_matrix, load_local_matrix_json


def test_hand_calculated_tiny_route_units_and_depot_return() -> None:
    # 1 rider, 2 stops on a line: HUB -> S1 (1000m, 180s), S1 -> S2 (2000m, 360s), S2 -> HUB (3000m, 540s)
    settings = ScenarioSettings(num_riders=1, rider_capacity_g=10000)
    raw_mat = {
        "location_ids": ["HUB_HSR", "S1", "S2"],
        "coords": {"HUB_HSR": [12.91, 77.64], "S1": [12.92, 77.64], "S2": [12.93, 77.64]},
        "distance_m": [[0, 1000, 3000], [1000, 0, 2000], [3000, 2000, 0]],
        "duration_s": [[0, 180, 540], [180, 0, 360], [540, 360, 0]],
        "source": "unit_test",
        "profile": "test",
        "units": "metres,seconds",
        "generated_date": "2026-12-15",
    }
    mat, errs = load_local_matrix_json(json.dumps(raw_mat))
    assert mat is not None and errs == []

    v1 = VisitGroup(
        visit_id="V1", entrance_id="S1", lat=12.92, lon=77.64, order_ids=("O1",),
        total_weight_g=1000, service_duration_s=300,
        earliest_start_s=ist_to_seconds("09:00"),
        latest_start_s=ist_to_seconds("10:00"),
        effective_window_end_s=ist_to_seconds("10:05"),
        entry_time_saved_s=0,
    )
    v2 = VisitGroup(
        visit_id="V2", entrance_id="S2", lat=12.93, lon=77.64, order_ids=("O2",),
        total_weight_g=1500, service_duration_s=300,
        earliest_start_s=ist_to_seconds("09:30"),
        latest_start_s=ist_to_seconds("11:00"),
        effective_window_end_s=ist_to_seconds("11:05"),
        entry_time_saved_s=0,
    )
    route = replay_route("R1", [v1, v2], mat, settings, allow_delayed_departure=False)
    assert route.is_feasible
    assert route.departure_s == ist_to_seconds("09:00")
    # Stop 1: arrive 09:03, service 09:03-09:08
    assert route.stops[0].arrival_s == ist_to_seconds("09:03")
    assert route.stops[0].service_end_s == ist_to_seconds("09:08")
    # Stop 2: travel 6m -> arrive 09:14, wait 16m until 09:30, service 09:30-09:35
    assert route.stops[1].arrival_s == ist_to_seconds("09:14")
    assert route.stops[1].wait_s == 16 * 60
    assert route.stops[1].service_end_s == ist_to_seconds("09:35")
    # Return: 9m -> 09:44
    assert route.return_arrival_s == ist_to_seconds("09:44")
    assert route.total_distance_m == 6000
    assert route.total_travel_s == (180 + 360 + 540)
    assert route.total_service_s == 600
    assert route.total_wait_s == 16 * 60
    assert route.total_paid_s == 44 * 60
    assert route.peak_load_g == 2500


def test_demo_60_orders_plans_abc_full_coverage_and_feasible() -> None:
    orders = generate_demo_orders(seed=42)
    settings = ScenarioSettings()
    matrix = build_travel_matrix(orders, settings, generated_date=orders[0].date)

    plan_a = run_plan_a(orders, matrix, settings)
    plan_b = run_plan_b(orders, matrix, settings)
    plan_c = run_plan_c(orders, matrix, settings)

    for p in (plan_a, plan_b, plan_c):
        assert p.is_complete, f"Plan {p.plan_name} incomplete: {p.unassigned}"
        assert p.is_feasible
        assert verify_plan_coverage(p, orders) == []
        assert len(p.assigned_order_ids) == 60
        for r in p.routes:
            assert r.peak_load_g <= settings.rider_capacity_g
            assert r.return_arrival_s <= settings.shift_end_s

    # Plan C should consolidate visits significantly below 60
    assert len(plan_c.visits) < len(plan_b.visits)
    assert plan_c.total_entry_saved_s > 0


def test_stress_fixture_overweight_and_partial_coverage_explicit() -> None:
    orders = generate_stress_orders(seed=42)
    settings = ScenarioSettings()
    matrix = build_travel_matrix(orders, settings, generated_date=orders[0].date)

    plan_c = run_plan_c(orders, matrix, settings)
    assert verify_plan_coverage(plan_c, orders) == []
    assert plan_c.is_feasible  # Returned routes are feasible partial routes
    assert not plan_c.is_complete
    # Overweight order S201 (16,500 g > 15,000 g) must be explicitly in unassigned
    unassigned_map = {u.order_id: u for u in plan_c.unassigned}
    assert "S201" in unassigned_map
    assert unassigned_map["S201"].reason_code == "exceeds_capacity"


def test_unavailable_road_edge_diagnosed_cleanly() -> None:
    orders = three_parcel_fixture_orders()[:1]
    settings = ScenarioSettings(num_riders=1)
    raw_mat = {
        "location_ids": ["HUB_HSR", "E17"],
        "coords": {"HUB_HSR": [12.9116, 77.6389], "E17": [12.9121, 77.6446]},
        "distance_m": [[0, 10**9], [500, 0]],
        "duration_s": [[0, 10**9], [100, 0]],
        "source": "blocked_road_test",
        "profile": "test",
        "units": "metres,seconds",
        "generated_date": "2026-12-15",
    }
    # Directly construct matrix bypassing reachability check to verify planner handles blocked roads
    from raahi.models import TravelMatrix

    mat = TravelMatrix(
        location_ids=raw_mat["location_ids"],
        coords={k: tuple(v) for k, v in raw_mat["coords"].items()},  # type: ignore[misc]
        distance_m=raw_mat["distance_m"],
        duration_s=raw_mat["duration_s"],
        source="blocked",
        profile="test",
        units="m,s",
        generated_date="2026-12-15",
    )
    plan_a = run_plan_a(orders, mat, settings)
    assert not plan_a.is_complete
    assert plan_a.unassigned[0].reason_code == "unavailable_road"

