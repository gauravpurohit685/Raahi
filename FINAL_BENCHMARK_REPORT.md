# Raahi · Final Multi-Seed Benchmark Report (`FINAL_BENCHMARK_REPORT.md`)

**Script Executed:** `scripts/run_final_benchmarks.py` ([data/final_benchmark_30seed.json](data/final_benchmark_30seed.json))  
**Scope:** 30 independent synthetic Bengaluru seeds (`seeds = 100..129`, `60` orders/seed, `4` riders, `15 kg` capacity, `09:00–18:00 IST` shift, solver `max_iterations = 250`).  
**Comparison:** `S1` (Sequential Time-Aware NN primary baseline), `Plan B` (PyVRP singletons), `Plan C` (PyVRP grouped visits), `Plan D (No Split)` (`allow_parcel_split=False`), and `Plan D (Parcel Split)` (`allow_parcel_split=True`) evaluated identically across both **`active_route`** and **`fixed_shift`** payroll models.

> **Runtime Accounting Notice:** **Incremental runtime** measures only the local optimiser's execution (`Plan D` search), whereas **End-to-End (E2E) runtime** sums travel matrix construction + prerequisite solver (`Plan C`) + `Plan D` optimisation.

---

## 1. Active-Route Billing (`₹2.0/min` on active route + `₹4.0/km` + `₹60.0/expected failure`)

| Method | Mean (₹) | Median (₹) | SD (₹) | 95% CI (₹) | Cost / Order | Est. Fail Rate | Mean Dist (km) | Coverage | Incremental (ms) | End-to-End (ms) | Negative Savings vs S1 |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| **S1** (Primary Baseline) | `2,415.71` | `2,416.57` | `179.07` | `[2,351.63, 2,479.79]` | `₹40.26` | `33.19%` | `50.38` | `30/30` | `184.2` | `185.5` | `0/30 (0.0%)` |
| **Plan B** (PyVRP Singletons) | `2,052.10` | `2,060.13` | `127.90` | `[2,006.33, 2,097.87]` | `₹34.20` | `31.05%` | `33.38` | `30/30` | `1,432.4` | `1,433.8` | `0/30 (0.0%)` |
| **Plan C** (PyVRP Grouped) | `1,754.59` | `1,780.41` | `141.23` | `[1,704.06, 1,805.13]` | `₹29.24` | `29.42%` | `34.30` | `30/30` | `267.4` | `268.8` | `0/30 (0.0%)` |
| **Plan D (No Split)** | `1,584.48` | `1,569.94` | `107.62` | `[1,545.97, 1,622.99]` | `₹26.41` | `23.40%` | `38.23` | `30/30` | `59.0` | `327.8` | `0/30 (0.0%)` |
| **Plan D (Parcel Split)** | `1,584.65` | `1,582.19` | `109.10` | `[1,545.61, 1,623.69]` | `₹26.41` | `22.98%` | `38.56` | `30/30` | `81.7` | `350.5` | `0/30 (0.0%)` |

---

## 2. Fixed-Shift Billing (`₹4,320.00` fixed 9h payroll across 4 riders + `₹4.0/km` + `₹60.0/expected failure`)

| Method | Mean (₹) | Median (₹) | SD (₹) | 95% CI (₹) | Cost / Order | Est. Fail Rate | Mean Dist (km) | Coverage | Incremental (ms) | End-to-End (ms) | Negative Savings vs S1 |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| **S1** (Primary Baseline) | `5,670.74` | `5,692.98` | `152.90` | `[5,616.02, 5,725.45]` | `₹94.51` | `32.21%` | `47.82` | `30/30` | `195.5` | `195.7` | `0/30 (0.0%)` |
| **Plan B** (PyVRP Singletons) | `5,622.95` | `5,607.56` | `118.95` | `[5,580.38, 5,665.51]` | `₹93.72` | `32.92%` | `29.48` | `30/30` | `501.8` | `502.0` | `9/30 (30.0%)` |
| **Plan C** (PyVRP Grouped) | `5,594.79` | `5,596.60` | `121.99` | `[5,551.14, 5,638.44]` | `₹93.25` | `32.11%` | `29.68` | `30/30` | `157.6` | `157.8` | `9/30 (30.0%)` |
| **Plan D (No Split)** | `5,264.86` | `5,242.22` | `98.88` | `[5,229.48, 5,300.24]` | `₹87.75` | `22.17%` | `36.66` | `30/30` | `59.7` | `217.6` | `0/30 (0.0%)` |
| **Plan D (Parcel Split)** | `5,235.07` | `5,226.67` | `94.30` | `[5,201.33, 5,268.82]` | `₹87.25` | `21.10%` | `38.84` | `30/30` | `83.2` | `241.0` | `0/30 (0.0%)` |

---

## 3. Empirical Findings & Analytical Interpretation

1. **Parcel Splitting Trade-off by Payment Model:**
   - Under **`active_route`** billing, splitting a parcel out of a consolidated gate visit forfeits the `3 min` shared entry saving (`₹6.00` labour penalty at `₹2.0/min`). Because `Plan D` moves greedily, enabling `allow_parcel_split=True` yields virtually identical mean cost (`₹1,584.65` vs `₹1,584.48`) while trimming expected failure rate slightly (`22.98%` vs `23.40%`).
   - Under **`fixed_shift`** payroll, extra route minutes within the already-paid `09:00–18:00 IST` shift cost `₹0`, unlocking profitable individual slot splits: **`Plan D (Parcel Split)` saves an extra `₹29.79/batch`** over `No Split` (`₹5,235.07` vs `₹5,264.86`) and cuts expected failures further from `22.17%` to **`21.10%`**.
2. **Why Risk-Blind Routing Fails Under Fixed-Shift Payroll:**
   - Pure distance-minimizing solvers (`Plan B` and `Plan C`) produce **negative savings vs `S1` in `9/30` seeds (`30.0%`)** under `fixed_shift` billing, because short routes sometimes land in high-failure afternoon slots (`32.92%` / `32.11%`) without minute savings to offset retry penalties. Risk-aware `Plan D` eliminates negative-savings batches completely (`0/30`).
3. **End-to-End vs Incremental Speed:**
   - `Plan D` executes incrementally in **`59–83 ms`**, with complete end-to-end execution (matrix + PyVRP `Plan C` + `Plan D`) completing in **`~241–351 ms`** per 60-order batch across both billing modes.
