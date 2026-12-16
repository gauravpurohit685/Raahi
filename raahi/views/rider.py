"""Phone-width Rider Manifest view with parcel-level outcome recording, 1 retry, and actuals."""

from __future__ import annotations

from typing import Callable

import streamlit as st

from raahi.costs import compute_actual_batch_metrics, format_inr
from raahi.models import (
    DeliveryAttemptRecord,
    Order,
    PlanResult,
    ScenarioSettings,
    seconds_to_ist,
)

FAILURE_REASONS = [
    "Customer not available",
    "Phone unreachable / no response",
    "COD cash unavailable",
    "Gate / security entry denied",
    "Customer requested later slot",
    "Incomplete or unclear address",
]


def render_rider_view(
    plan: PlanResult,
    orders: list[Order],
    attempts: list[DeliveryAttemptRecord],
    settings: ScenarioSettings,
    contact_count: int,
    on_record_attempt: Callable[[str, str, str, str], tuple[bool, str]],
) -> None:
    """Render mobile-friendly rider manifest with per-parcel status and isolated retry history."""
    st.subheader("Rider Manifest (Mobile Handover View)")
    st.info(
        "**MVP Dispatch Policy:** Replanning applies pre-dispatch to pending batches. "
        "Recorded handovers below are persisted in SQLite; a failed handover affects only that individual parcel "
        "and supports one later retry with full attempt history retained."
    )

    by_order: dict[str, list[DeliveryAttemptRecord]] = {}
    for a in attempts:
        by_order.setdefault(a.order_id, []).append(a)

    # Observed actuals summary (strictly separate from predicted savings)
    actuals = compute_actual_batch_metrics(orders, attempts, plan, settings, contact_count)
    a1, a2, a3, a4 = st.columns(4)
    a1.metric("Completed Deliveries", f"{actuals['completed_orders']} / {actuals['total_orders']}")
    a2.metric("Outstanding Orders", str(actuals["outstanding_orders"]))
    a3.metric("Failed 1st Attempts", str(actuals["failed_first_attempts"]))
    a4.metric(
        "Closed Actual Cost / Order",
        format_inr(float(actuals["actual_cost_per_completed_order_rs"])) if actuals["is_closed_batch"] else "Batch Open",
    )
    st.caption(f"Observed handover tracking (not predicted savings): {actuals['note']}")

    rider_ids = [r.rider_id for r in plan.routes]
    c_sel, c_mode = st.columns([1.2, 1.0])
    with c_sel:
        selected_rider = st.selectbox("Select Rider", options=rider_ids, key="rider_manifest_rider")
    with c_mode:
        phone_width = st.checkbox("Phone-width layout (390 px)", value=True, key="rider_phone_width")

    route = next(r for r in plan.routes if r.rider_id == selected_rider)
    order_map = {o.order_id: o for o in orders}

    container = st.columns([1, 2.2, 1])[1] if phone_width else st.container()
    with container:
        if not route.stops:
            st.info(f"{route.rider_id} has no assigned stops in {plan.plan_name}.")
            return

        st.markdown(
            f"**{route.rider_id}** · Depart `{seconds_to_ist(route.departure_s)}` · "
            f"Return `{seconds_to_ist(route.return_arrival_s)} IST` · "
            f"Load `{route.peak_load_g / 1000:.2f} / {settings.rider_capacity_g / 1000:.1f} kg`"
        )

        for stop in route.stops:
            with st.container(border=True):
                st.markdown(
                    f"**Stop {stop.sequence} · Gate `{stop.entrance_id}`** "
                    f"({seconds_to_ist(stop.service_start_s)}–{seconds_to_ist(stop.service_end_s)} IST)"
                )
                if len(stop.order_ids) > 1:
                    st.caption(
                        f"Shared visit: {len(stop.order_ids)} parcels · {stop.visit_weight_g:,} g · "
                        "Each parcel has its own handover checkbox below."
                    )

                for oid in stop.order_ids:
                    o = order_map[oid]
                    hist = sorted(by_order.get(oid, []), key=lambda x: x.attempt_number)
                    last_status = hist[-1].status if hist else "pending"

                    badge = (
                        "✅ Delivered"
                        if last_status == "delivered"
                        else ("⚠️ Attempt 1 Failed (1 retry left)" if len(hist) == 1 else ("❌ Permanently Failed" if len(hist) >= 2 else "⏳ Pending"))
                    )
                    st.markdown(
                        f"**{oid}** · `{o.weight_g} g` · `{o.payment}` · `{o.address_type}` · **{badge}**"
                    )

                    if hist:
                        hist_txt = " | ".join(
                            f"#{h.attempt_number}: {h.status}" + (f" ({h.failure_reason})" if h.failure_reason else "")
                            for h in hist
                        )
                        st.caption(f"History: {hist_txt}")

                    can_act = (last_status == "pending") or (last_status == "failed" and len(hist) < 2)
                    if can_act:
                        b1, b2 = st.columns(2)
                        with b1:
                            btn_label = "Mark Retry Delivered" if len(hist) == 1 else "Mark Delivered"
                            if st.button(btn_label, key=f"deliv_{oid}_{len(hist)}", width="stretch"):
                                ok, msg = on_record_attempt(oid, route.rider_id, "delivered", "")
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)
                        with b2:
                            reason = st.selectbox(
                                "Failure reason",
                                options=FAILURE_REASONS,
                                key=f"reason_{oid}_{len(hist)}",
                                label_visibility="collapsed",
                            )
                            fail_label = "Mark Retry Failed" if len(hist) == 1 else "Mark Failed"
                            if st.button(fail_label, key=f"fail_{oid}_{len(hist)}", width="stretch"):
                                ok, msg = on_record_attempt(oid, route.rider_id, "failed", reason)
                                if ok:
                                    st.warning(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)

