"""Phase 2A benchmarking harness: stronger baselines, multi-seed generator, and independent Monte Carlo outcome evaluation."""

from __future__ import annotations

import math
import time
from typing import Any

import numpy as np
import pyvrp
import pyvrp.stop

from raahi.fixtures import _ENTRANCES, DEMO_PLANNING_DATE
from raahi.grouping import make_singleton_visits
from raahi.models import (
    Order,
    PlanResult,
    RiderRoute,
    ScenarioSettings,
    SlotName,
    TravelMatrix,
    UnassignedRecord,
    VisitGroup,
    ist_to_seconds,
    slot_for_time,
)
from raahi.planning import COST_SCALE, UNPLANNED_PRIZE, _effective_labour_rate_per_min, _route_cost_rs, rescore_plan_risks
from raahi.replay import replay_route, verify_plan_coverage
from raahi.risk import RiskModelBundle


def _weighted_step_cost(
    dist_m: int,
    travel_s: int,
    wait_s: int,
    settings: ScenarioSettings,
) -> float:
    return (dist_m / 1000.0) * settings.travel_rate_per_km + (
        (travel_s + wait_s) / 60.0
    ) * _effective_labour_rate_per_min(settings)


def run_baseline_nearest_neighbour(
    orders: list[Order],
    matrix: TravelMatrix,
    settings: ScenarioSettings,
    risk_bundle: RiskModelBundle | None = None,
) -> PlanResult:
    """Stronger baseline: Sequential time-aware Nearest Neighbour (fills one rider at a time
    minimizing leg travel + wait cost, rather than distance-only round-robin)."""
    t0 = time.perf_counter()
    visits = make_singleton_visits(orders, settings)
    order_map = {o.order_id: o for o in orders}
    remaining: dict[str, VisitGroup] = {v.visit_id: v for v in visits}
    rider_seqs: list[list[VisitGroup]] = [[] for _ in range(settings.num_riders)]

    for r_idx in range(settings.num_riders):
        cur_loc = settings.depot_id
        cur_time = settings.shift_start_s
        while remaining:
            best: tuple[float, int, str, VisitGroup, RiderRoute] | None = None
            cur_load = sum(v.total_weight_g for v in rider_seqs[r_idx])
            for v in remaining.values():
                if cur_load + v.total_weight_g > settings.rider_capacity_g:
                    continue
                d_m = matrix.dist(cur_loc, v.entrance_id)
                t_s = matrix.dur(cur_loc, v.entrance_id)
                if d_m >= 10**9 or t_s >= 10**9:
                    continue
                cand_seq = rider_seqs[r_idx] + [v]
                rep = replay_route(f"R{r_idx + 1}", cand_seq, matrix, settings)
                if not rep.is_feasible:
                    continue
                last_stop = rep.stops[-1]
                step_cost = _weighted_step_cost(d_m, t_s, last_stop.wait_s, settings)
                key = (step_cost, v.effective_window_end_s, v.order_ids[0], v, rep)
                if best is None or key[:3] < best[:3]:
                    best = key
            if best is None:
                break
            _, _, _, chosen_v, chosen_rep = best
            rider_seqs[r_idx].append(chosen_v)
            cur_loc = chosen_v.entrance_id
            cur_time = chosen_rep.stops[-1].service_end_s
            del remaining[chosen_v.visit_id]

    # Insertion pass for any remaining orders
    if remaining:
        for v in sorted(remaining.values(), key=lambda x: (x.effective_window_end_s, x.order_ids[0])):
            best_ins: tuple[float, int, int] | None = None
            for r_idx in range(settings.num_riders):
                seq = rider_seqs[r_idx]
                if sum(x.total_weight_g for x in seq) + v.total_weight_g > settings.rider_capacity_g:
                    continue
                base_r = replay_route(f"R{r_idx + 1}", seq, matrix, settings)
                base_c = _route_cost_rs(base_r, settings)
                for pos in range(len(seq) + 1):
                    cand = replay_route(f"R{r_idx + 1}", seq[:pos] + [v] + seq[pos:], matrix, settings)
                    if cand.is_feasible:
                        dc = _route_cost_rs(cand, settings) - base_c
                        if best_ins is None or dc < best_ins[0]:
                            best_ins = (dc, r_idx, pos)
            if best_ins is not None:
                _, r_idx, pos = best_ins
                rider_seqs[r_idx].insert(pos, v)
                del remaining[v.visit_id]

    routes = [replay_route(f"R{i + 1}", seq, matrix, settings) for i, seq in enumerate(rider_seqs)]
    unassigned = [
        UnassignedRecord(
            order_id=v.order_ids[0],
            entrance_id=v.entrance_id,
            reason_code="no_feasible_slot",
            detail="Sequential NN + insertion found no feasible route slot.",
        )
        for v in sorted(remaining.values(), key=lambda x: x.order_ids[0])
    ]
    is_feas = all(r.is_feasible for r in routes)
    is_comp = len(unassigned) == 0 and is_feas
    plan = PlanResult(
        plan_name="A",  # Typed literal slot for baseline comparison
        label="Baseline S1 · Sequential Time-Aware NN",
        routes=routes,
        visits=visits,
        unassigned=unassigned,
        is_complete=is_comp,
        is_feasible=is_feas,
        status_note="All orders served." if is_comp else f"Partial: {len(unassigned)} unassigned.",
        runtime_ms=(time.perf_counter() - t0) * 1000.0,
    )
    plan.parcel_risks = rescore_plan_risks(plan, order_map, risk_bundle)
    return plan


def run_baseline_geo_clustering(
    orders: list[Order],
    matrix: TravelMatrix,
    settings: ScenarioSettings,
    risk_bundle: RiskModelBundle | None = None,
) -> PlanResult:
    """Stronger baseline: Geographical sweep clustering (polar angle from depot, balanced to
    rider capacity) + time-aware Nearest Neighbour within each cluster + cross-rider repair."""
    t0 = time.perf_counter()
    visits = make_singleton_visits(orders, settings)
    order_map = {o.order_id: o for o in orders}

    def angle(v: VisitGroup) -> tuple[float, float, str]:
        dy = v.lat - settings.depot_lat
        dx = v.lon - settings.depot_lon
        return (math.atan2(dy, dx), dy * dy + dx * dx, v.order_ids[0])

    sorted_geo = sorted(visits, key=angle)
    clusters: list[list[VisitGroup]] = [[] for _ in range(settings.num_riders)]
    cluster_loads = [0 for _ in range(settings.num_riders)]
    total_w = sum(v.total_weight_g for v in sorted_geo)
    target_w = max(1.0, total_w / max(1, settings.num_riders))

    r_ptr = 0
    for v in sorted_geo:
        while (
            r_ptr < settings.num_riders - 1
            and cluster_loads[r_ptr] > 0
            and (
                cluster_loads[r_ptr] + v.total_weight_g > settings.rider_capacity_g
                or cluster_loads[r_ptr] >= target_w
            )
        ):
            r_ptr += 1
        if cluster_loads[r_ptr] + v.total_weight_g <= settings.rider_capacity_g:
            clusters[r_ptr].append(v)
            cluster_loads[r_ptr] += v.total_weight_g
        else:
            # Put in least-loaded rider that fits, or overflow bucket
            fit = [i for i in range(settings.num_riders) if cluster_loads[i] + v.total_weight_g <= settings.rider_capacity_g]
            if fit:
                best_i = min(fit, key=lambda i: cluster_loads[i])
                clusters[best_i].append(v)
                cluster_loads[best_i] += v.total_weight_g
            else:
                clusters[0].append(v)

    rider_seqs: list[list[VisitGroup]] = [[] for _ in range(settings.num_riders)]
    spillover: list[VisitGroup] = []

    for r_idx in range(settings.num_riders):
        pool = {v.visit_id: v for v in clusters[r_idx]}
        cur_loc = settings.depot_id
        while pool:
            best: tuple[float, int, str, VisitGroup] | None = None
            cur_load = sum(x.total_weight_g for x in rider_seqs[r_idx])
            for v in pool.values():
                if cur_load + v.total_weight_g > settings.rider_capacity_g:
                    continue
                d_m = matrix.dist(cur_loc, v.entrance_id)
                t_s = matrix.dur(cur_loc, v.entrance_id)
                cand = replay_route(f"R{r_idx + 1}", rider_seqs[r_idx] + [v], matrix, settings)
                if not cand.is_feasible:
                    continue
                sc = _weighted_step_cost(d_m, t_s, cand.stops[-1].wait_s, settings)
                key = (sc, v.effective_window_end_s, v.order_ids[0], v)
                if best is None or key[:3] < best[:3]:
                    best = key
            if best is None:
                break
            chosen = best[3]
            rider_seqs[r_idx].append(chosen)
            cur_loc = chosen.entrance_id
            del pool[chosen.visit_id]
        spillover.extend(pool.values())

    still_unassigned: list[VisitGroup] = []
    for v in sorted(spillover, key=lambda x: (x.effective_window_end_s, x.order_ids[0])):
        best_ins: tuple[float, int, int] | None = None
        for r_idx in range(settings.num_riders):
            seq = rider_seqs[r_idx]
            if sum(x.total_weight_g for x in seq) + v.total_weight_g > settings.rider_capacity_g:
                continue
            base_r = replay_route(f"R{r_idx + 1}", seq, matrix, settings)
            base_c = (base_r.total_distance_m / 1000.0) * settings.travel_rate_per_km + (
                base_r.total_paid_s / 60.0
            ) * settings.labour_rate_per_min
            for pos in range(len(seq) + 1):
                cand = replay_route(f"R{r_idx + 1}", seq[:pos] + [v] + seq[pos:], matrix, settings)
                if cand.is_feasible:
                    dc = (cand.total_distance_m / 1000.0) * settings.travel_rate_per_km + (
                        cand.total_paid_s / 60.0
                    ) * settings.labour_rate_per_min - base_c
                    if best_ins is None or dc < best_ins[0]:
                        best_ins = (dc, r_idx, pos)
        if best_ins is not None:
            _, r_idx, pos = best_ins
            rider_seqs[r_idx].insert(pos, v)
        else:
            still_unassigned.append(v)

    routes = [replay_route(f"R{i + 1}", seq, matrix, settings) for i, seq in enumerate(rider_seqs)]
    unassigned = [
        UnassignedRecord(
            order_id=v.order_ids[0],
            entrance_id=v.entrance_id,
            reason_code="no_feasible_slot",
            detail="Geographical sweep + NN found no feasible slot.",
        )
        for v in still_unassigned
    ]
    is_feas = all(r.is_feasible for r in routes)
    is_comp = len(unassigned) == 0 and is_feas
    plan = PlanResult(
        plan_name="A",
        label="Baseline S2 · Geo Sweep Clustering + NN",
        routes=routes,
        visits=visits,
        unassigned=unassigned,
        is_complete=is_comp,
        is_feasible=is_feas,
        status_note="All orders served." if is_comp else f"Partial: {len(unassigned)} unassigned.",
        runtime_ms=(time.perf_counter() - t0) * 1000.0,
    )
    plan.parcel_risks = rescore_plan_risks(plan, order_map, risk_bundle)
    return plan


def run_baseline_clarke_wright_cvrp(
    orders: list[Order],
    matrix: TravelMatrix,
    settings: ScenarioSettings,
    risk_bundle: RiskModelBundle | None = None,
) -> PlanResult:
    """Stronger baseline: Standard capacity-constrained Clarke-Wright savings routing
    (merging routes by distance savings subject to capacity, shift, TW, and fleet size)."""
    t0 = time.perf_counter()
    visits = make_singleton_visits(orders, settings)
    order_map = {o.order_id: o for o in orders}

    feasible_visits: list[VisitGroup] = []
    unassigned: list[UnassignedRecord] = []
    for v in visits:
        r_single = replay_route("TEST", [v], matrix, settings)
        if r_single.is_feasible:
            feasible_visits.append(v)
        else:
            unassigned.append(
                UnassignedRecord(
                    order_id=v.order_ids[0],
                    entrance_id=v.entrance_id,
                    reason_code="infeasible_single",
                    detail="; ".join(r_single.violations),
                )
            )

    # Start with 1 route per visit
    routes_seq: dict[int, list[VisitGroup]] = {i: [v] for i, v in enumerate(feasible_visits)}
    visit_to_route: dict[int, int] = {i: i for i in range(len(feasible_visits))}

    # Compute pairwise savings s(i, j) = d(0, i) + d(j, 0) - d(i, j)
    savings: list[tuple[int, int, int]] = []
    n = len(feasible_visits)
    for i in range(n):
        ei = feasible_visits[i].entrance_id
        d_i0 = matrix.dist(ei, settings.depot_id)
        for j in range(n):
            if i == j:
                continue
            ej = feasible_visits[j].entrance_id
            s_val = d_i0 + matrix.dist(settings.depot_id, ej) - matrix.dist(ei, ej)
            savings.append((s_val, i, j))
    savings.sort(key=lambda x: x[0], reverse=True)

    for s_val, i, j in savings:
        if s_val <= 0 and len(routes_seq) <= settings.num_riders:
            break
        ri = visit_to_route[i]
        rj = visit_to_route[j]
        if ri == rj:
            continue
        seq_i = routes_seq[ri]
        seq_j = routes_seq[rj]
        # Merge only if i is tail of ri and j is head of rj
        if seq_i[-1].visit_id != feasible_visits[i].visit_id or seq_j[0].visit_id != feasible_visits[j].visit_id:
            continue
        merged = seq_i + seq_j
        if sum(x.total_weight_g for x in merged) > settings.rider_capacity_g:
            continue
        rep = replay_route("CW", merged, matrix, settings)
        if not rep.is_feasible:
            continue
        routes_seq[ri] = merged
        for v in seq_j:
            idx_v = feasible_visits.index(v)
            visit_to_route[idx_v] = ri
        del routes_seq[rj]

    # If more than num_riders routes remain, try merging remaining routes ignoring savings > 0, else keep top num_riders by parcel count + insertion repair
    remaining_seqs = sorted(routes_seq.values(), key=lambda s: len(s), reverse=True)
    kept_seqs = remaining_seqs[: settings.num_riders]
    extra_visits = [v for seq in remaining_seqs[settings.num_riders :] for v in seq]

    while len(kept_seqs) < settings.num_riders:
        kept_seqs.append([])

    for v in extra_visits:
        best_ins: tuple[float, int, int] | None = None
        for r_idx in range(settings.num_riders):
            seq = kept_seqs[r_idx]
            if sum(x.total_weight_g for x in seq) + v.total_weight_g > settings.rider_capacity_g:
                continue
            base_r = replay_route(f"R{r_idx + 1}", seq, matrix, settings)
            base_c = (base_r.total_distance_m / 1000.0) * settings.travel_rate_per_km + (
                base_r.total_paid_s / 60.0
            ) * settings.labour_rate_per_min
            for pos in range(len(seq) + 1):
                cand = replay_route(f"R{r_idx + 1}", seq[:pos] + [v] + seq[pos:], matrix, settings)
                if cand.is_feasible:
                    dc = (cand.total_distance_m / 1000.0) * settings.travel_rate_per_km + (
                        cand.total_paid_s / 60.0
                    ) * settings.labour_rate_per_min - base_c
                    if best_ins is None or dc < best_ins[0]:
                        best_ins = (dc, r_idx, pos)
        if best_ins is not None:
            _, r_idx, pos = best_ins
            kept_seqs[r_idx].insert(pos, v)
        else:
            unassigned.append(
                UnassignedRecord(
                    order_id=v.order_ids[0],
                    entrance_id=v.entrance_id,
                    reason_code="cw_fleet_overflow",
                    detail="Clarke-Wright could not consolidate within available rider count.",
                )
            )

    routes = [replay_route(f"R{i + 1}", seq, matrix, settings) for i, seq in enumerate(kept_seqs)]
    is_feas = all(r.is_feasible for r in routes)
    is_comp = len(unassigned) == 0 and is_feas
    plan = PlanResult(
        plan_name="A",
        label="Baseline S3 · Clarke-Wright Capacity+TW Savings",
        routes=routes,
        visits=visits,
        unassigned=unassigned,
        is_complete=is_comp,
        is_feasible=is_feas,
        status_note="All orders served." if is_comp else f"Partial: {len(unassigned)} unassigned.",
        runtime_ms=(time.perf_counter() - t0) * 1000.0,
    )
    plan.parcel_risks = rescore_plan_risks(plan, order_map, risk_bundle)
    return plan


def generate_orders_for_seed(
    seed: int,
    num_orders: int = 60,
) -> list[Order]:
    """Generate a synthetic Bengaluru order batch for any seed and order count N (e.g. 50..500)."""
    rng = np.random.default_rng(seed)

    # Expand synthetic entrance pool cleanly when num_orders > 60 so density per gate remains realistic
    entrances = list(_ENTRANCES)
    if num_orders > 60:
        needed_entrances = max(len(entrances), int(math.ceil(num_orders / 2.3)))
        idx_e = len(entrances) + 1
        while len(entrances) < needed_entrances:
            lat = float(rng.uniform(12.902, 12.944))
            lon = float(rng.uniform(77.604, 77.656))
            atype = "home" if rng.random() < 0.72 else "office"
            entrances.append((f"E{idx_e:03d}", round(lat, 5), round(lon, 5), atype))
            idx_e += 1

    home_windows = [
        ("09:00", "18:00"),
        ("09:00", "17:30"),
        ("10:00", "18:00"),
        ("09:00", "13:00"),
        ("10:00", "14:00"),
        ("12:00", "16:30"),
        ("13:00", "17:30"),
        ("14:00", "18:00"),
        ("15:00", "18:00"),
        ("16:00", "18:00"),
        ("11:00", "12:30"),
        ("16:15", "17:30"),
    ]
    office_windows = [
        ("09:30", "17:30"),
        ("09:30", "14:00"),
        ("10:00", "16:00"),
        ("10:00", "13:30"),
        ("11:00", "15:00"),
        ("12:00", "17:00"),
        ("09:30", "18:00"),
    ]

    # Sample ~40% shared entrances (2-3 parcels per gate) and ~60% spread across entrances
    entrance_band_cache: dict[str, int] = {}
    assigned_eids: list[tuple[str, float, float, str]] = []
    while len(assigned_eids) < num_orders:
        ent = entrances[int(rng.integers(0, len(entrances)))]
        rep = 3 if rng.random() < 0.25 else (2 if rng.random() < 0.40 else 1)
        for _ in range(rep):
            if len(assigned_eids) < num_orders:
                assigned_eids.append(ent)

    orders: list[Order] = []
    for idx, (eid, lat, lon, atype) in enumerate(assigned_eids, start=1):
        if eid not in entrance_band_cache:
            entrance_band_cache[eid] = int(rng.integers(0, 3))
        band = entrance_band_cache[eid]

        if atype == "home":
            if idx % 5 == 0:
                ws, we = "09:00", "18:00"
            elif band == 0:
                ws, we = home_windows[int(rng.choice([0, 3, 4, 10]))]
            elif band == 1:
                ws, we = home_windows[int(rng.choice([1, 5, 6, 7]))]
            else:
                ws, we = home_windows[int(rng.choice([2, 7, 8, 9, 11]))]
        else:
            if idx % 4 == 0:
                ws, we = "09:30", "17:30"
            else:
                ws, we = office_windows[int(rng.integers(0, len(office_windows)))]

        weight_g = int(rng.integers(3, 13)) * 100
        payment = "COD" if rng.random() < 0.42 else "prepaid"
        addr_complete = 0 if rng.random() < 0.14 else 1

        if rng.random() < 0.22:
            p_att, p_fail = 0, 0
        else:
            p_att = int(rng.integers(1, 9))
            fail_p = 0.30 if payment == "COD" else 0.14
            p_fail = int(rng.binomial(p_att, fail_p))

        if atype == "home":
            pref = str(rng.choice(["evening", "morning", "afternoon", "unknown"], p=[0.48, 0.24, 0.16, 0.12]))
        else:
            pref = str(rng.choice(["morning", "afternoon", "evening", "unknown"], p=[0.42, 0.42, 0.04, 0.12]))

        orders.append(
            Order(
                order_id=f"B{idx:04d}",
                date=DEMO_PLANNING_DATE,
                entrance_id=eid,
                lat=lat,
                lon=lon,
                weight_g=weight_g,
                window_start_s=ist_to_seconds(ws),
                window_end_s=ist_to_seconds(we),
                payment=payment,  # type: ignore[arg-type]
                address_type=atype,  # type: ignore[arg-type]
                address_complete=addr_complete,
                prior_attempts=p_att,
                prior_failures=p_fail,
                preferred_slot=pref,  # type: ignore[arg-type]
            )
        )
    return orders


def true_latent_failure_prob(
    order: Order,
    slot: SlotName,
    is_weekend: bool = False,
    availability_penalty: float = 0.0,
    misspecified_shift: bool = False,
) -> float:
    """Independent ground-truth failure probability process (mirrors fixtures.py DGP,
    optionally perturbed to test robustness under model misspecification or low availability)."""
    logit = -1.75 + availability_penalty
    if order.payment == "COD":
        logit += 0.55
    if order.address_complete == 0:
        logit += 0.85

    if order.address_type == "home":
        if slot == "afternoon":
            logit += 0.70
        elif slot == "morning":
            logit += 0.25
        elif slot == "evening":
            logit -= 0.45
    else:
        if slot == "evening":
            logit += 1.25
        elif slot == "morning":
            logit -= 0.35
        elif slot == "afternoon":
            logit -= 0.25

    if order.preferred_slot != "unknown":
        if order.preferred_slot != slot:
            logit += 0.90
        else:
            logit -= 0.30

    if is_weekend:
        logit += 0.80 if order.address_type == "office" else -0.20

    if order.prior_attempts > 0:
        hist_rate = order.prior_failures / order.prior_attempts
        logit += 1.15 * (hist_rate - 0.22)

    if misspecified_shift:
        # Perturb true coefficients to test when ML model is imperfectly calibrated
        if order.address_type == "home" and slot == "evening":
            logit += 0.35
        if order.payment == "COD":
            logit -= 0.20

    return 1.0 / (1.0 + math.exp(-logit))


def simulate_independent_outcomes(
    plan: PlanResult,
    orders: list[Order],
    settings: ScenarioSettings,
    n_trials: int = 1000,
    seed: int = 777,
    availability_penalty: float = 0.0,
    misspecified_shift: bool = False,
) -> dict[str, float]:
    """Run Monte Carlo outcome draws using an independent ground-truth failure DGP
    rather than the ML model's own predicted probabilities."""
    rng = np.random.default_rng(seed)
    order_map = {o.order_id: o for o in orders}

    probs: list[float] = []
    for r in plan.routes:
        for st in r.stops:
            eta_slot = slot_for_time(st.service_start_s)
            for oid in st.order_ids:
                p = true_latent_failure_prob(
                    order_map[oid],
                    eta_slot,
                    is_weekend=False,
                    availability_penalty=availability_penalty,
                    misspecified_shift=misspecified_shift,
                )
                probs.append(p)

    prob_arr = np.asarray(probs, dtype=float)
    draws = rng.random((n_trials, len(prob_arr))) < prob_arr[None, :]
    fail_counts = draws.sum(axis=1).astype(float)

    route_fixed_cost = (plan.total_distance_m / 1000.0) * settings.travel_rate_per_km + (
        plan.total_paid_s / 60.0
    ) * settings.labour_rate_per_min
    total_costs = route_fixed_cost + fail_counts * settings.retry_cost_rs

    return {
        "expected_true_failures": float(prob_arr.sum()),
        "mc_mean_failures": float(np.mean(fail_counts)),
        "mc_std_failures": float(np.std(fail_counts, ddof=1)),
        "mc_mean_total_rs": float(np.mean(total_costs)),
        "mc_std_total_rs": float(np.std(total_costs, ddof=1)),
        "mc_ci95_low_rs": float(np.mean(total_costs) - 1.96 * np.std(total_costs, ddof=1) / math.sqrt(n_trials)),
        "mc_ci95_high_rs": float(np.mean(total_costs) + 1.96 * np.std(total_costs, ddof=1) / math.sqrt(n_trials)),
    }
