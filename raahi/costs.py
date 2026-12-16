"""Shared cost function, A-D comparison deltas, per-order ledger, and closed-batch actuals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from raahi.models import (
    CostBreakdown,
    DeliveryAttemptRecord,
    Order,
    OrderCostAllocation,
    PlanResult,
    ScenarioSettings,
    seconds_to_ist,
)


def format_inr(amount: float, decimals: int = 2) -> str:
    """Format a number in Indian numbering style with rupee symbol (e.g. ₹1,23,456.78)."""
    neg = amount < 0
    val = abs(amount)
    fixed = f"{val:.{decimals}f}"
    if "." in fixed:
        int_part, dec_part = fixed.split(".")
        suffix = f".{dec_part}"
    else:
        int_part = fixed
        suffix = ""

    if len(int_part) > 3:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        formatted_int = ",".join(reversed(groups)) + "," + last3
    else:
        formatted_int = int_part

    sign = "-" if neg else ""
    return f"{sign}₹{formatted_int}{suffix}"


def compute_labour_cost_rs(total_paid_minutes: float, settings: ScenarioSettings) -> float:
    """Compute fleet labour cost in rupees under either active_route or fixed_shift payment."""
    if settings.payment_model == "fixed_shift":
        shift_minutes = max(0.0, (settings.shift_end_s - settings.shift_start_s) / 60.0)
        return settings.num_riders * shift_minutes * settings.labour_rate_per_min
    return total_paid_minutes * settings.labour_rate_per_min


def evaluate_cost_formula(
    total_km: float,
    total_paid_minutes: float,
    expected_failures: float,
    contact_count: int,
    settings: ScenarioSettings,
    risk_available: bool = True,
) -> dict[str, float]:
    """Pure cost formula evaluation used identically across Plans A-D and arithmetic tests."""
    travel_rs = total_km * settings.travel_rate_per_km
    labour_rs = compute_labour_cost_rs(total_paid_minutes, settings)
    retry_rs = (expected_failures * settings.retry_cost_rs) if risk_available else 0.0
    contact_rs = contact_count * settings.contact_cost_rs
    total_rs = travel_rs + labour_rs + retry_rs + contact_rs
    return {
        "travel_rs": travel_rs,
        "labour_rs": labour_rs,
        "retry_rs": retry_rs,
        "contact_rs": contact_rs,
        "expected_total_rs": total_rs,
    }


def compute_plan_cost(
    plan: PlanResult,
    original_order_count: int,
    contact_count: int,
    settings: ScenarioSettings,
    risk_available: bool = True,
) -> CostBreakdown:
    """Compute exact auditable CostBreakdown for a PlanResult using full internal precision."""
    total_km = plan.total_distance_m / 1000.0
    total_paid_minutes = plan.total_paid_s / 60.0

    assigned_ids = plan.assigned_order_ids
    if risk_available and plan.parcel_risks:
        expected_failures = sum(
            plan.parcel_risks[oid].failure_prob
            for oid in assigned_ids
            if oid in plan.parcel_risks
        )
    else:
        expected_failures = 0.0

    parts = evaluate_cost_formula(
        total_km=total_km,
        total_paid_minutes=total_paid_minutes,
        expected_failures=expected_failures,
        contact_count=contact_count,
        settings=settings,
        risk_available=risk_available,
    )

    on_time_count = 0
    if plan.is_feasible:
        for r in plan.routes:
            if r.is_feasible:
                for st in r.stops:
                    if st.service_end_s <= st.effective_window_end_s:
                        on_time_count += len(st.order_ids)

    return CostBreakdown(
        plan_name=plan.plan_name,
        original_order_count=original_order_count,
        assigned_order_count=len(assigned_ids),
        is_complete=plan.is_complete,
        is_feasible=plan.is_feasible,
        total_km=total_km,
        total_paid_minutes=total_paid_minutes,
        expected_failures=expected_failures,
        contact_count=contact_count,
        travel_rs=parts["travel_rs"],
        labour_rs=parts["labour_rs"],
        retry_rs=parts["retry_rs"],
        contact_rs=parts["contact_rs"],
        expected_total_rs=parts["expected_total_rs"],
        on_time_count=on_time_count,
        risk_available=risk_available,
        payment_model=settings.payment_model,
    )


@dataclass(frozen=True)
class SavingsComparison:
    """Structured A-D comparison with headline suppression rules and sequential step deltas."""

    suppressed: bool
    suppression_reason: str
    estimated_saving_total_rs: float | None
    estimated_saving_per_order_rs: float | None
    saving_percent: float | None
    step_deltas: list[dict[str, float | str]]


def compare_plans_savings(
    breakdowns: dict[str, CostBreakdown],
    baseline_key: str = "A",
) -> SavingsComparison:
    """Compute step deltas and headline baseline vs Plan D savings.

    Suppresses headline savings if zero orders, zero baseline cost, or if baseline or D omits
    an original parcel or violates a hard constraint. Allows negative savings (losses).
    """
    step_pairs = [
        ("A", "B", "Routing (A → B)"),
        ("S1", "B", "Routing vs Seq-NN (S1 → B)"),
        ("B", "C", "Grouping (B → C)"),
        ("C", "D", "Risk rescheduling (C → D)"),
    ]
    step_deltas: list[dict[str, float | str]] = []
    for prev_k, next_k, label in step_pairs:
        if prev_k in breakdowns and next_k in breakdowns:
            p = breakdowns[prev_k]
            n = breakdowns[next_k]
            step_deltas.append(
                {
                    "step": label,
                    "from_plan": prev_k,
                    "to_plan": next_k,
                    "travel_saving_rs": p.travel_rs - n.travel_rs,
                    "labour_saving_rs": p.labour_rs - n.labour_rs,
                    "retry_saving_rs": p.retry_rs - n.retry_rs,
                    "contact_saving_rs": p.contact_rs - n.contact_rs,
                    "total_saving_rs": p.expected_total_rs - n.expected_total_rs,
                    "km_change": n.total_km - p.total_km,
                    "minutes_change": n.total_paid_minutes - p.total_paid_minutes,
                    "expected_failures_change": n.expected_failures - p.expected_failures,
                }
            )

    if baseline_key not in breakdowns or "D" not in breakdowns:
        return SavingsComparison(
            suppressed=True,
            suppression_reason=f"Both Plan {baseline_key} (baseline) and Plan D are required for headline savings.",
            estimated_saving_total_rs=None,
            estimated_saving_per_order_rs=None,
            saving_percent=None,
            step_deltas=step_deltas,
        )

    plan_base = breakdowns[baseline_key]
    plan_d = breakdowns["D"]

    if plan_base.original_order_count <= 0:
        return SavingsComparison(
            suppressed=True,
            suppression_reason="Zero original orders: savings per order is undefined.",
            estimated_saving_total_rs=None,
            estimated_saving_per_order_rs=None,
            saving_percent=None,
            step_deltas=step_deltas,
        )

    if not (plan_base.is_complete and plan_base.is_feasible):
        return SavingsComparison(
            suppressed=True,
            suppression_reason=f"Plan {baseline_key} omits original parcels or violates hard constraints; headline savings suppressed.",
            estimated_saving_total_rs=None,
            estimated_saving_per_order_rs=None,
            saving_percent=None,
            step_deltas=step_deltas,
        )

    if not (plan_d.is_complete and plan_d.is_feasible):
        return SavingsComparison(
            suppressed=True,
            suppression_reason="Plan D omits original parcels or violates hard constraints; headline savings suppressed.",
            estimated_saving_total_rs=None,
            estimated_saving_per_order_rs=None,
            saving_percent=None,
            step_deltas=step_deltas,
        )

    if plan_base.expected_total_rs <= 0:
        return SavingsComparison(
            suppressed=True,
            suppression_reason=f"Plan {baseline_key} baseline cost is zero; percentage saving is undefined.",
            estimated_saving_total_rs=None,
            estimated_saving_per_order_rs=None,
            saving_percent=None,
            step_deltas=step_deltas,
        )

    base_total = round(plan_base.expected_total_rs, 2)
    d_total = round(plan_d.expected_total_rs, 2)
    diff = round(base_total - d_total, 2)
    per_order = round(diff / plan_base.original_order_count, 2)
    pct = round(100.0 * diff / base_total, 2)

    return SavingsComparison(
        suppressed=False,
        suppression_reason="",
        estimated_saving_total_rs=diff,
        estimated_saving_per_order_rs=per_order,
        saving_percent=pct,
        step_deltas=step_deltas,
    )


def build_per_order_ledger(
    plan: PlanResult,
    orders: Iterable[Order],
    settings: ScenarioSettings,
    contact_order_ids: set[str] | None = None,
    extra_contact_count: int = 0,
    risk_available: bool = True,
) -> tuple[list[OrderCostAllocation], dict[str, float]]:
    """Allocate rider travel and paid time equally across each rider's parcels, plus individual retry/contact.

    Returns (allocations, reconciliation_summary). Exact sums reconcile to plan total.
    """
    order_map = {o.order_id: o for o in orders}
    confirmed_ids = (
        set(contact_order_ids)
        if contact_order_ids is not None
        else {o.order_id for o in order_map.values() if o.has_confirmation}
    )

    allocations: list[OrderCostAllocation] = []
    assigned_confirmed = 0
    total_assigned_parcels = sum(len(st.order_ids) for r in plan.routes for st in r.stops)
    fixed_shift_total_labour_rs = (
        compute_labour_cost_rs(0.0, settings) if settings.payment_model == "fixed_shift" else 0.0
    )

    for route in plan.routes:
        rider_orders: list[tuple[str, str, int]] = []  # (order_id, visit_id, eta_s)
        for st in route.stops:
            for oid in st.order_ids:
                rider_orders.append((oid, st.visit_id, st.service_start_s))

        n_parcels = len(rider_orders)
        if n_parcels == 0:
            continue

        rider_travel_rs = (route.total_distance_m / 1000.0) * settings.travel_rate_per_km
        share_travel = rider_travel_rs / n_parcels

        if settings.payment_model == "fixed_shift":
            share_labour = fixed_shift_total_labour_rs / max(1, total_assigned_parcels)
            alloc_note = (
                f"Equal 1/{n_parcels} share of {route.rider_id} travel + "
                f"1/{total_assigned_parcels} fixed-shift payroll + parcel retry/contact"
            )
        else:
            rider_labour_rs = (route.total_paid_s / 60.0) * settings.labour_rate_per_min
            share_labour = rider_labour_rs / n_parcels
            alloc_note = (
                f"Equal 1/{n_parcels} share of {route.rider_id} route travel & time "
                f"+ parcel retry/contact"
            )

        for oid, vid, eta_s in rider_orders:
            prisk = plan.parcel_risks.get(oid) if risk_available else None
            p_fail = prisk.failure_prob if prisk is not None else 0.0
            retry_rs = p_fail * settings.retry_cost_rs if risk_available else 0.0
            c_rs = settings.contact_cost_rs if oid in confirmed_ids else 0.0
            if oid in confirmed_ids:
                assigned_confirmed += 1

            total_rs = share_travel + share_labour + retry_rs + c_rs
            allocations.append(
                OrderCostAllocation(
                    order_id=oid,
                    rider_id=route.rider_id,
                    visit_id=vid,
                    allocated_travel_rs=share_travel,
                    allocated_labour_rs=share_labour,
                    expected_retry_rs=retry_rs,
                    contact_rs=c_rs,
                    allocated_total_rs=total_rs,
                    failure_prob=p_fail,
                    eta_ist=seconds_to_ist(eta_s),
                    allocation_note=alloc_note,
                )
            )

    # Reconcile any extra contacts (e.g. if a confirmed order was unassigned)
    unallocated_contacts = max(0, (len(confirmed_ids) - assigned_confirmed) + extra_contact_count)
    unallocated_contact_rs = unallocated_contacts * settings.contact_cost_rs

    reconcile = {
        "sum_travel_rs": sum(a.allocated_travel_rs for a in allocations),
        "sum_labour_rs": sum(a.allocated_labour_rs for a in allocations),
        "sum_retry_rs": sum(a.expected_retry_rs for a in allocations),
        "sum_contact_rs": sum(a.contact_rs for a in allocations) + unallocated_contact_rs,
        "sum_total_rs": sum(a.allocated_total_rs for a in allocations) + unallocated_contact_rs,
        "unallocated_contact_rs": unallocated_contact_rs,
    }
    return allocations, reconcile


def compute_actual_batch_metrics(
    orders: list[Order],
    attempts: list[DeliveryAttemptRecord],
    active_plan: PlanResult | None,
    settings: ScenarioSettings,
    contact_count: int,
) -> dict[str, float | int | bool | str]:
    """Compute observed delivery metrics strictly separate from predicted savings.

    Reports actual cost per distinct completed order only when all orders are closed
    (every parcel delivered or exhausted its 1 retry). Never labels predictions as realised savings.
    """
    total_orders = len(orders)
    by_order: dict[str, list[DeliveryAttemptRecord]] = {}
    for a in attempts:
        by_order.setdefault(a.order_id, []).append(a)

    completed_orders = 0
    failed_first_attempts = 0
    retry_attempts_recorded = 0
    permanently_failed = 0
    outstanding_orders = 0

    for o in orders:
        recs = sorted(by_order.get(o.order_id, []), key=lambda x: x.attempt_number)
        if not recs:
            outstanding_orders += 1
            continue
        if recs[0].status == "failed":
            failed_first_attempts += 1
        if len(recs) >= 2:
            retry_attempts_recorded += 1
        final_status = recs[-1].status
        if final_status == "delivered":
            completed_orders += 1
        elif len(recs) >= 2:
            permanently_failed += 1
        else:
            outstanding_orders += 1

    is_closed = (total_orders > 0) and (outstanding_orders == 0)
    # Observed retry cost: each retry attempt recorded or failed first attempt incurs assumed retry_cost_rs
    observed_retry_events = retry_attempts_recorded if is_closed else failed_first_attempts
    observed_retry_cost_rs = observed_retry_events * settings.retry_cost_rs

    if active_plan is not None:
        route_travel_rs = (active_plan.total_distance_m / 1000.0) * settings.travel_rate_per_km
        route_labour_rs = compute_labour_cost_rs(active_plan.total_paid_s / 60.0, settings)
    else:
        route_travel_rs = 0.0
        route_labour_rs = 0.0

    observed_total_rs = route_travel_rs + route_labour_rs + observed_retry_cost_rs + (contact_count * settings.contact_cost_rs)
    cost_per_completed = (observed_total_rs / completed_orders) if (is_closed and completed_orders > 0) else 0.0

    return {
        "total_orders": total_orders,
        "completed_orders": completed_orders,
        "outstanding_orders": outstanding_orders,
        "failed_first_attempts": failed_first_attempts,
        "retry_attempts_recorded": retry_attempts_recorded,
        "permanently_failed": permanently_failed,
        "is_closed_batch": is_closed,
        "observed_retry_cost_rs": observed_retry_cost_rs,
        "planned_route_travel_labour_rs": route_travel_rs + route_labour_rs,
        "observed_total_rs": observed_total_rs,
        "actual_cost_per_completed_order_rs": cost_per_completed,
        "note": (
            "Closed batch: observed handover counts combined with planned route travel/labour."
            if is_closed
            else "Batch open: complete or close remaining orders before computing final cost per completed delivery."
        ),
    }

