# Raahi Phase 2A & 2B — Technical Audit & Benchmark Report

**Date:** 2026-12-14  
**Scope:** Independent technical audit, departure-slack bug fix, stronger-baseline benchmarking, 30-seed statistical analysis, scalability (`50–500` orders), sensitivity sweeps, independent Monte Carlo outcome validation, and Phase 2B enhancements (fixed-shift vs active-route payment, parcel-level splitting in Plan D, OSRM road-network integration, and calibrated 10%–40% failure prevalence scenarios).  
**Important Distinction:** All benchmark batches, matrices, and failure histories in this report are **synthetic simulation results** (`seed=42` and `seeds=100..129`). Estimated rupee savings reflect simulated pre-dispatch expectations under a 1-retry completion scenario and are **not** real pilot actuals; real pilot measurement requires observed handover records and realised fleet costs.

---

## 1. Executive Audit Findings & Root-Cause Investigation

### 1.1 Why Phase 1 Showed Plan D at 50.90 km / 421.7 min vs Plan C at 35.01 km / 557.8 min
An audit of every stop and departure timestamp uncovered a **genuine schedule-replay bug** in [raahi/replay.py](file:///e:/lastmile/raahi/replay.py) (`compute_optimal_departure()`):

- **Root Cause:** `compute_optimal_departure()` originally capped depot departure delay at `visits[0].earliest_start_s - first_travel` (Stop 1's earliest opening). When Stop 1 had a wide window (e.g. `13:00–18:00`) and Stop 2+ opened later (`16:00–18:00`), `replay_route()` departed early (`12:50`) and inserted **`266.7 min` of artificial mid-route waiting** across Plan C (`557.8 min` total paid time) and **`305.2 min`** across Plan B (`710.3 min`), even though PyVRP's own `Route.start_time()` delayed departure (`15:30` on `R3`) to achieve **`0.0 min` wait**.
- **Fix Implemented:** Replaced `compute_optimal_departure()` with Savelsbergh-style forward slack absorption bounded by the backward latest-feasible departure. Verified `0` seconds discrepancy (`diff == 0`) against PyVRP's `Route.start_time()`, `Route.wait_duration()`, and `Route.duration()` across every route.
- **Post-Fix Seed-42 Behaviour (with Phase 2B Parcel-Level Splitting):**
  - **Plan C** achieves its true **`0.0 min` wait** (`35.01 km`, `291.07 min` paid, `17.53` expected failures, **`₹1,773.91`**).
  - **Plan D (whole-visit moves only)** travels `43.03 km` (`+8.02 km`), takes `315.12 min` paid (`+24.05 min`), and lowers expected failures to `15.22` (`-2.31` failures), yielding **`₹1,715.69`** (`-₹58.22` vs Plan C).
  - **Plan D (with Phase 2B parcel-level splitting)** splits 2 high-risk parcels out of shared visits when profitable after paying the 3-minute gate entry penalty, travelling `43.52 km` and lowering expected failures further to **`14.72`**, yielding **`₹1,702.72`** (`-₹71.19` vs Plan C).

---

## 2. Seed-42 Per-Plan & Per-Rider Time Breakdown (Post-Fix)

Active route paid time equals `driving (outbound + return) + waiting + service`. Shift idle outside the active route is reported separately as `pre_idle` (`09:00` to `departure`) and `post_idle` (`return` to `18:00`).  
**Primary Comparison Baseline:** **S1 (Sequential Time-Aware Nearest Neighbour)** is used as the primary operational baseline (`0.0 min` waiting on seed 42), while **Plan A** (deterministic round-robin baseline) and **S2/S3** are retained for full auditability.

| Plan | Visits | Dist (km) | Outbound + Return Drive (min) | Return Only (min) | Wait (min) | Service (min) | Paid Time (min) | Pre-Dep Idle (min) | Post-Ret Idle (min) | Exp. Failures | Total Cost (₹) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **S1** · Sequential Time-Aware NN *(Primary Baseline)* | 60 | 51.24 | 153.8 | 48.7 | 0.0 | 300.0 | 453.8 | 902.4 | 803.8 | 20.69 | ₹2,354.00 |
| **A** · Nearest Feasible (Round-Robin) | 60 | 87.03 | 261.1 | 46.7 | 330.2 | 300.0 | 891.4 | 1004.4 | 264.2 | 19.17 | ₹3,281.05 |
| **S2** · Geo Sweep Clustering + NN | 60 | 53.80 | 161.5 | 36.5 | 196.2 | 300.0 | 657.7 | 893.1 | 609.2 | 19.88 | ₹2,723.57 |
| **S3** · Clarke-Wright CVRP-TW | 60 | 34.20 | 102.6 | 22.0 | 388.2 | 300.0 | 790.9 | 827.3 | 541.9 | 19.13 | ₹2,866.41 |
| **B** · PyVRP Individual Visits | 60 | 35.01 | 105.1 | 13.6 | 0.0 | 300.0 | 405.1 | 831.0 | 923.9 | 18.02 | ₹2,031.26 |
| **C** · PyVRP Grouped Visits | 22 | 35.01 | 105.1 | 18.3 | 0.0 | 186.0 | 291.1 | 849.6 | 1019.4 | 17.53 | ₹1,773.91 |
| **D** · Risk-Aware (Whole Visits Only) | 22 | 43.03 | 129.1 | 27.5 | 0.0 | 186.0 | 315.1 | 770.8 | 1074.1 | 15.22 | ₹1,715.69 |
| **D** · Risk-Aware (+ Parcel Splitting) | 24 | 43.52 | — | — | — | — | — | — | — | 14.72 | **₹1,702.72** |

### End-to-End vs Incremental Computation Runtime (Seed 42, 60 Orders)

- **ML Risk Model Training (90-day history, 9,000 rows):** `911 ms` (cached across scenario replans).
- **End-to-End Pipeline (`A + S1 + B + C + D`, `active_route`):** `3,589 ms` total (`1,724 ms` under `fixed_shift`).
- **Incremental Plan D Execution Alone:** `82.1 ms` (whole-visit moves) / `105.4 ms` (with parcel-level splitting).

### Per-Rider Breakdown (Plans S1, A, C, D-Whole on Seed 42)

| Plan | Rider | Stops (Parcels) | Dep → Ret (IST) | Dist (km) | Drive (Ret) (min) | Wait (min) | Service (min) | Paid (min) | Pre-Idle / Post-Idle (min) | Load (g) |
|---|---|---:|---|---:|---:|---:|---:|---:|---|---:|
| **S1** | R1 | 19 (19) | 12:08 → 14:18 | 11.66 | 35.0 (13.3) | 0.0 | 95.0 | 130.0 | 188.4 / 221.7 | 15,000 |
| **S1** | R2 | 16 (16) | 15:52 → 17:52 | 13.54 | 40.6 (13.1) | 0.0 | 80.0 | 120.6 | 411.7 / 7.7 | 13,600 |
| **S1** | R3 | 18 (18) | 11:37 → 13:58 | 16.99 | 51.0 (10.1) | 0.0 | 90.0 | 141.0 | 157.3 / 241.7 | 14,900 |
| **S1** | R4 | 7 (7) | 11:25 → 12:27 | 9.05 | 27.2 (12.2) | 0.0 | 35.0 | 62.2 | 145.1 / 332.8 | 5,100 |
| **C** | R1 | 6 (16) | 11:22 → 12:38 | 8.65 | 26.0 (6.6) | 0.0 | 50.0 | 76.0 | 141.9 / 322.2 | 10,700 |
| **C** | R2 | 6 (14) | 10:00 → 11:17 | 10.20 | 30.6 (7.6) | 0.0 | 46.0 | 76.6 | 60.0 / 403.4 | 13,300 |
| **C** | R3 | 6 (16) | 15:30 → 16:56 | 11.80 | 35.4 (2.6) | 0.0 | 50.0 | 85.4 | 390.3 / 64.3 | 13,200 |
| **C** | R4 | 4 (14) | 13:17 → 14:11 | 4.37 | 13.1 (1.6) | 0.0 | 40.0 | 53.1 | 257.5 / 229.5 | 11,400 |
| **D** | R1 | 6 (16) | 11:01 → 12:21 | 10.09 | 30.3 (12.2) | 0.0 | 50.0 | 80.3 | 120.9 / 338.8 | 10,700 |
| **D** | R2 | 6 (14) | 10:00 → 11:17 | 10.20 | 30.6 (7.6) | 0.0 | 46.0 | 76.6 | 60.0 / 403.4 | 13,300 |
| **D** | R3 | 7 (19) | 15:18 → 17:12 | 18.48 | 55.4 (2.6) | 0.0 | 59.0 | 114.4 | 377.5 / 48.1 | 14,900 |
| **D** | R4 | 3 (11) | 12:32 → 13:16 | 4.27 | 12.8 (5.1) | 0.0 | 31.0 | 43.8 | 212.3 / 283.9 | 9,700 |

---

## 3. Input Consistency, Cost Audit, Leakage & Payment Model Verification

1. **Input & Matrix Consistency:** Verified programmatically across `S1–S3` and `A–D` that all plans share identical `Order` records, effective windows, `15,000 g` rider limit, `09:00–18:00 IST` shift, `TravelMatrix`, and rates.
2. **Independent Cost Audit:** Recomputing leg-by-leg distance, route time, and slot risk outside `costs.py` matched `compute_plan_cost()` to `1e-9`.
3. **Target & Data Leakage Audit:** `build_feature_dataframe()` in [raahi/risk.py](file:///e:/lastmile/raahi/risk.py) projects only pre-dispatch features and excludes `failed_first_attempt`, `outcome_status`, `true_prob`, and `attempt_timestamp`. Preprocessing fits strictly on the earliest 60-day training dates (`2026-09-16` to `2026-11-14`), evaluated against validation (`2026-11-15` to `2026-11-29`) and untouched test (`2026-11-30` to `2026-12-14`).
4. **Active-Route vs Fixed-Shift Payment Comparison (Seed 42):**
   - Under **`active_route`**, paying `₹2/min` solely for active route duration leaves `770.8 + 1074.1 = 1,844.9` rider-minutes (`30.75` cumulative rider-hours across the 4-rider 9-hour shift) outside billed route time in Plan D.
   - Under **`fixed_shift`** (Phase 2B), all 4 riders are paid `4 × 540 min × ₹2/min = ₹4,320.00` identically across every plan, so **saved rider minutes generate ₹0.00 monetary savings**, and PyVRP + Plan D optimize pure distance (`₹4/km`) vs retry cost (`₹60/retry`):

| Payment Model | S1 Total (Labour ₹) | A Total (Labour ₹) | C Total (Dist km, Fail) | D Total (Dist km, Fail) | Saving S1 → D |
|---|---:|---:|---|---|---|
| `active_route` | ₹2,354.00 (₹907.53) | ₹3,281.05 (₹1,782.70) | ₹1,773.91 (35.01 km, 17.53) | **₹1,702.72** (43.52 km, 14.72) | **₹651.28** (`₹10.85/ord`) |
| `fixed_shift` | ₹5,581.67 (₹4,320.00) | ₹5,778.79 (₹4,320.00) | ₹5,551.55 (30.06 km, 18.52) | **₹5,264.03** (41.74 km, 12.95) | **₹317.64** (`₹5.29/ord`) |

---

## 4. 30-Seed Statistical Benchmark (`seeds = 100..129`, 60 Orders, `active_route`, Whole-Visit Plan D)

| Method | Total Cost Mean ± SD (₹) | 95% CI Mean (₹) | Median (₹) | Dist Mean (km) | Paid Time Mean (min) | Wait Mean (min) | Exp. Fail Mean | Runtime Mean (ms) | Complete Batches | Feasible |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **S1** · Sequential Time NN *(Primary)* | 2,415.71 ± 179.07 | [2,348.85, 2,482.58] | 2,416.57 | 50.38 | 509.6 | 58.5 | 19.92 | 189.9 | 30/30 | 30/30 |
| **A** · Round-Robin NN | 2,966.42 ± 318.69 | [2,847.42, 3,085.42] | 2,927.86 | 79.15 | 717.8 | 180.5 | 20.24 | 149.5 | 29/30 | 30/30 |
| **S3** · Clarke-Wright CVRP-TW | 2,708.46 ± 192.23 | [2,636.68, 2,780.24] | 2,722.84 | 31.91 | 700.6 | 304.8 | 19.66 | 16.0 | 30/30 | 30/30 |
| **S2** · Geo Sweep + NN | 2,597.80 ± 230.20 | [2,511.84, 2,683.76] | 2,609.19 | 53.47 | 575.7 | 115.3 | 20.54 | 101.3 | 30/30 | 30/30 |
| **B** · PyVRP Singletons | 2,050.39 ± 128.93 | [2,002.25, 2,098.54] | 2,053.21 | 33.23 | 399.9 | 0.2 | 18.63 | 2,117.9 | 30/30 | 30/30 |
| **C** · PyVRP Grouped | 1,754.59 ± 141.23 | [1,701.86, 1,807.33] | 1,780.41 | 34.30 | 279.2 | 0.1 | 17.65 | 390.3 | 30/30 | 30/30 |
| **D** · Risk-Aware | **1,584.48 ± 107.62** | **[1,544.29, 1,624.66]** | **1,569.94** | 38.23 | 294.6 | 3.8 | **14.04** | **23.2** | **30/30** | **30/30** |

**Estimated Saving per Original Order (30 Seeds, Complete Batches):**
- **S1 (Primary Baseline) → Plan D (`n=30`):** Mean **`₹13.85`** (Median `₹13.96`, SD `₹3.51`, 95% CI `[₹12.54, ₹15.16]`, Min `₹8.20`, Max `₹21.92`).
- **Plan A → Plan D (`n=29`):** Mean **`₹23.20`** (Median `₹22.26`, SD `₹5.21`, 95% CI `[₹21.31, ₹25.10]`).
- **S2 → Plan D (`n=30`):** Mean **`₹16.89`** (95% CI `[₹15.46, ₹18.31]`).
- **S3 → Plan D (`n=30`):** Mean **`₹18.73`** (95% CI `[₹17.30, ₹20.17]`).
- **Plan C → Plan D (`n=30`):** Mean **`₹2.84`** (Median `₹2.21`, SD `₹2.20`, 95% CI `[₹2.02, ₹3.66]`, Min `₹0.00`, Max `₹9.95`).

---

## 5. Scalability Benchmark (`50, 100, 250, 500` Orders)

| Orders (Riders) | Matrix (ms) | S1 SeqNN Cost (ms) | Plan A Cost (ms) | Plan B Cost (ms) | Plan C Cost (Visits, ms) | Plan D Cost (ms) | Coverage |
|---:|---:|---:|---:|---:|---:|---:|---|
| **50** (4) | 1.4 | ₹2,282.75 (158 ms) | ₹2,098.52 (105 ms) | ₹1,521.09 (1,945 ms) | ₹1,403.11 (18v, 349 ms) | **₹1,306.26** (52 ms) | 50/50 (100%) |
| **100** (7) | 4.3 | ₹3,976.31 (631 ms) | ₹5,177.84 (383 ms) | ₹3,536.39 (1,866 ms) | ₹3,037.13 (32v, 925 ms) | **₹2,720.21** (72 ms) | 100/100 (100%) |
| **250** (17) | 13.5 | ₹9,718.63 (3,589 ms) | ₹12,708.83 (1,201 ms) | ₹8,794.00 (2,206 ms) | ₹7,873.85 (81v, 3,028 ms) | **₹7,234.53** (179 ms) | 250/250 (100%) |
| **500** (34) | 71.3 | ₹17,344.81 (15,872 ms) | ₹22,946.07 (8,203 ms) | ₹15,808.38 (4,287 ms) | ₹13,597.00 (158v, 5,237 ms) | **₹12,952.76** (413 ms) | 500/500 (100%) |

---

## 6. Sensitivity & Configurable Prevalence Scenarios (Seed 42)

### 6.1 Operational Parameter Sweeps

| Dimension | Setting | S1 SeqNN (₹) | Plan A (₹) | Plan C (₹) | Plan D (₹) | Saving S1→D / order | Saving C→D / order |
|---|---|---:|---:|---:|---:|---:|---:|
| **Fuel / Travel** | ₹2.0/km | 2,251.51 | 3,106.99 | 1,708.86 | 1,626.94 | ₹10.41 | ₹1.37 |
| **Fuel / Travel** | ₹4.0/km *(Default)* | 2,354.00 | 3,281.05 | 1,773.91 | 1,715.69 | ₹10.64 | ₹0.97 |
| **Fuel / Travel** | ₹8.0/km | 2,558.97 | 3,629.17 | 1,918.93 | 1,805.24 | ₹12.56 | ₹1.89 |
| **Fuel / Travel** | ₹12.0/km | 2,763.93 | 4,096.25 | 2,054.01 | 1,948.40 | ₹13.59 | ₹1.76 |
| **Labour Rate** | ₹1.0/min | 1,900.23 | 2,389.70 | 1,487.81 | 1,340.48 | ₹9.33 | ₹2.46 |
| **Labour Rate** | ₹4.0/min | 3,261.53 | 5,063.75 | 2,361.01 | 2,250.30 | ₹16.85 | ₹1.85 |
| **Labour Rate** | ₹6.0/min | 4,169.07 | 6,846.45 | 2,943.15 | 2,841.44 | ₹22.13 | ₹1.70 |
| **Retry Cost** | ₹0.0 | 1,112.50 | 2,130.82 | 722.19 | 722.19 | ₹6.51 | **₹0.00** |
| **Retry Cost** | ₹30.0 | 1,733.25 | 2,705.93 | 1,248.05 | 1,196.57 | ₹8.94 | ₹0.86 |
| **Retry Cost** | ₹120.0 | 3,595.50 | 4,431.28 | 2,825.64 | 2,499.90 | ₹18.26 | ₹5.43 |
| **Retry Cost** | ₹180.0 | 4,836.99 | 5,581.51 | 3,877.36 | 3,332.17 | ₹25.08 | ₹9.09 |
| **Traffic** | 25 km/h × 1.15 | 2,231.46 | 3,140.34 | 1,696.29 | 1,587.73 | ₹10.73 | ₹1.81 |
| **Traffic** | 15 km/h × 1.45 | 2,859.17 | 3,470.97 | 1,892.34 | 1,878.38 | ₹16.35 | ₹0.23 |
| **Traffic** | 12 km/h × 1.60 | 2,779.22 | 3,763.25 | 2,046.24 | 1,974.44 | ₹13.41 | ₹1.20 |
| **Availability** | Narrow ≤2h windows | 2,536.73 | 3,522.25 | 1,922.23 | 1,913.96 | ₹10.38 | ₹0.14 |

### 6.2 Configurable Synthetic Failure Prevalence Scenarios (Phase 2B)

Each scenario calibrates the latent logistic intercept (`base_logit`) via bisection on the 90-day synthetic history while keeping all structural feature effects fixed, then retrains the 60/15/15 classifier and evaluates operational savings (with parcel-level splitting enabled):

| Target Prevalence | Achieved Prevalence | Calibrated Logit | Test Brier (vs Baseline) | Test AP | Test Precision / Recall (@0.40) | S1 Cost (₹) | Plan C Cost (₹) | Plan D Cost (₹) | Saving S1→D / order | Saving C→D / order |
|---:|---:|---:|---|---:|---|---:|---:|---:|---:|---:|
| **10%** | 10.17% | −3.57 | 0.0762 (vs 0.0806) | 0.2155 | 0.3913 / 0.0709 | 1,472.32 | 1,018.27 | **978.63** | ₹8.23 | ₹0.66 |
| **15%** | 15.14% | −3.06 | 0.1138 (vs 0.1250) | 0.3305 | 0.4267 / 0.1517 | 1,652.20 | 1,174.08 | **1,106.87** | ₹9.09 | ₹1.12 |
| **20%** | 19.84% | −2.71 | 0.1330 (vs 0.1491) | 0.3946 | 0.4514 / 0.2481 | 1,793.38 | 1,299.02 | **1,215.34** | ₹9.63 | ₹1.39 |
| **30%** | 30.16% | −2.15 | 0.1737 (vs 0.2049) | 0.5425 | 0.5119 / 0.4662 | 2,144.08 | 1,592.78 | **1,489.41** | ₹10.91 | ₹1.72 |
| **40%** | 40.12% | −1.68 | 0.1985 (vs 0.2380) | 0.6514 | 0.5714 / 0.6619 | 2,599.99 | 2,013.00 | **1,955.30** | ₹10.74 | ₹0.96 |

---

## 7. Independent Outcome Simulation (2,000-Trial Monte Carlo Validation)

| Regime (Seed 42, 2,000 Trials) | S1 Mean Fail (Cost ₹) | Plan A Mean Fail (Cost ₹) | Plan C Mean Fail (Cost ₹) | Plan D Mean Fail (Cost ₹) | Plan D vs C Realised ΔFail (ΔCost ₹) |
|---|---:|---:|---:|---:|---|
| **Well-Specified DGP** | 21.53 (₹2,404.48 ± 8.87) | 19.78 (₹3,317.35 ± 8.77) | 18.35 (₹1,823.34 ± 8.67) | **16.03 (₹1,763.85 ± 8.50)** | **−2.33 failures (−₹59.48)** |
| **Misspecified DGP** | 21.33 (₹2,392.51 ± 8.98) | 20.02 (₹3,332.17 ± 8.96) | 18.01 (₹1,802.55 ± 8.63) | **15.96 (₹1,760.10 ± 8.63)** | **−2.04 failures (−₹42.44)** |
| **Low-Availability (+0.65 logit)** | 29.39 (₹2,875.72 ± 9.44) | 27.32 (₹3,769.84 ± 9.24) | 25.77 (₹2,268.33 ± 9.20) | **23.39 (₹2,205.99 ± 9.23)** | **−2.38 failures (−₹62.33)** |

Across 30 independent seeds (`100..129`, 400 MC trials/seed), Plan D achieved `₹3.03/order` mean realised MC saving over Plan C (95% CI `[₹2.18, ₹3.88]`) and **0 out of 30 seeds** showed a loss even under the misspecified DGP.
