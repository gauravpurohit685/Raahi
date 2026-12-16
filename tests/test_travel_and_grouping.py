"""Tests for travel matrix validation, caching, and compatible visit grouping."""

from __future__ import annotations

import json
from dataclasses import replace

from raahi.fixtures import three_parcel_fixture_orders
from raahi.grouping import build_compatible_visits
from raahi.models import Order, ScenarioSettings, ist_to_seconds
from raahi.travel import (
    build_travel_matrix,
    clear_matrix_cache,
    load_local_matrix_json,
    validate_travel_matrix,
)


def test_three_parcel_regression_fixture_groups_and_saves_6_min() -> None:
    orders = three_parcel_fixture_orders()
    settings = ScenarioSettings()
    visits, rejections = build_compatible_visits(orders, settings)

    assert len(rejections) == 0
    assert len(visits) == 1
    v = visits[0]
    assert v.entrance_id == "E17"
    assert set(v.order_ids) == {"A101", "A102", "A103"}
    assert v.total_weight_g == 2300
    assert v.service_duration_s == 9 * 60
    assert v.earliest_start_s == ist_to_seconds("16:00")
    assert v.latest_start_s == ist_to_seconds("16:51")
    assert v.entry_time_saved_s == 6 * 60


def test_three_parcel_fixture_splits_when_a101_ends_at_1530() -> None:
    orders = three_parcel_fixture_orders()
    modified = [
        replace(o, window_end_s=ist_to_seconds("15:30")) if o.order_id == "A101" else o
        for o in orders
    ]
    settings = ScenarioSettings()
    visits, rejections = build_compatible_visits(modified, settings)

    # All three can no longer share a single visit
    assert len(visits) >= 2
    assert all(len(v.order_ids) < 3 for v in visits)
    assert any(r.reason_code == "window_conflict" for r in rejections)


def test_distinct_entrances_never_merge_even_at_identical_coords() -> None:
    orders = three_parcel_fixture_orders()
    o_other = replace(orders[0], order_id="B999", entrance_id="E99")
    visits, _ = build_compatible_visits(orders + [o_other], ScenarioSettings())
    assert len(visits) == 2
    assert {v.entrance_id for v in visits} == {"E17", "E99"}


def test_capacity_and_confirmed_slot_rejections_preserved() -> None:
    o1 = Order(
        order_id="C1", date="2026-12-15", entrance_id="E1", lat=12.91, lon=77.64,
        weight_g=9000, window_start_s=ist_to_seconds("10:00"), window_end_s=ist_to_seconds("16:00"),
        payment="COD", address_type="home", address_complete=1, prior_attempts=0, prior_failures=0,
        preferred_slot="unknown",
    )
    o2 = replace(o1, order_id="C2", weight_g=7000)  # Combined 16,000 g > 15,000 g
    visits, rejs = build_compatible_visits([o1, o2], ScenarioSettings())
    assert len(visits) == 2
    assert any(r.reason_code == "capacity_exceeded" for r in rejs)

    # Confirmed slot narrows o3 to morning, preventing merge with o4 evening
    o3 = replace(o1, order_id="C3", weight_g=500, confirmed_start_s=ist_to_seconds("10:00"), confirmed_end_s=ist_to_seconds("11:00"))
    o4 = replace(o1, order_id="C4", weight_g=500, window_start_s=ist_to_seconds("14:00"), window_end_s=ist_to_seconds("16:00"))
    visits2, rejs2 = build_compatible_visits([o3, o4], ScenarioSettings())
    assert len(visits2) == 2
    assert any(r.reason_code == "confirmed_slot_conflict" for r in rejs2)


def test_travel_matrix_units_cache_and_validation() -> None:
    clear_matrix_cache()
    orders = three_parcel_fixture_orders()
    s1 = ScenarioSettings(detour_factor=1.3, speed_kmh=20.0)
    s2 = ScenarioSettings(detour_factor=1.5, speed_kmh=20.0)

    m1 = build_travel_matrix(orders, s1, generated_date="2026-12-15")
    m1_cached = build_travel_matrix(orders, s1, generated_date="2026-12-15")
    m2 = build_travel_matrix(orders, s2, generated_date="2026-12-15")

    assert m1 is m1_cached
    assert m1.cache_key != m2.cache_key
    assert m1.distance_m[0][0] == 0 and m1.duration_s[0][0] == 0
    assert m1.distance_m[0][1] > 0 and m1.duration_s[0][1] > 0
    assert m2.distance_m[0][1] >= m1.distance_m[0][1]
    assert validate_travel_matrix(m1) == []

    # Local JSON asymmetric matrix validation & unreachable check
    asymmetric_payload = {
        "location_ids": ["HUB_HSR", "E17"],
        "distance_m": [[0, 1200], [1500, 0]],
        "duration_s": [[0, 200], [260, 0]],
        "source": "local_road_cache",
        "profile": "two_wheeler",
        "units": "metres,seconds",
        "generated_date": "2026-12-15",
    }
    mat, errs = load_local_matrix_json(json.dumps(asymmetric_payload))
    assert mat is not None and errs == []
    assert mat.dist("HUB_HSR", "E17") == 1200
    assert mat.dist("E17", "HUB_HSR") == 1500

    unreachable_payload = {
        **asymmetric_payload,
        "distance_m": [[0, 10**9], [1500, 0]],
        "duration_s": [[0, 10**9], [260, 0]],
    }
    mat_bad, errs_bad = load_local_matrix_json(json.dumps(unreachable_payload))
    assert mat_bad is None
    assert any("Unreachable" in e for e in errs_bad)

