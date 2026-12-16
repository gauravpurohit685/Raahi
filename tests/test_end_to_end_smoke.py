"""End-to-end offline workflow smoke test simulating full dispatcher + rider lifecycle."""

from __future__ import annotations

from pathlib import Path

from raahi.costs import build_per_order_ledger, compare_plans_savings, compute_plan_cost
from raahi.fixtures import generate_demo_orders, generate_historical_attempts
from raahi.inputs import orders_to_csv_bytes, parse_orders_csv_text
from raahi.models import ScenarioSettings, ist_to_seconds
from raahi.planning import build_review_queue, run_all_plans
from raahi.replay import verify_plan_coverage
from raahi.risk import train_risk_model
from raahi.storage import RaahiStorage, deserialize_plan
from raahi.travel import build_travel_matrix


def test_full_offline_dispatcher_and_rider_workflow(tmp_path: Path) -> None:
    db_path = tmp_path / "smoke.sqlite3"
    storage = RaahiStorage(db_path)

    # 1. Load seeded 60-parcel demo & train 90-day risk model offline
    orders = generate_demo_orders(seed=42)
    settings = ScenarioSettings()
    rb = train_risk_model(generate_historical_attempts(seed=42), review_threshold=settings.review_threshold)
    assert rb.available
    matrix = build_travel_matrix(orders, settings, generated_date=orders[0].date)

    storage.save_batch("SMOKE_DEMO", "Smoke Demo", orders, settings, source_label="demo_seed42", set_active=True)
    plans_v1 = run_all_plans(orders, matrix, settings, rb, contact_count=0)
    for k, p in plans_v1.items():
        assert p.is_complete, f"Plan {k} should serve all 60 demo parcels"
        assert p.is_feasible
        assert verify_plan_coverage(p, orders) == []

    snap1_id, ver1 = storage.save_plan_snapshot("SMOKE_DEMO", "Initial", settings, orders, plans_v1, contact_count=0)
    assert ver1 == 1

    # 2. Inspect E17 shared stop in Plan C/D
    e17_visits = [v for v in plans_v1["D"].visits if v.entrance_id == "E17"]
    assert len(e17_visits) == 1
    assert set(e17_visits[0].order_ids) == {"A101", "A102", "A103"}
    assert e17_visits[0].entry_time_saved_s == 6 * 60

    # 3. Review queue & simulate confirmation for a high-risk order
    queue = build_review_queue(plans_v1["D"], orders, rb, matrix, settings)
    assert len(queue) > 0
    target = next(q for q in queue if q.suggested_slot is not None)
    w_s, w_e = target.suggested_window_ist.split("–")
    storage.apply_confirmation("SMOKE_DEMO", target.order_id, ist_to_seconds(w_s), ist_to_seconds(w_e))
    _, orders_v2, _ = storage.load_batch("SMOKE_DEMO")  # type: ignore[misc]
    contact_count = sum(1 for o in orders_v2 if o.has_confirmation)
    assert contact_count == 1

    plans_v2 = run_all_plans(orders_v2, matrix, settings, rb, contact_count=contact_count)
    _, ver2 = storage.save_plan_snapshot("SMOKE_DEMO", "Confirmed", settings, orders_v2, plans_v2, contact_count=1)
    assert ver2 == 2

    # 4. Compare A-D costs & check ledger reconciliation
    bds = {
        k: compute_plan_cost(plans_v2[k], len(orders_v2), contact_count, settings, risk_available=True)
        for k in ("A", "B", "C", "D")
    }
    cmp = compare_plans_savings(bds)
    assert not cmp.suppressed
    assert cmp.estimated_saving_per_order_rs is not None
    assert cmp.estimated_saving_total_rs is not None

    allocs, rec = build_per_order_ledger(
        plans_v2["D"], orders_v2, settings, contact_order_ids={target.order_id}, risk_available=True
    )
    assert len(allocs) == 60
    assert abs(rec["sum_total_rs"] - bds["D"].expected_total_rs) < 1e-9

    # 5. Export batch CSV and verify re-import round-trip
    exported = orders_to_csv_bytes(orders).decode("utf-8")
    reparsed, errs = parse_orders_csv_text(exported)
    assert errs == [] and len(reparsed) == 60

    # 6. Record a failed handover on A101 and verify persistence across "reload"
    rider_a101 = next(r.rider_id for r in plans_v2["D"].routes if any("A101" in s.order_ids for s in r.stops))
    ok, _ = storage.record_delivery_attempt("SMOKE_DEMO", "A101", rider_a101, "failed", "Customer not available")
    assert ok

    # Simulate fresh storage instance reload from SQLite
    reloaded = RaahiStorage(db_path)
    assert reloaded.get_active_batch_id() == "SMOKE_DEMO"
    latest_snap = reloaded.load_latest_snapshot("SMOKE_DEMO")
    assert latest_snap is not None
    assert latest_snap["version_num"] == 2
    reloaded_plan_d = deserialize_plan(latest_snap["plans_raw"]["D"])
    assert len(reloaded_plan_d.assigned_order_ids) == 60
    attempts = reloaded.list_delivery_attempts("SMOKE_DEMO")
    assert len(attempts) == 1
    assert attempts[0].order_id == "A101" and attempts[0].status == "failed"

    # Undo to snap1 restores unconfirmed state cleanly
    s1 = reloaded.load_snapshot(snap1_id)
    assert s1 is not None
    reloaded.restore_confirmations("SMOKE_DEMO", s1["confirmations"])
    _, orders_undone, _ = reloaded.load_batch("SMOKE_DEMO")  # type: ignore[misc]
    assert all(not o.has_confirmation for o in orders_undone)

