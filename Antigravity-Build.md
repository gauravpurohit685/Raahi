# Antigravity build brief | Raahi
## Last-mile delivery optimisation for Indian cities

Act as the implementation engineer for our Build to Lead Challenge prototype. Build, run, debug and test the working application in the current workspace. Continue through the demo and documentation after planning. Inspect existing files first, preserve unrelated work, and create a fresh project directory if needed. Make reversible choices independently. Keep the app local and use synthetic identities. Leave external messaging, payments and deployment disabled.

**The challenge we selected**

> Failed deliveries and poorly planned routes push up the cost per order in Indian cities. Build a solution that plans routes, consolidates orders and predicts failed deliveries, and shows the cost saved per delivery.

**Product goal.** A dispatcher at one Bengaluru hub can load today's orders, inspect first-attempt failure risk, group compatible deliveries, compare feasible rider routes and explain the estimated rupees saved. A rider can inspect the resulting manifest and record an outcome for each parcel. Use Raahi as a replaceable working name.

## 1. Build boundaries and stack

- Write our own implementation. Study [Millimetre](https://github.com/rajatk2001/millimetre-last-mile-routing) for the concept of testing route plans against common conditions. Its README describes simulated delivery data and states that no license is included. Keep its code, assets, outputs and performance figures out of this submission. Credit the reference in the README.
- Use Python 3.11, Streamlit, pandas, scikit-learn, [PyVRP](https://github.com/PyVRP/PyVRP), Plotly, SQLite and pytest. Check the actual installed library interfaces, test a compatible dependency set and pin the working versions. Use one solver. If PyVRP cannot be installed after reasonable troubleshooting, use [OR-Tools](https://developers.google.com/optimization/routing/vrptw) behind the same interface and document the change.
- Make the sample run offline after installation. Use one local process and small typed Python modules. No paid keys, remote inference, external database or live traffic dependency. A local demo must work on Windows and Linux.
- Prioritise a complete import-to-export flow. Defer authentication, a native mobile app, a chatbot, live GPS and multi-hub planning until every acceptance check passes.

Suggested structure

~~~text
app.py
raahi/
  inputs.py        # CSV, typed records and validation
  fixtures.py      # deterministic orders and historical attempts
  travel.py        # matrix providers, cache and units
  risk.py          # training, time split, scoring and evaluation
  grouping.py      # compatibility and split logic
  planning.py      # baseline, solver adapter, candidate schedules
  replay.py        # independent feasibility and ETA checks
  costs.py         # common ledger and comparisons
  storage.py       # batches, versions and rider outcomes
  views/           # planning, exceptions, comparison, rider manifest
data/demo/
tests/
requirements.txt
README.md
DEMO.md
~~~

## 2. Make the first run useful

Open directly on a populated dispatch screen. Generate the following fixtures with seed 42. All values here are adjustable prototype assumptions. Label them in the interface.

- One fictional depot near HSR Layout, Bengaluru. Use realistic coordinate ranges around HSR, BTM and Koramangala. Create a feasible demonstration batch of 60 parcels for 4 riders, each with a 15 kg load limit, one trip, a 09:00–18:00 IST shift and depot return. Validate feasibility with the actual implementation. Include both prepaid and COD, residential and office stops, repeated entrances and narrow windows.
- Make a separate stress fixture with excess demand and incompatible windows. Keep malformed CSV examples separate from valid orders. Include one isolated three-parcel regression fixture described below.
- Generate 90 days of synthetic first-attempt history before the planning date, roughly 100 attempts per day. Assign plausible slot preferences, prior customer history, payment type, address quality and occasional random variation. Use a documented stochastic process with a hidden random draw to create outcomes. Save the seed, assumptions and date range. Keep hidden probabilities, realised outcomes and future events out of model features.
- CSV columns for current orders are shown below. Use integer grams, local date, 24-hour IST and a stable entrance identifier. A blank preference means unknown. The promise is hard and the preference is soft. Include a downloadable template and the full demo CSV.

~~~csv
order_id,date,entrance_id,lat,lon,weight_g,window_start,window_end,payment,address_type,address_complete,prior_attempts,prior_failures,preferred_slot
A101,2026-12-15,E17,12.9121,77.6446,800,14:00,18:00,COD,home,1,4,2,evening
A102,2026-12-15,E17,12.9121,77.6446,600,15:00,18:00,prepaid,home,1,2,0,afternoon
A103,2026-12-15,E17,12.9121,77.6446,900,16:00,17:00,prepaid,home,1,0,0,evening
~~~

- Add historical fields attempt_timestamp and failed_first_attempt (1 for unsuccessful first physical attempt, 0 for successful). Exclude cancellations before dispatch and orders with unknown outcomes from supervised training. Derive historical counts strictly before each row. Treat new customers as unknown with a smoothed historical rate and a cold-start flag.
- Reject duplicate IDs, conflicting coordinates for one entrance, invalid coordinates, missing required fields, mixed dates, invalid categories, negative counts, failures above attempts, nonpositive weights and invalid windows. Give row numbers, causes and remedies. Preserve the last valid batch if import fails. Keep valid but operationally infeasible orders visible in exceptions.
- Persist versioned plan snapshots and settings. A rerun must never duplicate orders or outcomes. Use transactions and unique keys, escape formula-like CSV cells on export, and require explicit reset for demo state. Do not collect names or phone numbers.

## 3. Implement the planning engine

### A. Create one shared travel matrix

Store integer metres and seconds, including the depot. Prefer a cached road matrix if an authorised source is available. Support loading a local matrix keyed by location IDs with metadata for source, profile, units and generation date. Validate dimensions, nonnegative values, zero diagonal and reachability. Allow asymmetric travel. Key caches by coordinates, order of locations and provider settings.

For the guaranteed offline demo, use Haversine distance times an editable detour factor of 1.3 and 20 km/h average speed. Display “Estimated distances · simulated travel times” wherever this mode is active. Both are scenario assumptions. Draw straight connecting lines with sequence arrows on a local coordinate plot when tiles are unavailable. Identify schematic lines in the legend. Never describe this as turn-by-turn navigation. Use the same matrix in every comparison.

### B. Score the probability of a failed first attempt

- Use a scikit-learn preprocessing pipeline with categorical encoding, numeric imputation and logistic regression. Model the proposed service slot, weekday, address type, address completeness, payment type, historical failure rate, history size and whether the proposed slot matches the preference. Include an interaction between address type and slot. Define morning before 12:00, afternoon 12:00–15:59, evening from 16:00 IST.
- Split by whole dates, earliest 60 days for fitting, next 15 for validation and final 15 for untouched testing. Fit transforms on training data only. Report sample sizes, failure prevalence, precision, recall, average precision, Brier score and a predicted-vs-observed table by risk band against a training-prevalence predictor. Explain undefined metrics. Never fabricate metrics when training fails.
- Score each feasible slot before routing and rescore each parcel at the final simulated ETA. Display the score, model version and up to two contributing features derived from the fitted coefficients. Use descriptive language, avoid causal claims. Make a review threshold configurable, initially 0.40. Do not auto-cancel high-risk orders.
- Provide a simulated confirmation panel. The dispatcher may enter a confirmed window inside the promise. Require a nonempty intersection and replan all affected stops. Preserve the original plan for audit. Never silently change the promise or subtract a fixed risk discount. Charge for each simulated contact once. Show how much the slot and cost changed.

### C. Turn parcels into compatible visits

Use the same verified entrance ID and compatible coordinates. A PIN code or proximity alone cannot establish a shared entrance. Keep separate recipient records. For a candidate group G use

~~~text
load = sum(parcel weights)
service = 3 minutes for entry + 2 minutes per parcel
earliest start = max(effective window starts)
latest start = min(effective window ends) - service
~~~

Sort by closing time, then order ID. Add a parcel only if the full group still has a common start, fits a rider, and respects any confirmed slots. Check the entire group after each merge. Split and retry when grouping prevents a feasible route. Preserve a reason for every rejected merge. Distinct nearby entrances can share a trip as separate stops. Show original parcel count, resulting visits, grouped parcel IDs and entry time saved. Recheck service windows during replay.

For the three sample rows above, one rider carries 2,300 g. A shared visit lasts 9 minutes and can start from 16:00 through 16:51. Three separate visits take 15 minutes in total. The 6 minutes saved are entry time only. Change A101's end to 15:30 and verify that all three can no longer share a visit.

### D. Compare four plans on the same original orders

| Plan | Construction | What the difference measures |
|---|---|---|
| A | Deterministic nearest feasible next order per rider, one order per visit, ties by earliest deadline then ID | Reproducible dispatch baseline |
| B | PyVRP on individual orders | Routing contribution vs A |
| C | PyVRP on compatible groups | Grouping contribution vs B |
| D | C plus slot-specific risk and feasible rescheduling | Risk-aware planning contribution vs C |

- All plans enforce capacity, availability, shift start/end, travel, waiting, service completion, one visit per assigned parcel and return to depot. For A, check insertion and depot return and try a repair pass before flagging an order. Use the same inputs, rates and availability information across A–D within a comparison. A new confirmation creates a new scenario. Keep scenario changes distinct from algorithm effects.
- For B and C minimise travel and paid rider time. Scale solver inputs to integers and document the conversion. Set a fixed seed and bounded iterations. Independently replay each returned route from the depot. Never report a solver timeout as proof of infeasibility. Distinguish invalid data, constraint violations and search limits.
- For D start with C. Rank visits by potential reduction in expected retry cost across feasible slots. For the top candidates, try constrained slot windows or feasible insertions elsewhere in a route. Recompute downstream ETAs, waiting, return, every affected risk and total cost. Retain a change only when feasible and cheaper at equal coverage. Cap the search, report actual runtime, and keep C when it wins. A constant risk fee for every order cannot change sequence if every order is served.
- Preserve unmatched records with a reason. If full coverage fails, provide a clearly labelled feasible partial plan or a failure report. Never silently drop an order. Suppress headline savings if either plan omits an original parcel or violates a hard constraint. With a feasible but expensive plan show signed savings, including losses.

## 4. Make savings auditable

Use one cost function for A–D. Defaults below are fictional demo settings, editable by the dispatcher. Use full precision internally and round currency for display.

~~~text
travel = total km including return × ₹4/km
labour = total paid route minutes × ₹2/minute
paid minutes = driving + waiting + service + return travel
retry = sum of final per-parcel failure probabilities × ₹60
contact = number of simulated contacts × ₹1
expected cost = travel + labour + retry + contact
estimated saving per original order = (cost_A - cost_D) / original order count
saving percent = 100 × (cost_A - cost_D) / cost_A
~~~

The retry charge is the assumed incremental cost of one later attempt per failed parcel. State this simplification and flag possible shared retry costs. The travel rate excludes labour. Do not add entry savings twice. A contact already made applies to all plans in the same scenario. Disable division for zero orders or zero baseline cost.

Headline the estimated saving per original order. For the challenge's per-delivery metric, use a clearly stated scenario in which every failed first attempt succeeds on one retry. Then each original order produces one completed delivery. For real observations, report actual cost divided by distinct completed orders for a closed batch, with completion counts, outstanding orders and retry costs. Compare actual savings only with a comparable observed baseline. Never label predictions as realised savings.

Show each component and the A→B, B→C and C→D differences. Include a per-order ledger. For each rider, divide travel and paid time costs equally among that rider's parcels, then add individual expected retry and applicable contact cost. Label these allocations. Reconcile sums to the plan total and handle rounding consistently.

**Arithmetic fixture only.** For 100 eventually delivered orders, assume A uses 120 km, 900 rider-minutes, 15 expected failures and 0 contacts. D uses 100 km, 810 minutes, 10 expected failures and 0 contacts. A costs ₹480 + ₹1,800 + ₹900 = ₹3,180. D costs ₹400 + ₹1,620 + ₹600 = ₹2,620. Difference ₹560, or ₹5.60 per delivery and 17.61%. Test this in isolation. Never hardcode these numbers into the live demo.

## 5. Build the interaction

- **Dispatch board.** Start with Load demo, Upload CSV, Plan routes and scenario settings. Put a persistent synthetic-data label near the date and hub. Use a clean light layout, high-contrast navy text, teal for savings, amber for review and visible text labels. Use Indian currency formatting and IST.
- **Routes.** Show colour-coded rider paths, numbered stops and depot, a linked stop table, ETA, grouped parcels, load versus capacity and return time. Let the dispatcher filter by rider or search an order ID. Provide the same information without map tiles.
- **Review queue.** Sort by expected avoidable retry cost. Show suggested slot, current and alternative probability, explanation and additional route cost. Allow a simulated confirmation, rerun and undo by restoring a snapshot. Show a reason if the recommended slot cannot fit.
- **Savings.** Compare all four plans in a table and component chart. Expose rates, data source, assumptions, coverage, expected failures, on-time count and signed savings. Allow downloading route manifests, exceptions and cost ledgers as CSV.
- **Rider view.** Provide a phone-width ordered list with grouped parcel checkboxes and statuses for delivered or failed with reason. A failure affects only that parcel. Support one later retry, retain attempt history and keep actuals separate. Mark completed stops read-only during replanning and preserve remaining vehicle load and current time, or explicitly restrict replanning to pre-dispatch in the MVP.
- Handle empty input, busy state, repeated clicks, stale results after edits, offline mode, impossible plans and a missing model. If risk is unavailable, expose routing-only results with the retry comparison disabled.

## 6. Build order and proof of completion

1. Implement fixtures, upload validation, matrix and deterministic baseline. Verify units and depot return on a tiny hand-calculated case.
2. Add B and C, independent replay, split logic and the shared cost ledger. Verify capacity and coverage before UI polish.
3. Train the classifier, create the metrics report and implement D. Include a test where waiting for a safer slot costs more than the expected retry benefit.
4. Connect every action to real computation, add the rider manifest and exports, then exercise the complete workflow in a browser. Check desktop and mobile widths.
5. Run automated tests and a fresh-start smoke test. Fix failures and rerun. Record actual commands, outputs and remaining limitations.

Required checks

- Every original ID appears exactly once as assigned or explicitly unassigned. No duplicated parcels across riders. All accepted plans obey capacity, service completion and shift end including return.
- Test the three-order fixture, non-overlapping windows, conflicting entrances, overweight parcels, zero orders, invalid CSV, overnight windows, unavailable roads and repeated outcome submissions.
- Verify training dates precede test dates, outcome fields cannot enter scoring, unknown categories work and probabilities stay within [0,1]. Prove that changing an ETA can change risk and that a rejected candidate preserves the previous plan.
- Validate the ₹5.60 fixture, zero-denominator handling, negative savings, ledger reconciliation, contact accounting and suppression of savings for incomplete plans. Alter a cost rate and confirm fresh results.
- With networking disabled load the sample, run A–D, inspect a shared stop, simulate confirmation, replan, export the manifest, record a failed handover and reload the app. Verify persisted state. Use a seeded, feasible demo and report genuine numbers even if a feature contributes zero.

Deliver the repository, runnable app, sample inputs, tests, pinned dependencies, README, model evaluation summary and a 90-second DEMO.md script. Include exact PowerShell and POSIX setup commands. Support these commands after environment activation

~~~sh
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app.py
~~~

Finish by reporting what runs, what you verified, how to launch it and which features still depend on simulated inputs. Clearly identify any unexecuted checks. Keep the prototype demonstrable without credentials.
