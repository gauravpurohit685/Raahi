"""Routes map (offline Plotly schematic) and stop-by-stop manifest table view."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from raahi.models import Order, PlanResult, ScenarioSettings, TravelMatrix, seconds_to_ist

RIDER_COLORS = ["#0F4C81", "#0D7A6F", "#D97706", "#7C3AED", "#DC2626", "#059669"]


def _build_schematic_figure(
    plan: PlanResult,
    matrix: TravelMatrix,
    settings: ScenarioSettings,
    selected_rider: str,
    highlight_order_id: str,
) -> go.Figure:
    fig = go.Figure()
    depot_lat, depot_lon = matrix.coords.get(
        settings.depot_id, (settings.depot_lat, settings.depot_lon)
    )

    for idx, route in enumerate(plan.routes):
        if selected_rider != "All" and route.rider_id != selected_rider:
            continue
        color = RIDER_COLORS[idx % len(RIDER_COLORS)]
        if not route.stops:
            continue

        lats = [depot_lat] + [s.lat for s in route.stops] + [depot_lat]
        lons = [depot_lon] + [s.lon for s in route.stops] + [depot_lon]

        fig.add_trace(
            go.Scatter(
                x=lons,
                y=lats,
                mode="lines",
                line=dict(color=color, width=2.5, dash="solid"),
                name=f"{route.rider_id} schematic line (not turn-by-turn)",
                hoverinfo="skip",
            )
        )

        # Add sequence arrows at leg midpoints
        for leg_i in range(len(lats) - 1):
            x0, y0 = lons[leg_i], lats[leg_i]
            x1, y1 = lons[leg_i + 1], lats[leg_i + 1]
            if abs(x1 - x0) + abs(y1 - y0) > 1e-6:
                fig.add_annotation(
                    x=x0 + 0.62 * (x1 - x0),
                    y=y0 + 0.62 * (y1 - y0),
                    ax=x0 + 0.42 * (x1 - x0),
                    ay=y0 + 0.42 * (y1 - y0),
                    xref="x",
                    yref="y",
                    axref="x",
                    ayref="y",
                    showarrow=True,
                    arrowhead=3,
                    arrowsize=1.1,
                    arrowwidth=1.8,
                    arrowcolor=color,
                )

        stop_texts = []
        hover_texts = []
        marker_sizes = []
        for s in route.stops:
            is_match = bool(highlight_order_id and highlight_order_id in s.order_ids)
            stop_texts.append(str(s.sequence))
            marker_sizes.append(22 if is_match else 16)
            risks = [
                f"{oid}: {plan.parcel_risks[oid].failure_prob:.0%}"
                if oid in plan.parcel_risks
                else oid
                for oid in s.order_ids
            ]
            hover_texts.append(
                f"<b>{route.rider_id} · Stop {s.sequence} ({s.entrance_id})</b><br>"
                f"ETA: {seconds_to_ist(s.service_start_s)}–{seconds_to_ist(s.service_end_s)} IST<br>"
                f"Orders ({len(s.order_ids)}): {', '.join(s.order_ids)}<br>"
                f"Weight: {s.visit_weight_g:,} g · Entry saved: {s.entry_time_saved_s // 60} min<br>"
                f"Risk: {', '.join(risks)}"
            )

        fig.add_trace(
            go.Scatter(
                x=[s.lon for s in route.stops],
                y=[s.lat for s in route.stops],
                mode="markers+text",
                marker=dict(size=marker_sizes, color=color, line=dict(color="#FFFFFF", width=1.5)),
                text=stop_texts,
                textposition="middle center",
                textfont=dict(color="#FFFFFF", size=10, family="sans-serif"),
                hovertext=hover_texts,
                hoverinfo="text",
                name=f"{route.rider_id} stops ({len(route.stops)} visits, {sum(len(s.order_ids) for s in route.stops)} parcels)",
            )
        )

    fig.add_trace(
        go.Scatter(
            x=[depot_lon],
            y=[depot_lat],
            mode="markers+text",
            marker=dict(size=18, color="#0F2942", symbol="diamond", line=dict(color="#FFFFFF", width=2)),
            text=["DEPOT"],
            textposition="top center",
            textfont=dict(color="#0F2942", size=11),
            hovertext=f"<b>{settings.depot_name}</b><br>Lat {depot_lat:.4f}, Lon {depot_lon:.4f}",
            hoverinfo="text",
            name=f"Depot ({settings.depot_id})",
        )
    )

    fig.update_layout(
        title="Bengaluru Hub Schematic Route Plot (Estimated distances · simulated travel times)",
        xaxis_title="Longitude (WGS84)",
        yaxis_title="Latitude (WGS84)",
        template="plotly_white",
        height=470,
        margin=dict(l=40, r=20, t=50, b=40),
        legend=dict(orientation="v", yanchor="top", y=1.0, xanchor="left", x=1.02, font=dict(size=11)),
        hovermode="closest",
    )
    fig.update_yaxes(scaleanchor="x", scaleratio=1)
    return fig


def render_routes_view(
    plans: dict[str, PlanResult],
    orders: list[Order],
    matrix: TravelMatrix,
    settings: ScenarioSettings,
) -> None:
    """Render route selector, offline schematic coordinate plot, stop table, and shared-entrance spotlight."""
    st.subheader("Routes & Shared Entrances")
    st.caption(
        "Estimated distances · simulated travel times · Schematic straight-line connections with sequence arrows "
        "(no external map tiles or turn-by-turn navigation)."
    )

    c1, c2, c3 = st.columns([1.2, 1.0, 1.3])
    with c1:
        plan_choice = st.selectbox(
            "Inspect plan",
            options=["D", "C", "B", "A"],
            format_func=lambda k: plans[k].label if k in plans else k,
            key="routes_plan_choice",
        )
    plan = plans[plan_choice]

    with c2:
        rider_opts = ["All"] + [r.rider_id for r in plan.routes]
        selected_rider = st.selectbox("Filter by rider", options=rider_opts, key="routes_rider_filter")

    with c3:
        order_search = st.text_input(
            "Search Order ID or Entrance ID",
            placeholder="e.g. A101 or E17",
            key="routes_order_search",
        ).strip()

    highlight_oid = ""
    if order_search:
        for r in plan.routes:
            for s in r.stops:
                if order_search.upper() in [o.upper() for o in s.order_ids] or order_search.upper() == s.entrance_id.upper():
                    highlight_oid = s.order_ids[0]
                    break

    # Rider summary metrics strip
    r_cols = st.columns(len(plan.routes))
    for i, r in enumerate(plan.routes):
        n_parcels = sum(len(s.order_ids) for s in r.stops)
        ret_str = seconds_to_ist(r.return_arrival_s) if r.stops else "Idle"
        with r_cols[i]:
            st.metric(
                label=f"{r.rider_id} ({len(r.stops)} stops · {n_parcels} parcels)",
                value=f"{r.peak_load_g / 1000:.2f} / {settings.rider_capacity_g / 1000:.1f} kg",
                delta=f"{r.total_distance_m / 1000:.1f} km · Ret {ret_str} IST",
            )

    fig = _build_schematic_figure(plan, matrix, settings, selected_rider, highlight_oid)
    st.plotly_chart(fig, width="stretch")

    # Shared-entrance consolidation summary
    grouped_visits = [v for v in plan.visits if len(v.order_ids) > 1]
    total_saved_min = plan.total_entry_saved_s // 60
    st.info(
        f"**Visit Consolidation ({plan.plan_name})**: {len(plan.assigned_order_ids)} assigned parcels "
        f"served in **{len(plan.visits)}** physical visits ({len(grouped_visits)} shared-entrance visits), "
        f"saving **{total_saved_min} minutes** of gate entry time."
    )

    # Linked stop table
    stop_rows = []
    for r in plan.routes:
        if selected_rider != "All" and r.rider_id != selected_rider:
            continue
        for s in r.stops:
            if order_search:
                q = order_search.upper()
                if q not in s.entrance_id.upper() and not any(q in oid.upper() for oid in s.order_ids):
                    continue
            probs = [
                f"{plan.parcel_risks[oid].failure_prob:.0%}" if oid in plan.parcel_risks else "N/A"
                for oid in s.order_ids
            ]
            stop_rows.append(
                {
                    "Rider": r.rider_id,
                    "Seq": s.sequence,
                    "Visit": s.visit_id,
                    "Entrance": s.entrance_id,
                    "Parcels": ", ".join(s.order_ids),
                    "Count": len(s.order_ids),
                    "Arrival (IST)": seconds_to_ist(s.arrival_s),
                    "Wait (min)": round(s.wait_s / 60.0, 1),
                    "Service (IST)": f"{seconds_to_ist(s.service_start_s)}–{seconds_to_ist(s.service_end_s)}",
                    "Window (IST)": f"{seconds_to_ist(s.earliest_start_s)}–{seconds_to_ist(s.effective_window_end_s)}",
                    "Stop Wt (g)": s.visit_weight_g,
                    "Rider Load (g)": f"{r.peak_load_g:,} / {settings.rider_capacity_g:,}",
                    "Return (IST)": seconds_to_ist(r.return_arrival_s),
                    "Entry Saved (min)": s.entry_time_saved_s // 60,
                    "Failure Risk": ", ".join(probs),
                }
            )

    st.markdown("#### Linked Stop Manifest")
    if stop_rows:
        st.dataframe(stop_rows, width="stretch", hide_index=True)
    else:
        st.warning("No stops match the current rider/order filter.")

    # Shared-entrance spotlight (E17 or any grouped entrance)
    if grouped_visits:
        with st.expander("Inspect Shared-Entrance Grouping Details (e.g., E17)", expanded=True):
            visit_ids = [v.visit_id for v in grouped_visits]
            default_idx = next((i for i, vid in enumerate(visit_ids) if "E17" in vid), 0)
            chosen_vid = st.selectbox("Select grouped visit", options=visit_ids, index=default_idx, key="spotlight_vid")
            vg = next(v for v in grouped_visits if v.visit_id == chosen_vid)
            order_map = {o.order_id: o for o in orders}
            separate_min = len(vg.order_ids) * (settings.entry_service_min + settings.per_parcel_service_min)
            combined_min = vg.service_duration_s // 60
            saved_min = vg.entry_time_saved_s // 60

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Parcels at Gate", f"{len(vg.order_ids)} -> 1 visit")
            m2.metric("Combined Weight", f"{vg.total_weight_g:,} g")
            m3.metric("Service Duration", f"{combined_min} min (vs {separate_min} min)")
            m4.metric("Gate Entry Saved", f"{saved_min} min")

            st.caption(
                f"Common start window: **{seconds_to_ist(vg.earliest_start_s)}–{seconds_to_ist(vg.latest_start_s)} IST** "
                f"(service completes by {seconds_to_ist(vg.effective_window_end_s)} IST). Separate recipient records are preserved:"
            )
            sub_rows = [
                {
                    "Order ID": oid,
                    "Entrance": order_map[oid].entrance_id,
                    "Weight (g)": order_map[oid].weight_g,
                    "Promise (IST)": f"{seconds_to_ist(order_map[oid].window_start_s)}–{seconds_to_ist(order_map[oid].window_end_s)}",
                    "Confirmed (IST)": (
                        f"{seconds_to_ist(order_map[oid].confirmed_start_s)}–{seconds_to_ist(order_map[oid].confirmed_end_s)}"
                        if order_map[oid].has_confirmation
                        else "—"
                    ),
                    "Payment": order_map[oid].payment,
                    "Address": order_map[oid].address_type,
                    "Prior (F/A)": f"{order_map[oid].prior_failures}/{order_map[oid].prior_attempts}",
                }
                for oid in vg.order_ids
                if oid in order_map
            ]
            st.dataframe(sub_rows, width="stretch", hide_index=True)

