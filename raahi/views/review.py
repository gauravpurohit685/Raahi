"""Review queue, slot risk explanation, simulated confirmation panel, and snapshot undo."""

from __future__ import annotations

from typing import Callable

import streamlit as st

from raahi.costs import format_inr
from raahi.models import Order, PlanResult, ScenarioSettings, TravelMatrix, ist_to_seconds, seconds_to_ist
from raahi.planning import build_review_queue
from raahi.risk import RiskModelBundle


def render_review_view(
    plans: dict[str, PlanResult],
    orders: list[Order],
    matrix: TravelMatrix,
    settings: ScenarioSettings,
    risk_bundle: RiskModelBundle | None,
    snapshots: list[dict],
    on_confirm_and_replan: Callable[[str, int, int], tuple[bool, str]],
    on_restore_snapshot: Callable[[str], tuple[bool, str]],
) -> None:
    """Render high-risk review queue, confirmation simulator, and snapshot history."""
    st.subheader("Risk Review Queue & Simulated Confirmation")

    if risk_bundle is None or not risk_bundle.available:
        st.warning(
            "Risk model is unavailable. Routing-only results are shown in Routes & Savings, "
            "and risk scoring / review recommendations are disabled."
        )
        return

    st.caption(
        f"Model `{risk_bundle.model_version}` · Review threshold: `{settings.review_threshold:.0%}` · "
        "Orders are never auto-cancelled. Factor notes describe fitted logistic associations, not causal effects."
    )

    plan_for_review = plans["D"]
    queue = build_review_queue(plan_for_review, orders, risk_bundle, matrix, settings)

    if not queue:
        st.success("No orders have avoidable retry reductions or exceed the review threshold under Plan D.")
    else:
        above_thresh = sum(1 for q in queue if q.current_prob >= settings.review_threshold)
        st.write(
            f"**{len(queue)}** parcel(s) ranked by expected avoidable retry cost "
            f"(**{above_thresh}** currently ≥ {settings.review_threshold:.0%} threshold)."
        )
        q_rows = [
            {
                "Order ID": q.order_id,
                "Entrance": q.entrance_id,
                "Rider": q.rider_id,
                "ETA (IST)": f"{q.current_eta_ist} ({q.current_slot})",
                "Current P(fail)": f"{q.current_prob:.1%}",
                "Suggested Slot": q.suggested_slot or "None",
                "Suggested Window": q.suggested_window_ist,
                "Alt P(fail)": f"{q.suggested_prob:.1%}" if q.suggested_slot else "—",
                "Avoidable Retry": format_inr(q.avoidable_retry_rs),
                "Route Cost Δ": format_inr(q.estimated_route_delta_rs) if q.estimated_route_delta_rs is not None else "Blocked",
                "Feasibility": q.fit_status,
                "Key Factors": "; ".join(q.top_factors),
                "Confirmed": "Yes" if q.confirmed else "No",
            }
            for q in queue
        ]
        st.dataframe(q_rows, width="stretch", hide_index=True)

        blocked = [q for q in queue if q.fit_status in ("blocked_by_group_window", "route_conflict", "no_better_slot")]
        if blocked:
            with st.expander("Why some recommended slots cannot fit directly", expanded=False):
                for b in blocked[:10]:
                    st.markdown(f"- **{b.order_id}** ({b.entrance_id}): {b.fit_reason}")

    st.divider()
    col_conf, col_snap = st.columns([1.3, 1.0])

    with col_conf:
        st.markdown("#### Simulated Customer Confirmation")
        st.caption(
            "Simulates contacting one customer (charged once at "
            f"{format_inr(settings.contact_cost_rs)} across the scenario) to narrow their slot inside the promised window, "
            "preserving the original promise for audit."
        )
        order_options = [q.order_id for q in queue] + [
            o.order_id for o in orders if o.order_id not in {q.order_id for q in queue}
        ]
        order_map = {o.order_id: o for o in orders}
        sel_oid = st.selectbox("Select Order ID", options=order_options, key="confirm_order_select")
        sel_order = order_map[sel_oid]

        st.write(
            f"Promised window: **{seconds_to_ist(sel_order.window_start_s)}–{seconds_to_ist(sel_order.window_end_s)} IST** · "
            f"Preferred slot: **{sel_order.preferred_slot}** · "
            + (
                f"Currently confirmed: **{seconds_to_ist(sel_order.confirmed_start_s)}–{seconds_to_ist(sel_order.confirmed_end_s)} IST**"
                if sel_order.has_confirmation
                else "Not yet contacted"
            )
        )

        # Pre-fill default suggested window if available in queue
        q_match = next((q for q in queue if q.order_id == sel_oid and q.suggested_window_ist != "—"), None)
        if q_match and "–" in q_match.suggested_window_ist:
            def_start, def_end = q_match.suggested_window_ist.split("–", 1)
        else:
            def_start = seconds_to_ist(sel_order.window_start_s)
            def_end = seconds_to_ist(sel_order.window_end_s)

        t1, t2 = st.columns(2)
        with t1:
            conf_start_str = st.text_input("Confirmed start (HH:MM IST)", value=def_start, key=f"conf_s_{sel_oid}")
        with t2:
            conf_end_str = st.text_input("Confirmed end (HH:MM IST)", value=def_end, key=f"conf_e_{sel_oid}")

        if st.button("Confirm Slot & Replan All Affected Stops", type="primary", key="btn_confirm_replan"):
            try:
                cs = ist_to_seconds(conf_start_str)
                ce = ist_to_seconds(conf_end_str)
            except ValueError as exc:
                st.error(f"Invalid IST time format: {exc}")
            else:
                ok, msg = on_confirm_and_replan(sel_oid, cs, ce)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

    with col_snap:
        st.markdown("#### Versioned Plan Snapshots & Undo")
        st.caption("Every planning run and confirmation saves an immutable snapshot in SQLite.")
        if not snapshots:
            st.info("No snapshots recorded yet.")
        else:
            snap_options = [s["snapshot_id"] for s in snapshots]
            snap_labels = {
                s["snapshot_id"]: f"v{s['version_num']} · {s['trigger_reason']} (contacts: {s['contact_count']}) · {s['created_at_ist']}"
                for s in snapshots
            }
            chosen_snap = st.selectbox(
                "Saved snapshots (newest first)",
                options=snap_options,
                format_func=lambda sid: snap_labels[sid],
                key="snap_restore_select",
            )
            if st.button("Restore Selected Snapshot (Undo)", key="btn_restore_snap"):
                ok, msg = on_restore_snapshot(chosen_snap)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

