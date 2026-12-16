"""Tests for the ₹5.60 arithmetic fixture, savings suppression, ledger reconciliation, and SQLite persistence."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from raahi.costs import (
    build_per_order_ledger,
    compare_plans_savings,
    compute_actual_batch_metrics,
    compute_plan_cost,
    evaluate_cost_formula,
)
from raahi.fixtures import generate_demo_orders, generate_historical_attempts, three_parcel_fixture_orders
from raahi.models import CostBreakdown, ScenarioSettings, ist_to_seconds
from raahi.planning import run_all_plans
from raahi.risk import train_risk_model
from raahi.storage import RaahiStorage, deserialize_plan
from raahi.travel import build_travel_matrix


def test_arithmetic_fixture_560_paise_per_delivery() -> None:
    """Validate exact arithmetic fixture from Antigravity-Build.md Section 4."""
    settings = ScenarioSettings(
        travel_rate_per_km=4.0,
        labour_rate_per_min=2.0,
        retry_cost_rs=60.0,
        contact_cost_rs=1.0,
    )
    a = evaluate_cost_formula(total_km=120.0, total_paid_minutes=900.0, expected_failures=15.0, contact_count=0, settings=settings)
    d = evaluate_cost_formula(total_km=100.0, total_paid_minutes=810.0, expected_failures=10.0, contact_count=0, settings=settings)

    assert a["travel_rs"] == 480.0
    assert a["labour_rs"] == 1800.0
    assert a["retry_rs"] == 900.0
    assert a["expected_total_rs"] == 3180.0

    assert d["travel_rs"] == 400.0
    assert d["labour_rs"] == 1620.0
    assert d["retry_rs"] == 600.0
    assert d["expected_total_rs"] == 2620.0

    bd_a = CostBreakdown("A", 100, 100, True, True, 120.0, 900.0, 15.0, 0, 480.0, 1800.0, 900.0, 0.0, 3180.0, 100)
    bd_d = CostBreakdown("D", 100, 100, True, True, 100.0, 810.0, 10.0, 0, 400.0, 1620.0, 600.0, 0.0, 2620.0, 100)
    cmp = compare_plans_savings({"A": bd_a, "D": bd_d})
    assert not cmp.suppressed
    assert cmp.estimated_saving_total_rs == 560.0
    assert round(cmp.estimated_saving_per_order_rs or 0.0, 2) == 5.60
    assert round(cmp.saving_percent or 0.0, 2) == 17.61


def test_zero_denominator_negative_savings_and_incomplete_suppression() -> None:
    # Zero orders
    bd0_a = CostBreakdown("A", 0, 0, True, True, 0.0, 0.0, 0.0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
    bd0_d = CostBreakdown("D", 0, 0, True, True, 0.0, 0.0, 0.0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
    assert compare_plans_savings({"A": bd0_a, "D": bd0_d}).suppressed

    # Incomplete Plan D suppresses headline savings
    bd_inc_a = CostBreakdown("A", 10, 10, True, True, 10.0, 60.0, 1.0, 0, 40.0, 120.0, 60.0, 0.0, 220.0, 10)
    bd_inc_d = CostBreakdown("D", 10, 9, False, True, 8.0, 50.0, 0.5, 0, 32.0, 100.0, 30.0, 0.0, 162.0, 9)
    cmp_inc = compare_plans_savings({"A": bd_inc_a, "D": bd_inc_d})
    assert cmp_inc.suppressed
    assert cmp_inc.estimated_saving_per_order_rs is None

    # Negative savings when D is more expensive than A (both complete and feasible)
    bd_neg_d = CostBreakdown("D", 10, 10, True, True, 15.0, 80.0, 1.0, 0, 60.0, 160.0, 60.0, 0.0, 280.0, 10)
    cmp_neg = compare_plans_savings({"A": bd_inc_a, "D": bd_neg_d})
    assert not cmp_neg.suppressed
    assert cmp_neg.estimated_saving_total_rs == -60.0
    assert cmp_neg.estimated_saving_per_order_rs == -6.0
    assert (cmp_neg.saving_percent or 0.0) < 0


def test_ledger_reconciliation_contact_accounting_and_rate_change() -> None:
    orders = generate_demo_orders(seed=42)[:15]
    # Mark 1 order as confirmed -> 1 contact
    orders[0] = replace(orders[0], confirmed_start_s=orders[0].window_start_s, confirmed_end_s=orders[0].window_end_s)
    settings1 = ScenarioSettings(travel_rate_per_km=4.0, retry_cost_rs=60.0, contact_cost_rs=1.0)
    settings2 = ScenarioSettings(travel_rate_per_km=8.0, retry_cost_rs=120.0, contact_cost_rs=1.0)

    rb = train_risk_model(generate_historical_attempts(seed=42))
    mat = build_travel_matrix(orders, settings1, generated_date=orders[0].date)
    plans = run_all_plans(orders, mat, settings1, rb, contact_count=1)
    plan_d = plans["D"]

    bd1 = compute_plan_cost(plan_d, len(orders), 1, settings1, risk_available=True)
    bd2 = compute_plan_cost(plan_d, len(orders), 1, settings2, risk_available=True)
    assert bd2.travel_rs == bd1.travel_rs * 2.0
    assert bd2.retry_rs == bd1.retry_rs * 2.0
    assert bd1.contact_rs == 1.0

    allocs, rec = build_per_order_ledger(
        plan_d, orders, settings1, contact_order_ids={orders[0].order_id}, risk_available=True
    )
    assert len(allocs) == len(orders)
    assert abs(rec["sum_travel_rs"] - bd1.travel_rs) < 1e-9
    assert abs(rec["sum_labour_rs"] - bd1.labour_rs) < 1e-9
    assert abs(rec["sum_retry_rs"] - bd1.retry_rs) < 1e-9
    assert abs(rec["sum_contact_rs"] - bd1.contact_rs) < 1e-9
    assert abs(rec["sum_total_rs"] - bd1.expected_total_rs) < 1e-9


def test_sqlite_snapshots_undo_and_isolated_rider_retries(tmp_path: Path) -> None:
    db_path = tmp_path / "test_raahi.sqlite3"
    storage = RaahiStorage(db_path)

    orders = three_parcel_fixture_orders()
    settings = ScenarioSettings()
    rb = train_risk_model(generate_historical_attempts(seed=42))
    mat = build_travel_matrix(orders, settings, generated_date=orders[0].date)
    plans_v1 = run_all_plans(orders, mat, settings, rb, contact_count=0)

    storage.save_batch("B1", "3-Parcel Test", orders, settings)
    snap1_id, ver1 = storage.save_plan_snapshot("B1", "Initial", settings, orders, plans_v1, contact_count=0)
    assert ver1 == 1

    # Confirm A101 -> save snapshot v2 with 1 contact
    storage.apply_confirmation("B1", "A101", ist_to_seconds("16:00"), ist_to_seconds("17:00"))
    _, orders_v2, _ = storage.load_batch("B1")  # type: ignore[misc]
    plans_v2 = run_all_plans(orders_v2, mat, settings, rb, contact_count=1)
    _, ver2 = storage.save_plan_snapshot("B1", "Confirmed A101", settings, orders_v2, plans_v2, contact_count=1)
    assert ver2 == 2

    # Undo by restoring snapshot v1
    snap1 = storage.load_snapshot(snap1_id)
    assert snap1 is not None
    storage.restore_confirmations("B1", snap1["confirmations"])
    _, orders_restored, _ = storage.load_batch("B1")  # type: ignore[misc]
    assert all(not o.has_confirmation for o in orders_restored)
    restored_plan_d = deserialize_plan(snap1["plans_raw"]["D"])
    assert len(restored_plan_d.assigned_order_ids) == 3

    # Rider outcomes: failure on A101 affects ONLY A101; allows 1 retry; prevents duplicate/3rd attempt
    ok1, _ = storage.record_delivery_attempt("B1", "A101", "R1", "failed", "Customer not available")
    assert ok1
    # Sibling A102 can still be delivered independently
    ok2, _ = storage.record_delivery_attempt("B1", "A102", "R1", "delivered", "")
    assert ok2
    # Repeated delivered click rejected
    ok_dup, _ = storage.record_delivery_attempt("B1", "A102", "R1", "delivered", "")
    assert not ok_dup
    # Retry A101 succeeds
    ok_retry, _ = storage.record_delivery_attempt("B1", "A101", "R1", "delivered", "")
    assert ok_retry
    # Further attempt on A101 rejected
    ok_third, _ = storage.record_delivery_attempt("B1", "A101", "R1", "failed", "Late")
    assert not ok_third

    # Batch still has A103 pending -> is_closed_batch is False
    attempts = storage.list_delivery_attempts("B1")
    act_open = compute_actual_batch_metrics(orders_restored, attempts, restored_plan_d, settings, contact_count=0)
    assert not act_open["is_closed_batch"]
    assert act_open["completed_orders"] == 2
    assert act_open["outstanding_orders"] == 1

    # Deliver A103 -> batch closes
    ok3, _ = storage.record_delivery_attempt("B1", "A103", "R1", "delivered", "")
    assert ok3
    attempts_closed = storage.list_delivery_attempts("B1")
    act_closed = compute_actual_batch_metrics(orders_restored, attempts_closed, restored_plan_d, settings, contact_count=0)
    assert act_closed["is_closed_batch"]
    assert act_closed["completed_orders"] == 3
    assert act_closed["failed_first_attempts"] == 1
    assert act_closed["retry_attempts_recorded"] == 1

    # Reset clears everything cleanly
    storage.reset_demo_state()
    assert storage.get_active_batch_id() is None


def test_consistent_rupee_rounding_eliminates_one_paisa_skew(tmp_path: Path) -> None:
    """Ensure headline_savings_primary matches displayed 2dp row differences exactly (no ₹0.01 skew)."""
    bd_s1 = CostBreakdown("S1", 60, 60, True, True, 80.0, 500.0, 20.0, 0, 320.0, 1000.0, 1019.466, 0.0, 2339.466, 60)
    bd_d = CostBreakdown("D", 60, 60, True, True, 60.0, 420.0, 10.0, 0, 240.0, 840.0, 566.274, 0.0, 1646.274, 60)
    cmp = compare_plans_savings({"S1": bd_s1, "D": bd_d}, baseline_key="S1")
    assert not cmp.suppressed
    # round(2339.466, 2) = 2339.47; round(1646.274, 2) = 1646.27 -> exact 693.20 (NOT 693.19)
    assert cmp.estimated_saving_total_rs == 693.20
    assert cmp.estimated_saving_per_order_rs == round(693.20 / 60, 2)

    from fastapi.testclient import TestClient
    from backend.main import create_app

    app = create_app(db_path=tmp_path / "rounding.sqlite3")
    with TestClient(app) as client:
        res = client.get("/api/v1/plans/compare?baseline=S1")
        assert res.status_code == 200
        data = res.json()
        rows = {r["plan_key"]: r for r in data["plans"]}
        assert "S1" in rows and "D" in rows
        sav = data["headline_savings_primary"]
        assert not sav["suppressed"]
        expected_diff = round(rows["S1"]["expected_total_rs"] - rows["D"]["expected_total_rs"], 2)
        assert sav["estimated_saving_total_rs"] == expected_diff
        assert rows["D"]["delta_vs_primary_rs"] == expected_diff


def test_osrm_matrix_ignores_traffic_preset_while_offline_scales(monkeypatch, tmp_path: Path) -> None:
    """Traffic speed/detour apply only to offline Haversine; OSRM uses static OSM durations."""
    orders = three_parcel_fixture_orders()

    s_light = ScenarioSettings(routing_provider="offline_haversine", speed_kmh=25.0, detour_factor=1.15)
    s_heavy = ScenarioSettings(routing_provider="offline_haversine", speed_kmh=12.0, detour_factor=1.60)
    m_light = build_travel_matrix(orders, s_light, cache_dir=tmp_path)
    m_heavy = build_travel_matrix(orders, s_heavy, cache_dir=tmp_path)
    assert m_heavy.distance_m[0][1] > m_light.distance_m[0][1]
    assert m_heavy.duration_s[0][1] > m_light.duration_s[0][1]

    def fake_osrm(nodes, base_url, profile, timeout_s=8.0):
        n = len(nodes)
        dist = [[0 if i == j else 2100 for j in range(n)] for i in range(n)]
        dur = [[0 if i == j else 315 for j in range(n)] for i in range(n)]
        return dist, dur

    monkeypatch.setattr("raahi.travel._fetch_osrm_table", fake_osrm)
    osrm_light = ScenarioSettings(routing_provider="osrm", speed_kmh=25.0, detour_factor=1.15)
    osrm_heavy = ScenarioSettings(routing_provider="osrm", speed_kmh=12.0, detour_factor=1.60)
    mo_light = build_travel_matrix(orders, osrm_light, cache_dir=tmp_path)
    mo_heavy = build_travel_matrix(orders, osrm_heavy, cache_dir=tmp_path)
    assert mo_light.distance_m[0][1] == 2100
    assert mo_heavy.distance_m[0][1] == 2100
    assert mo_light.duration_s[0][1] == 315
    assert mo_heavy.duration_s[0][1] == 315


