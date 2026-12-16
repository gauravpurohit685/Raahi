"""Dispatch board controls, CSV upload/validation, fixture loader, and scenario settings."""

from __future__ import annotations

from dataclasses import replace
from typing import Callable

import streamlit as st

from raahi.fixtures import (
    generate_demo_orders,
    generate_stress_orders,
    three_parcel_fixture_orders,
)
from raahi.inputs import orders_to_csv_bytes, parse_orders_csv_text, template_csv_bytes
from raahi.models import (
    Order,
    PlanResult,
    ScenarioSettings,
    ValidationErrorItem,
    ist_to_seconds,
    seconds_to_ist,
)


def render_dispatch_header(
    batch_meta: dict,
    orders: list[Order],
    settings: ScenarioSettings,
    plans: dict[str, PlanResult],
    stale_settings: bool,
) -> None:
    """Render persistent synthetic-data badge, hub metadata, and status banner."""
    st.markdown(
        """
        <style>
        .raahi-banner {
            background: linear-gradient(90deg, #0F2942 0%, #163B5C 100%);
            color: #FFFFFF;
            padding: 14px 20px;
            border-radius: 10px;
            margin-bottom: 12px;
        }
        .raahi-badge {
            display: inline-block;
            background-color: #0D7A6F;
            color: #FFFFFF;
            font-size: 12px;
            font-weight: 600;
            padding: 3px 10px;
            border-radius: 999px;
            margin-right: 8px;
        }
        .raahi-warn-badge {
            display: inline-block;
            background-color: #D97706;
            color: #FFFFFF;
            font-size: 12px;
            font-weight: 600;
            padding: 3px 10px;
            border-radius: 999px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    confirmed_cnt = sum(1 for o in orders if o.has_confirmation)
    st.markdown(
        f"""
        <div class="raahi-banner">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
                <div>
                    <span style="font-size:22px; font-weight:700; letter-spacing:0.3px;">Raahi · Bengaluru Last-Mile Dispatch</span>
                    <div style="font-size:13px; color:#CBD5E1; margin-top:4px;">
                        Hub: <b>{settings.depot_name}</b> ({settings.depot_lat:.4f}, {settings.depot_lon:.4f}) ·
                        Date: <b>{batch_meta['planning_date']}</b> · Shift: <b>{seconds_to_ist(settings.shift_start_s)}–{seconds_to_ist(settings.shift_end_s)} IST</b> ·
                        Batch: <b>{batch_meta['batch_name']}</b> ({len(orders)} parcels, {confirmed_cnt} confirmed)
                    </div>
                </div>
                <div>
                    <span class="raahi-badge">SYNTHETIC PROTOTYPE DATA (SEED 42)</span>
                    <span class="raahi-warn-badge">Estimated distances · simulated travel times</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if stale_settings:
        st.warning(
            "Scenario settings were edited after the active plan snapshot. "
            "Click **Plan Routes (Run A–D)** to recompute routes and costs with your updated rates/fleet settings."
        )

    if not plans["D"].is_complete:
        st.warning(
            f"Active Plan D is a partial feasible plan ({len(plans['D'].unassigned)} unassigned parcel(s)). "
            "Check the **Exceptions** tab for exact reasons."
        )


def render_sidebar_controls(
    settings: ScenarioSettings,
    orders: list[Order],
    on_load_orders: Callable[[str, str, list[Order]], None],
    on_plan_routes: Callable[[ScenarioSettings], None],
    on_reset_demo: Callable[[], None],
    on_validation_error: Callable[[list[ValidationErrorItem]], None],
) -> ScenarioSettings:
    """Render sidebar dispatch controls, CSV import/export, and editable scenario assumptions."""
    st.sidebar.header("Dispatch Controls")

    c1, c2 = st.sidebar.columns(2)
    with c1:
        if st.button("Load Demo (60)", type="primary", width="stretch", key="btn_load_demo"):
            on_load_orders("Bengaluru 60-Parcel Demo", "demo_seed42", generate_demo_orders())
            st.rerun()
    with c2:
        if st.button("Plan Routes (A–D)", width="stretch", key="btn_plan_routes"):
            on_plan_routes(settings)
            st.rerun()

    fixture_choice = st.sidebar.selectbox(
        "Other test fixtures",
        options=["— Select fixture —", "3-Parcel E17 Regression", "Stress Test (85 orders + overweight)"],
        key="fixture_selector",
    )
    if fixture_choice == "3-Parcel E17 Regression":
        if st.sidebar.button("Load 3-Parcel E17 Fixture", width="stretch", key="btn_load_3p"):
            on_load_orders("3-Parcel E17 Regression", "fixture_3p", three_parcel_fixture_orders())
            st.rerun()
    elif fixture_choice == "Stress Test (85 orders + overweight)":
        if st.sidebar.button("Load Stress Fixture", width="stretch", key="btn_load_stress"):
            on_load_orders("Stress Test Batch", "fixture_stress", generate_stress_orders())
            st.rerun()

    st.sidebar.divider()
    st.sidebar.subheader("CSV Import & Templates")
    uploaded = st.sidebar.file_uploader(
        "Upload daily orders CSV",
        type=["csv"],
        key="csv_uploader",
        help="Rejects malformed rows with row numbers & remedies while preserving the last valid batch.",
    )
    if uploaded is not None:
        if st.sidebar.button("Import Uploaded CSV", width="stretch", key="btn_import_csv"):
            text = uploaded.getvalue().decode("utf-8", errors="replace")
            parsed, errs = parse_orders_csv_text(text)
            if errs:
                on_validation_error(errs)
                st.sidebar.error(f"Import rejected ({len(errs)} error(s)). Previous valid batch preserved. See Exceptions tab.")
            else:
                on_validation_error([])
                on_load_orders(uploaded.name, "csv_upload", parsed)
                st.sidebar.success(f"Imported {len(parsed)} valid orders from {uploaded.name}.")
                st.rerun()

    dl_t, dl_c = st.sidebar.columns(2)
    with dl_t:
        st.download_button(
            "Template CSV",
            data=template_csv_bytes(),
            file_name="raahi_orders_template.csv",
            mime="text/csv",
            width="stretch",
        )
    with dl_c:
        st.download_button(
            "Current CSV",
            data=orders_to_csv_bytes(orders),
            file_name="raahi_active_orders.csv",
            mime="text/csv",
            width="stretch",
        )

    st.sidebar.divider()
    with st.sidebar.expander("Scenario Settings (Prototype Assumptions)", expanded=False):
        num_riders = int(st.number_input("Riders", min_value=1, max_value=12, value=settings.num_riders, step=1))
        cap_kg = float(
            st.number_input("Rider capacity (kg)", min_value=1.0, max_value=50.0, value=settings.rider_capacity_g / 1000.0, step=0.5)
        )
        shift_s_str = st.text_input("Shift start (IST)", value=seconds_to_ist(settings.shift_start_s))
        shift_e_str = st.text_input("Shift end (IST)", value=seconds_to_ist(settings.shift_end_s))
        detour = float(st.number_input("Detour factor", min_value=1.0, max_value=3.0, value=float(settings.detour_factor), step=0.05))
        speed = float(st.number_input("Average speed (km/h)", min_value=5.0, max_value=60.0, value=float(settings.speed_kmh), step=1.0))
        travel_rate = float(st.number_input("Travel rate (₹/km)", min_value=0.0, max_value=50.0, value=float(settings.travel_rate_per_km), step=0.5))
        labour_rate = float(st.number_input("Labour rate (₹/min)", min_value=0.0, max_value=20.0, value=float(settings.labour_rate_per_min), step=0.5))
        retry_cost = float(st.number_input("Assumed retry cost (₹)", min_value=0.0, max_value=500.0, value=float(settings.retry_cost_rs), step=5.0))
        contact_cost = float(st.number_input("Simulated contact cost (₹)", min_value=0.0, max_value=50.0, value=float(settings.contact_cost_rs), step=0.5))
        rev_thresh = float(st.slider("Review risk threshold", min_value=0.10, max_value=0.80, value=float(settings.review_threshold), step=0.05))

        try:
            s_start_s = ist_to_seconds(shift_s_str)
            s_end_s = ist_to_seconds(shift_e_str)
            if s_end_s <= s_start_s:
                st.error("Shift end must be after shift start.")
                s_start_s, s_end_s = settings.shift_start_s, settings.shift_end_s
        except ValueError:
            st.error("Invalid IST shift time; keeping previous values.")
            s_start_s, s_end_s = settings.shift_start_s, settings.shift_end_s

        edited = replace(
            settings,
            num_riders=num_riders,
            rider_capacity_g=int(round(cap_kg * 1000)),
            shift_start_s=s_start_s,
            shift_end_s=s_end_s,
            detour_factor=detour,
            speed_kmh=speed,
            travel_rate_per_km=travel_rate,
            labour_rate_per_min=labour_rate,
            retry_cost_rs=retry_cost,
            contact_cost_rs=contact_cost,
            review_threshold=rev_thresh,
        )
    # Apply button inside sidebar for quick settings recompute
    if edited != settings:
        if st.sidebar.button("Apply Settings & Replan A–D", type="primary", width="stretch", key="btn_apply_replan"):
            on_plan_routes(edited)
            st.rerun()

    st.sidebar.divider()
    with st.sidebar.expander("Reset Demo State", expanded=False):
        st.caption("Clears persisted SQLite batches, snapshots, and rider outcomes, then reloads seed-42 demo.")
        confirm_reset = st.checkbox("Confirm full reset of SQLite state", value=False, key="chk_confirm_reset")
        if st.button("Reset Demo State", disabled=not confirm_reset, width="stretch", key="btn_reset_demo"):
            on_reset_demo()
            st.rerun()

    return edited

