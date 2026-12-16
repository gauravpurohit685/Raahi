"""Run final 30-seed benchmarks comparing S1, Plan B, Plan C, Plan D (whole-visit), and Plan D (parcel-split)
across both active_route and fixed_shift billing modes, measuring end-to-end vs incremental runtimes.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from raahi.benchmarks import generate_orders_for_seed, run_baseline_nearest_neighbour
from raahi.costs import compute_plan_cost
from raahi.fixtures import generate_historical_attempts
from raahi.models import ScenarioSettings
from raahi.planning import run_plan_b, run_plan_c, run_plan_d
from raahi.risk import train_risk_model
from raahi.travel import build_travel_matrix


def _summarize(records: list[dict], s1_costs: list[float]) -> dict:
    costs = [r["total_rs"] for r in records]
    n = len(costs)
    mean_c = statistics.mean(costs)
    med_c = statistics.median(costs)
    sd_c = statistics.stdev(costs) if n > 1 else 0.0
    ci_half = 1.96 * sd_c / math.sqrt(n) if n > 1 else 0.0
    neg_sav = sum(1 for c, s1 in zip(costs, s1_costs) if c > s1 + 1e-6)
    return {
        "n": n,
        "mean_rs": round(mean_c, 2),
        "median_rs": round(med_c, 2),
        "std_rs": round(sd_c, 2),
        "ci95_low_rs": round(mean_c - ci_half, 2),
        "ci95_high_rs": round(mean_c + ci_half, 2),
        "cost_per_order_rs": round(mean_c / 60.0, 2),
        "mean_fail_rate_pct": round(100.0 * statistics.mean(r["exp_fail"] for r in records) / 60.0, 2),
        "mean_km": round(statistics.mean(r["km"] for r in records), 2),
        "complete_batches": f"{sum(1 for r in records if r['complete'])}/{n}",
        "mean_incremental_ms": round(statistics.mean(r["inc_ms"] for r in records), 1),
        "mean_e2e_ms": round(statistics.mean(r["e2e_ms"] for r in records), 1),
        "negative_savings_vs_s1": f"{neg_sav}/{n} ({100.0 * neg_sav / n:.1f}%)",
    }


def main() -> None:
    rb = train_risk_model(generate_historical_attempts(seed=42), review_threshold=0.40)
    seeds = list(range(100, 130))
    results: dict[str, dict] = {}

    for mode in ("active_route", "fixed_shift"):
        settings = ScenarioSettings(payment_model=mode, solver_max_iterations=250)
        by_method: dict[str, list[dict]] = {
            "S1": [],
            "Plan B": [],
            "Plan C": [],
            "Plan D (No Split)": [],
            "Plan D (Parcel Split)": [],
        }

        for seed in seeds:
            orders = generate_orders_for_seed(seed=seed, num_orders=60)
            t_mat0 = time.perf_counter()
            matrix = build_travel_matrix(orders, settings, generated_date=orders[0].date)
            mat_ms = (time.perf_counter() - t_mat0) * 1000.0

            p_s1 = run_baseline_nearest_neighbour(orders, matrix, settings, rb)
            bd_s1 = compute_plan_cost(p_s1, len(orders), 0, settings, risk_available=True)
            by_method["S1"].append({
                "total_rs": bd_s1.expected_total_rs,
                "exp_fail": bd_s1.expected_failures,
                "km": bd_s1.total_km,
                "complete": p_s1.is_complete and p_s1.is_feasible,
                "inc_ms": p_s1.runtime_ms,
                "e2e_ms": mat_ms + p_s1.runtime_ms,
            })

            p_b = run_plan_b(orders, matrix, settings, rb)
            bd_b = compute_plan_cost(p_b, len(orders), 0, settings, risk_available=True)
            by_method["Plan B"].append({
                "total_rs": bd_b.expected_total_rs,
                "exp_fail": bd_b.expected_failures,
                "km": bd_b.total_km,
                "complete": p_b.is_complete and p_b.is_feasible,
                "inc_ms": p_b.runtime_ms,
                "e2e_ms": mat_ms + p_b.runtime_ms,
            })

            p_c = run_plan_c(orders, matrix, settings, rb)
            bd_c = compute_plan_cost(p_c, len(orders), 0, settings, risk_available=True)
            by_method["Plan C"].append({
                "total_rs": bd_c.expected_total_rs,
                "exp_fail": bd_c.expected_failures,
                "km": bd_c.total_km,
                "complete": p_c.is_complete and p_c.is_feasible,
                "inc_ms": p_c.runtime_ms,
                "e2e_ms": mat_ms + p_c.runtime_ms,
            })

            p_d_whole = run_plan_d(p_c, orders, matrix, settings, rb, allow_parcel_split=False)
            bd_dw = compute_plan_cost(p_d_whole, len(orders), 0, settings, risk_available=True)
            by_method["Plan D (No Split)"].append({
                "total_rs": bd_dw.expected_total_rs,
                "exp_fail": bd_dw.expected_failures,
                "km": bd_dw.total_km,
                "complete": p_d_whole.is_complete and p_d_whole.is_feasible,
                "inc_ms": p_d_whole.runtime_ms,
                "e2e_ms": mat_ms + p_c.runtime_ms + p_d_whole.runtime_ms,
            })

            p_d_split = run_plan_d(p_c, orders, matrix, settings, rb, allow_parcel_split=True)
            bd_ds = compute_plan_cost(p_d_split, len(orders), 0, settings, risk_available=True)
            by_method["Plan D (Parcel Split)"].append({
                "total_rs": bd_ds.expected_total_rs,
                "exp_fail": bd_ds.expected_failures,
                "km": bd_ds.total_km,
                "complete": p_d_split.is_complete and p_d_split.is_feasible,
                "inc_ms": p_d_split.runtime_ms,
                "e2e_ms": mat_ms + p_c.runtime_ms + p_d_split.runtime_ms,
            })

        s1_costs = [r["total_rs"] for r in by_method["S1"]]
        results[mode] = {m: _summarize(recs, s1_costs) for m, recs in by_method.items()}

    out_path = ROOT / "data" / "final_benchmark_30seed.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
