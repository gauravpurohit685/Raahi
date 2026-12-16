"""Savings comparison across Plans A-D, per-order cost ledger, CSV exports, and ML evaluation report."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from raahi.costs import (
    build_per_order_ledger,
    compare_plans_savings,
    compute_plan_cost,
    format_inr,
)
from raahi.inputs import dataframe_to_safe_csv_bytes
from raahi.models import (
    CostBreakdown,
    Order,
    PlanResult,
    ScenarioSettings,
    TravelMatrix,
    seconds_to_ist,
)
from raahi.risk import RiskModelBundle


def _build_cost_chart(breakdowns: dict[str, CostBreakdown]) -> go.Figure:
    plan_keys = ["A", "B", "C", "D"]
    labels = [f"Plan {k}" for k in plan_keys]

    fig = go.Figure()
    components = [
        ("Travel (₹)", [breakdowns[k].travel_rs for k in plan_keys], "#0F4C81"),
        ("Labour (₹)", [breakdowns[k].labour_rs for k in plan_keys], "#3B82F6"),
        ("Expected Retry (₹)", [breakdowns[k].retry_rs for k in plan_keys], "#D97706"),
        ("Contact (₹)", [breakdowns[k].contact_rs for k in plan_keys], "#64748B"),
    ]
    for name, vals, color in components:
        fig.add_trace(go.Bar(name=name, x=labels, y=vals, marker_color=color))

    fig.update_layout(
        barmode="stack",
        title="Cost Breakdown by Plan (₹)",
        yaxis_title="Rupees (₹)",
        template="plotly_white",
        height=380,
        margin=dict(l=40, r=20, t=45, b=30),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0),
    )
    return fig


def _manifest_export_bytes(plan: PlanResult, orders: list[Order]) -> bytes:
    order_map = {o.order_id: o for o in orders}
    rows = []
    for r in plan.routes:
        for s in r.stops:
            for oid in s.order_ids:
                o = order_map[oid]
                pr = plan.parcel_risks.get(oid)
                rows.append(
                    {
                        "plan": plan.plan_name,
                        "rider_id": r.rider_id,
                        "stop_sequence": s.sequence,
                        "visit_id": s.visit_id,
                        "entrance_id": s.entrance_id,
                        "order_id": oid,
                        "weight_g": o.weight_g,
                        "payment": o.payment,
                        "address_type": o.address_type,
                        "eta_ist": seconds_to_ist(s.service_start_s),
                        "service_end_ist": seconds_to_ist(s.service_end_s),
                        "promised_window_ist": f"{seconds_to_ist(o.window_start_s)}-{seconds_to_ist(o.window_end_s)}",
                        "rider_return_ist": seconds_to_ist(r.return_arrival_s),
                        "failure_prob": round(pr.failure_prob, 4) if pr else "",
                    }
                )
    return dataframe_to_safe_csv_bytes(pd.DataFrame(rows))


def _exceptions_export_bytes(plan: PlanResult) -> bytes:
    rows = [
        {
            "order_id": u.order_id,
            "entrance_id": u.entrance_id,
            "reason_code": u.reason_code,
            "detail": u.detail,
        }
        for u in plan.unassigned
    ]
    if not rows:
        rows = [{"order_id": "", "entrance_id": "", "reason_code": "none", "detail": "All orders assigned."}]
    return dataframe_to_safe_csv_bytes(pd.DataFrame(rows))


def render_savings_view(
    plans: dict[str, PlanResult],
    orders: list[Order],
    matrix: TravelMatrix,
    settings: ScenarioSettings,
    risk_bundle: RiskModelBundle | None,
    contact_count: int,
) -> None:
    """Render auditable A-D savings comparison, per-order ledger, exports, and ML evaluation."""
    st.subheader("Auditable Savings & Model Evaluation")
    risk_avail = bool(risk_bundle is not None and risk_bundle.available)

    breakdowns = {
        k: compute_plan_cost(plans[k], len(orders), contact_count, settings, risk_available=risk_avail)
        for k in ("A", "B", "C", "D")
    }
    comp = compare_plans_savings(breakdowns)

    if not risk_avail:
        st.warning(
            "ML risk model is unavailable: retry costs are disabled (₹0) across all plans and comparisons reflect routing + grouping only."
        )

    if comp.suppressed:
        st.warning(f"Headline savings suppressed: {comp.suppression_reason}")
    else:
        assert comp.estimated_saving_total_rs is not None
        assert comp.estimated_saving_per_order_rs is not None
        assert comp.saving_percent is not None
        k1, k2, k3, k4 = st.columns(4)
        k1.metric(
            "Estimated Saving / Original Order",
            format_inr(comp.estimated_saving_per_order_rs),
            delta=f"{comp.saving_percent:+.2f}% vs Plan A",
        )
        k2.metric(
            "Estimated Total Saving (A − D)",
            format_inr(comp.estimated_saving_total_rs),
            delta=f"{format_inr(breakdowns['D'].expected_total_rs)} vs {format_inr(breakdowns['A'].expected_total_rs)}",
        )
        k3.metric(
            "Expected Failures (A → D)",
            f"{breakdowns['D'].expected_failures:.2f}",
            delta=f"{breakdowns['D'].expected_failures - breakdowns['A'].expected_failures:+.2f} vs Plan A",
        )
        k4.metric(
            "Physical Stops (A → D)",
            f"{len(plans['D'].visits)}",
            delta=f"{len(plans['D'].visits) - len(plans['A'].visits)} visits vs Plan A",
        )
        if comp.estimated_saving_total_rs < 0:
            st.warning("Plan D is currently more expensive than Plan A (negative savings shown explicitly).")

    st.caption(
        f"**Scenario Assumptions:** Travel {format_inr(settings.travel_rate_per_km)}/km (excludes labour) · "
        f"Labour {format_inr(settings.labour_rate_per_min)}/min (driving + waiting + service + return) · "
        f"Assumed retry increment {format_inr(settings.retry_cost_rs)}/failed parcel (1-retry completion scenario; ignores potential shared retry stops) · "
        f"Contact {format_inr(settings.contact_cost_rs)}/contact · Matrix: {matrix.source}."
    )

    col_tbl, col_chart = st.columns([1.25, 1.0])
    with col_tbl:
        st.markdown("#### Plan A–D Cost Comparison")
        comp_rows = [
            {
                "Plan": plans[k].label,
                "Coverage": f"{breakdowns[k].assigned_order_count}/{breakdowns[k].original_order_count}",
                "On-Time": breakdowns[k].on_time_count,
                "Visits": len(plans[k].visits),
                "Dist (km)": round(breakdowns[k].total_km, 2),
                "Paid (min)": round(breakdowns[k].total_paid_minutes, 1),
                "Exp. Fail": round(breakdowns[k].expected_failures, 2) if risk_avail else "N/A",
                "Travel (₹)": format_inr(breakdowns[k].travel_rs),
                "Labour (₹)": format_inr(breakdowns[k].labour_rs),
                "Retry (₹)": format_inr(breakdowns[k].retry_rs) if risk_avail else "Disabled",
                "Contact (₹)": format_inr(breakdowns[k].contact_rs),
                "Total (₹)": format_inr(breakdowns[k].expected_total_rs),
                "Runtime (ms)": round(plans[k].runtime_ms, 1),
            }
            for k in ("A", "B", "C", "D")
        ]
        st.dataframe(comp_rows, width="stretch", hide_index=True)

        st.markdown("#### Step-by-Step Contribution (A → B → C → D)")
        delta_rows = [
            {
                "Step": d["step"],
                "Travel Saving": format_inr(float(d["travel_saving_rs"])),
                "Labour Saving": format_inr(float(d["labour_saving_rs"])),
                "Retry Saving": format_inr(float(d["retry_saving_rs"])) if risk_avail else "Disabled",
                "Total Saving": format_inr(float(d["total_saving_rs"])),
                "km Δ": f"{float(d['km_change']):+.2f}",
                "Paid min Δ": f"{float(d['minutes_change']):+.1f}",
            }
            for d in comp.step_deltas
        ]
        st.dataframe(delta_rows, width="stretch", hide_index=True)

    with col_chart:
        st.plotly_chart(_build_cost_chart(breakdowns), width="stretch")

    # Per-order ledger + CSV downloads
    st.divider()
    st.markdown("#### Per-Order Cost Ledger & Formula-Safe CSV Exports")
    ledger_plan_key = st.selectbox("Select plan for ledger & manifest export", options=["D", "C", "B", "A"], key="ledger_plan_sel")
    chosen_plan = plans[ledger_plan_key]
    confirmed_ids = {o.order_id for o in orders if o.has_confirmation}
    extra_contacts = max(0, contact_count - len(confirmed_ids))
    allocs, reconcile = build_per_order_ledger(
        chosen_plan,
        orders,
        settings,
        contact_order_ids=confirmed_ids,
        extra_contact_count=extra_contacts,
        risk_available=risk_avail,
    )

    ledger_df = pd.DataFrame(
        [
            {
                "Order ID": a.order_id,
                "Rider": a.rider_id,
                "Visit": a.visit_id,
                "ETA (IST)": a.eta_ist,
                "P(fail)": round(a.failure_prob, 4) if risk_avail else 0.0,
                "Alloc Travel (₹)": round(a.allocated_travel_rs, 2),
                "Alloc Labour (₹)": round(a.allocated_labour_rs, 2),
                "Exp Retry (₹)": round(a.expected_retry_rs, 2),
                "Contact (₹)": round(a.contact_rs, 2),
                "Order Total (₹)": round(a.allocated_total_rs, 2),
                "Allocation Rule": a.allocation_note,
            }
            for a in allocs
        ]
    )

    dl1, dl2, dl3 = st.columns(3)
    with dl1:
        st.download_button(
            f"Download Plan {ledger_plan_key} Manifest CSV",
            data=_manifest_export_bytes(chosen_plan, orders),
            file_name=f"raahi_manifest_plan_{ledger_plan_key}.csv",
            mime="text/csv",
        )
    with dl2:
        st.download_button(
            f"Download Plan {ledger_plan_key} Cost Ledger CSV",
            data=dataframe_to_safe_csv_bytes(ledger_df),
            file_name=f"raahi_cost_ledger_plan_{ledger_plan_key}.csv",
            mime="text/csv",
        )
    with dl3:
        st.download_button(
            f"Download Plan {ledger_plan_key} Exceptions CSV",
            data=_exceptions_export_bytes(chosen_plan),
            file_name=f"raahi_exceptions_plan_{ledger_plan_key}.csv",
            mime="text/csv",
        )

    st.caption(
        f"**Reconciliation (Plan {ledger_plan_key}):** Ledger sum = **{format_inr(reconcile['sum_total_rs'])}** "
        f"(Travel {format_inr(reconcile['sum_travel_rs'])} + Labour {format_inr(reconcile['sum_labour_rs'])} + "
        f"Retry {format_inr(reconcile['sum_retry_rs'])} + Contact {format_inr(reconcile['sum_contact_rs'])}) "
        f"vs Plan Total = **{format_inr(breakdowns[ledger_plan_key].expected_total_rs)}**."
    )
    st.dataframe(ledger_df, width="stretch", hide_index=True)

    # ML Evaluation Summary
    st.divider()
    st.markdown("#### First-Attempt Failure Model Evaluation (Chronological 60 / 15 / 15 Day Split)")
    if not risk_avail or risk_bundle is None:
        st.info(risk_bundle.error_message if risk_bundle else "Model unavailable.")
    else:
        eval_rows = []
        for k in ("train", "val", "test"):
            ev = risk_bundle.split_evaluations[k]
            eval_rows.append(
                {
                    "Split": ev.split_name,
                    "Dates": ev.date_range,
                    "Samples": ev.sample_size,
                    "Prevalence": f"{ev.failure_prevalence:.1%}",
                    "Precision": f"{ev.precision:.3f}" if ev.precision is not None else "Undefined",
                    "Recall": f"{ev.recall:.3f}" if ev.recall is not None else "Undefined",
                    "Avg Precision": f"{ev.average_precision:.3f}" if ev.average_precision is not None else "Undefined",
                    "Brier Score": f"{ev.brier_score:.4f}" if ev.brier_score is not None else "Undefined",
                    "Baseline Brier": f"{ev.baseline_brier_score:.4f}" if ev.baseline_brier_score is not None else "Undefined",
                    "Brier Improvement": f"{ev.brier_improvement_pct:+.1f}%" if ev.brier_improvement_pct is not None else "—",
                }
            )
        st.dataframe(eval_rows, width="stretch", hide_index=True)

        test_ev = risk_bundle.split_evaluations["test"]
        if test_ev.undefined_notes:
            for note in test_ev.undefined_notes:
                st.caption(f"Note: {note}")

        st.markdown("##### Untouched Test Set Calibration (Predicted vs Observed by Risk Band)")
        band_rows = [
            {
                "Risk Band": b["risk_band"],
                "Count": b["count"],
                "Mean Predicted P(fail)": f"{b['mean_predicted']:.1%}" if b["mean_predicted"] is not None else "—",
                "Observed Failure Rate": f"{b['observed_rate']:.1%}" if b["observed_rate"] is not None else "—",
                "Baseline (Train Prevalence)": f"{b['baseline_rate']:.1%}",
            }
            for b in test_ev.risk_band_table
        ]
        st.dataframe(band_rows, width="stretch", hide_index=True)

