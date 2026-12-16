"""Raahi · Last-Mile Delivery Optimisation Prototype (Streamlit Entry Point)."""

from __future__ import annotations

import uuid
from dataclasses import asdict, replace
from pathlib import Path

import pandas as pd
import streamlit as st

from raahi.fixtures import (
    generate_demo_orders,
    generate_historical_attempts,
    write_demo_data_files,
)
from raahi.models import Order, PlanResult, ScenarioSettings, ValidationErrorItem, seconds_to_ist
from raahi.planning import run_all_plans
from raahi.risk import RiskModelBundle, train_risk_model
from raahi.storage import RaahiStorage, deserialize_plan
from raahi.travel import build_travel_matrix
from raahi.views.dispatch import render_dispatch_header, render_sidebar_controls
from raahi.views.exceptions import render_exceptions_view
from raahi.views.review import render_review_view
from raahi.views.rider import render_rider_view
from raahi.views.routes import render_routes_view
from raahi.views.savings import render_savings_view

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "raahi.sqlite3"
HISTORY_CSV = DATA_DIR / "demo" / "historical_attempts.csv"


@st.cache_resource(show_spinner=False)
def get_risk_model(review_threshold: float = 0.40) -> RiskModelBundle:
    """Train and cache the chronological 60/15/15 logistic risk model once per session."""
    if HISTORY_CSV.exists():
        hist_df = pd.read_csv(HISTORY_CSV)
    else:
        hist_df = generate_historical_attempts()
    return train_risk_model(hist_df, review_threshold=review_threshold)


def _get_storage() -> RaahiStorage:
    return RaahiStorage(DB_PATH)


def _bootstrap_initial_demo(storage: RaahiStorage) -> str:
    """Populate SQLite on first run with the seeded 60-parcel Bengaluru demo and v1 snapshot."""
    if not HISTORY_CSV.exists():
        write_demo_data_files(BASE_DIR)

    batch_id = "DEMO_SEED42"
    orders = generate_demo_orders()
    settings = ScenarioSettings()
    storage.save_batch(
        batch_id=batch_id,
        batch_name="Bengaluru 60-Parcel Demo",
        orders=orders,
        settings=settings,
        source_label="demo_seed42",
        set_active=True,
    )
    risk_bundle = get_risk_model(settings.review_threshold)
    matrix = build_travel_matrix(orders, settings, generated_date=orders[0].date)
    plans = run_all_plans(orders, matrix, settings, risk_bundle, contact_count=0)
    storage.save_plan_snapshot(
        batch_id=batch_id,
        trigger_reason="Initial seeded demo (seed=42)",
        settings=settings,
        orders=orders,
        plans=plans,
        contact_count=0,
    )
    return batch_id


def main() -> None:
    st.set_page_config(
        page_title="Raahi · Bengaluru Last-Mile Optimisation",
        page_icon="🛵",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # Light high-contrast navy/teal/amber theme polish
    st.markdown(
        """
        <style>
        html, body, [class*="css"] {
            color: #0F2942;
        }
        [data-testid="stMetricValue"] {
            color: #0F2942;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    storage = _get_storage()
    active_batch_id = storage.get_active_batch_id()
    if not active_batch_id or storage.load_batch(active_batch_id) is None:
        active_batch_id = _bootstrap_initial_demo(storage)

    loaded = storage.load_batch(active_batch_id)
    assert loaded is not None
    batch_meta, orders, saved_settings = loaded

    latest_snap = storage.load_latest_snapshot(active_batch_id)
    if latest_snap is None:
        risk_bundle = get_risk_model(saved_settings.review_threshold)
        matrix = build_travel_matrix(orders, saved_settings, generated_date=orders[0].date)
        contact_count = sum(1 for o in orders if o.has_confirmation)
        plans = run_all_plans(orders, matrix, saved_settings, risk_bundle, contact_count=contact_count)
        storage.save_plan_snapshot(
            batch_id=active_batch_id,
            trigger_reason="Initial plan run",
            settings=saved_settings,
            orders=orders,
            plans=plans,
            contact_count=contact_count,
        )
        latest_snap = storage.load_latest_snapshot(active_batch_id)
        assert latest_snap is not None

    plans: dict[str, PlanResult] = {
        k: deserialize_plan(v) for k, v in latest_snap["plans_raw"].items()
    }
    snap_settings: ScenarioSettings = latest_snap["settings"]
    contact_count: int = latest_snap["contact_count"]

    if "last_validation_errors" not in st.session_state:
        st.session_state["last_validation_errors"] = []

    def handle_load_orders(name: str, source_label: str, new_orders: list[Order]) -> None:
        new_bid = f"BATCH_{uuid.uuid4().hex[:8].upper()}"
        new_settings = saved_settings
        storage.save_batch(
            batch_id=new_bid,
            batch_name=name,
            orders=new_orders,
            settings=new_settings,
            source_label=source_label,
            set_active=True,
        )
        rb = get_risk_model(new_settings.review_threshold)
        mat = build_travel_matrix(new_orders, new_settings, generated_date=new_orders[0].date)
        new_plans = run_all_plans(new_orders, mat, new_settings, rb, contact_count=0)
        storage.save_plan_snapshot(
            batch_id=new_bid,
            trigger_reason=f"Loaded {name}",
            settings=new_settings,
            orders=new_orders,
            plans=new_plans,
            contact_count=0,
        )

    def handle_plan_routes(updated_settings: ScenarioSettings) -> None:
        storage.update_settings(active_batch_id, updated_settings)
        rb = get_risk_model(updated_settings.review_threshold)
        mat = build_travel_matrix(orders, updated_settings, generated_date=orders[0].date)
        c_cnt = sum(1 for o in orders if o.has_confirmation)
        new_plans = run_all_plans(orders, mat, updated_settings, rb, contact_count=c_cnt)
        storage.save_plan_snapshot(
            batch_id=active_batch_id,
            trigger_reason="Manual replan (A–D)",
            settings=updated_settings,
            orders=orders,
            plans=new_plans,
            contact_count=c_cnt,
        )

    def handle_reset_demo() -> None:
        storage.reset_demo_state()
        st.session_state["last_validation_errors"] = []
        _bootstrap_initial_demo(storage)

    def handle_validation_error(errs: list[ValidationErrorItem]) -> None:
        st.session_state["last_validation_errors"] = errs

    def handle_confirm_and_replan(order_id: str, conf_start_s: int, conf_end_s: int) -> tuple[bool, str]:
        if conf_end_s <= conf_start_s:
            return False, "Confirmed end time must be after confirmed start time."

        order_map = {o.order_id: o for o in orders}
        target = order_map.get(order_id)
        if target is None:
            return False, f"Order '{order_id}' not found in active batch."

        eff_start = max(target.window_start_s, conf_start_s)
        eff_end = min(target.window_end_s, conf_end_s)
        min_svc_s = (saved_settings.entry_service_min + saved_settings.per_parcel_service_min) * 60

        if eff_start > eff_end - min_svc_s:
            return (
                False,
                f"Confirmed window {seconds_to_ist(conf_start_s)}–{seconds_to_ist(conf_end_s)} has an empty or "
                f"insufficient intersection (< {min_svc_s // 60} min) with promised window "
                f"{seconds_to_ist(target.window_start_s)}–{seconds_to_ist(target.window_end_s)} IST.",
            )

        storage.apply_confirmation(active_batch_id, order_id, eff_start, eff_end)
        updated_orders = [
            replace(o, confirmed_start_s=eff_start, confirmed_end_s=eff_end) if o.order_id == order_id else o
            for o in orders
        ]
        # Charge each simulated contact once per confirmed order
        new_contact_count = sum(1 for o in updated_orders if o.has_confirmation)

        rb = get_risk_model(saved_settings.review_threshold)
        mat = build_travel_matrix(updated_orders, saved_settings, generated_date=updated_orders[0].date)
        new_plans = run_all_plans(updated_orders, mat, saved_settings, rb, contact_count=new_contact_count)
        _, ver = storage.save_plan_snapshot(
            batch_id=active_batch_id,
            trigger_reason=f"Confirmed {order_id} ({seconds_to_ist(eff_start)}–{seconds_to_ist(eff_end)})",
            settings=saved_settings,
            orders=updated_orders,
            plans=new_plans,
            contact_count=new_contact_count,
        )
        return (
            True,
            f"Confirmed {order_id} for {seconds_to_ist(eff_start)}–{seconds_to_ist(eff_end)} IST and saved snapshot v{ver}.",
        )

    def handle_restore_snapshot(snapshot_id: str) -> tuple[bool, str]:
        snap = storage.load_snapshot(snapshot_id)
        if snap is None:
            return False, "Snapshot not found."
        restored_settings: ScenarioSettings = snap["settings"]
        storage.update_settings(active_batch_id, restored_settings)
        storage.restore_confirmations(active_batch_id, snap["confirmations"])

        # Re-save restored state as the latest snapshot version so history remains append-only & auditable
        restored_orders = storage.load_batch(active_batch_id)[1]  # type: ignore[index]
        restored_plans = {k: deserialize_plan(v) for k, v in snap["plans_raw"].items()}
        _, new_ver = storage.save_plan_snapshot(
            batch_id=active_batch_id,
            trigger_reason=f"Restored v{snap['version_num']} ({snap['trigger_reason']})",
            settings=restored_settings,
            orders=restored_orders,
            plans=restored_plans,
            contact_count=snap["contact_count"],
        )
        return True, f"Restored snapshot v{snap['version_num']} as active state (saved as v{new_ver})."

    def handle_record_attempt(order_id: str, rider_id: str, status: str, reason: str) -> tuple[bool, str]:
        return storage.record_delivery_attempt(active_batch_id, order_id, rider_id, status, reason)

    edited_settings = render_sidebar_controls(
        settings=saved_settings,
        orders=orders,
        on_load_orders=handle_load_orders,
        on_plan_routes=handle_plan_routes,
        on_reset_demo=handle_reset_demo,
        on_validation_error=handle_validation_error,
    )
    stale_settings = asdict(edited_settings) != asdict(snap_settings)

    render_dispatch_header(batch_meta, orders, snap_settings, plans, stale_settings)

    risk_bundle = get_risk_model(snap_settings.review_threshold)
    matrix = build_travel_matrix(orders, snap_settings, generated_date=orders[0].date)
    snapshots = storage.list_snapshots(active_batch_id)
    attempts = storage.list_delivery_attempts(active_batch_id)

    tab_routes, tab_review, tab_savings, tab_rider, tab_exc = st.tabs(
        ["🗺️ Routes & Stops", "⚠️ Risk Review", "💰 Savings & Model", "🛵 Rider Manifest", "🚨 Exceptions"]
    )

    with tab_routes:
        render_routes_view(plans, orders, matrix, snap_settings)
    with tab_review:
        render_review_view(
            plans=plans,
            orders=orders,
            matrix=matrix,
            settings=snap_settings,
            risk_bundle=risk_bundle,
            snapshots=snapshots,
            on_confirm_and_replan=handle_confirm_and_replan,
            on_restore_snapshot=handle_restore_snapshot,
        )
    with tab_savings:
        render_savings_view(
            plans=plans,
            orders=orders,
            matrix=matrix,
            settings=snap_settings,
            risk_bundle=risk_bundle,
            contact_count=contact_count,
        )
    with tab_rider:
        render_rider_view(
            plan=plans["D"],
            orders=orders,
            attempts=attempts,
            settings=snap_settings,
            contact_count=contact_count,
            on_record_attempt=handle_record_attempt,
        )
    with tab_exc:
        render_exceptions_view(plans, st.session_state.get("last_validation_errors", []))


if __name__ == "__main__":
    main()

