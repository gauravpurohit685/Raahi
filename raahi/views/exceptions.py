"""Exceptions view: unassigned orders, rejected entrance merges, and CSV validation errors."""

from __future__ import annotations

import streamlit as st

from raahi.models import PlanResult, ValidationErrorItem


def render_exceptions_view(
    plans: dict[str, PlanResult],
    last_validation_errors: list[ValidationErrorItem],
) -> None:
    """Render operational exceptions, grouping rejections, and last upload validation errors."""
    st.subheader("Exceptions & Diagnostics")

    if last_validation_errors:
        st.error("Last CSV import failed validation. The previous valid batch was preserved.")
        err_rows = [
            {
                "Row": e.row_number if e.row_number is not None else "File",
                "Column": e.column,
                "Cause": e.cause,
                "Remedy": e.remedy,
            }
            for e in last_validation_errors
        ]
        st.dataframe(err_rows, width="stretch", hide_index=True)
    else:
        st.success("Active batch passed all CSV schema and integrity checks.")

    st.markdown("#### Unassigned / Operationally Infeasible Orders")
    any_unassigned = False
    for k in ("D", "C", "B", "A"):
        plan = plans[k]
        if plan.unassigned:
            any_unassigned = True
            st.warning(f"**{plan.label}** has **{len(plan.unassigned)}** unassigned order(s):")
            st.dataframe(
                [
                    {
                        "Order ID": u.order_id,
                        "Entrance": u.entrance_id,
                        "Reason Code": u.reason_code,
                        "Detail": u.detail,
                    }
                    for u in plan.unassigned
                ],
                width="stretch",
                hide_index=True,
            )
    if not any_unassigned:
        st.info("All orders in the active batch are assigned across Plans A–D with full coverage.")

    st.markdown("#### Rejected Shared-Entrance Merges (Plan C Grouping)")
    rej = plans["C"].rejected_merges
    if not rej:
        st.info("No candidate same-entrance merges were rejected in Plan C.")
    else:
        st.caption(
            "Parcels sharing an entrance_id are split into separate visits whenever capacity, "
            "window intersection, or confirmed slots prevent sharing one handover stop."
        )
        st.dataframe(
            [
                {
                    "Order ID": r.order_id,
                    "Entrance": r.entrance_id,
                    "Candidate Group": r.candidate_visit_id,
                    "Reason": r.reason_code,
                    "Detail": r.detail,
                }
                for r in rej
            ],
            width="stretch",
            hide_index=True,
        )

