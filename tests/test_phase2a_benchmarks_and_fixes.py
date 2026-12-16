"""Phase 2A regression tests: optimal departure wait absorption, stronger baselines, and independent MC validation."""

from __future__ import annotations

import pyvrp
import pyvrp.stop

from raahi.benchmarks import (
    generate_orders_for_seed,
    run_baseline_clarke_wright_cvrp,
    run_baseline_geo_clustering,
    run_baseline_nearest_neighbour,
    simulate_independent_outcomes,
)
from raahi.costs import compute_plan_cost
from raahi.fixtures import generate_demo_orders, generate_historical_attempts
from raahi.grouping import build_compatible_visits
from raahi.models import Order, ScenarioSettings, VisitGroup, ist_to_seconds
from raahi.planning import COST_SCALE, UNPLANNED_PRIZE, run_plan_c, run_plan_d
from raahi.replay import replay_route, verify_plan_coverage
from raahi.risk import train_risk_model
from raahi.travel import build_travel_matrix


def test_replay_absorbs_downstream_wait_and_matches_pyvrp() -> None:
    """Regression test for compute_optimal_departure bug:
    Stop 1 has wide window [09:00, 18:00], Stop 2 opens at [16:00, 18:00].
    Optimal departure must delay beyond 09:00 so Stop 2 has zero mid-route wait,
    matching PyVRP Route.start_time() and Route.wait_duration()."""
    settings = ScenarioSettings(num_riders=1)
    orders = [
        Order(
            order_id="O1", date="2026-12-15", entrance_id="E01", lat=12.9102, lon=77.6378,
            weight_g=500, window_start_s=ist_to_seconds("09:00"), window_end_s=ist_to_seconds("18:00"),
            payment="prepaid", address_type="home", address_complete=1, prior_attempts=0, prior_failures=0,
            preferred_slot="unknown",
        ),
        Order(
            order_id="O2", date="2026-12-15", entrance_id="E02", lat=12.9144, lon=77.6412,
            weight_g=500, window_start_s=ist_to_seconds("16:00"), window_end_s=ist_to_seconds("18:00"),
            payment="prepaid", address_type="home", address_complete=1, prior_attempts=0, prior_failures=0,
            preferred_slot="evening",
        ),
    ]
    mat = build_travel_matrix(orders, settings, generated_date="2026-12-15")
    visits, _ = build_compatible_visits(orders, settings)
    replayed = replay_route("R1", visits, mat, settings, allow_delayed_departure=True)

    assert replayed.is_feasible
    assert replayed.total_wait_s == 0
    assert replayed.departure_s > ist_to_seconds("15:30")

    # Also verify exact match against PyVRP on seed-42 grouped visits
    demo_orders = generate_demo_orders(seed=42)
    demo_mat = build_travel_matrix(demo_orders, settings, generated_date=demo_orders[0].date)
    demo_visits, _ = build_compatible_visits(demo_orders, settings)
    s4 = ScenarioSettings()

    model = pyvrp.Model()
    dlat, dlon = demo_mat.coords[s4.depot_id]
    ld = model.add_location(int(round(dlon * 1e6)), int(round(dlat * 1e6)))
    locs = {s4.depot_id: ld}
    model.add_depot(ld, tw_early=s4.shift_start_s, tw_late=s4.shift_end_s)
    for eid in sorted({v.entrance_id for v in demo_visits}):
        lat, lon = demo_mat.coords[eid]
        locs[eid] = model.add_location(int(round(lon * 1e6)), int(round(lat * 1e6)))
    for v in demo_visits:
        model.add_client(
            locs[v.entrance_id], delivery=[v.total_weight_g], service_duration=v.service_duration_s,
            tw_early=v.earliest_start_s, tw_late=v.latest_start_s, required=False, prize=UNPLANNED_PRIZE,
        )
    model.add_vehicle_type(
        num_available=s4.num_riders, capacity=[s4.rider_capacity_g],
        tw_early=s4.shift_start_s, tw_late=s4.shift_end_s,
        unit_distance_cost=int(round(COST_SCALE * s4.travel_rate_per_km / 1000.0)),
        unit_duration_cost=int(round(COST_SCALE * s4.labour_rate_per_min / 60.0)),
    )
    all_ids = [s4.depot_id] + sorted({v.entrance_id for v in demo_visits})
    for a in all_ids:
        for b in all_ids:
            if a != b:
                model.add_edge(locs[a], locs[b], distance=demo_mat.dist(a, b), duration=demo_mat.dur(a, b))
    res = model.solve(stop=pyvrp.stop.MaxIterations(s4.solver_max_iterations), seed=s4.solver_seed, display=False)
    for idx, r in enumerate(res.best.routes()):
        seq = [demo_visits[act.idx] for act in r.schedule() if act.is_client()]
        rep = replay_route(f"R{idx + 1}", seq, demo_mat, s4)
        assert rep.departure_s == r.start_time()
        assert rep.total_wait_s == r.wait_duration()
        assert rep.total_paid_s == r.duration()


def test_stronger_baselines_and_independent_mc_validation_on_seed42() -> None:
    orders = generate_demo_orders(seed=42)
    settings = ScenarioSettings()
    mat = build_travel_matrix(orders, settings, generated_date=orders[0].date)
    rb = train_risk_model(generate_historical_attempts(seed=42), settings.review_threshold)

    s1 = run_baseline_nearest_neighbour(orders, mat, settings, rb)
    s2 = run_baseline_geo_clustering(orders, mat, settings, rb)
    s3 = run_baseline_clarke_wright_cvrp(orders, mat, settings, rb)
    pc = run_plan_c(orders, mat, settings, rb)
    pd_res = run_plan_d(pc, orders, mat, settings, rb)

    for p in (s1, s2, s3, pc, pd_res):
        assert p.is_complete and p.is_feasible
        assert verify_plan_coverage(p, orders) == []

    bd_s1 = compute_plan_cost(s1, len(orders), 0, settings, True)
    bd_c = compute_plan_cost(pc, len(orders), 0, settings, True)
    bd_d = compute_plan_cost(pd_res, len(orders), 0, settings, True)

    # Plan D improves on strongest heuristic baseline S1 and on Plan C
    assert bd_d.expected_total_rs < bd_c.expected_total_rs < bd_s1.expected_total_rs

    # Independent Monte Carlo DGP also confirms lower true failures and lower mean cost in Plan D vs Plan C
    mc_c = simulate_independent_outcomes(pc, orders, settings, n_trials=500, seed=99)
    mc_d = simulate_independent_outcomes(pd_res, orders, settings, n_trials=500, seed=99)
    assert mc_d["mc_mean_failures"] < mc_c["mc_mean_failures"]
    assert mc_d["mc_mean_total_rs"] < mc_c["mc_mean_total_rs"]


def test_scaled_100_orders_consistent_fleet_complete_and_feasible() -> None:
    orders = generate_orders_for_seed(seed=77, num_orders=100)
    settings = ScenarioSettings(num_riders=7)
    mat = build_travel_matrix(orders, settings, generated_date=orders[0].date)
    rb = train_risk_model(generate_historical_attempts(seed=42), settings.review_threshold)

    pc = run_plan_c(orders, mat, settings, rb)
    pd_res = run_plan_d(pc, orders, mat, settings, rb)
    assert pc.is_complete and pc.is_feasible
    assert pd_res.is_complete and pd_res.is_feasible
    assert verify_plan_coverage(pd_res, orders) == []
