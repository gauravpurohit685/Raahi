"""Tests for CSV validation, formula escaping, and deterministic seed-42 fixtures."""

from __future__ import annotations

from pathlib import Path

from raahi.fixtures import (
    DEMO_PLANNING_DATE,
    generate_demo_orders,
    generate_historical_attempts,
    generate_stress_orders,
    malformed_csv_examples,
    three_parcel_fixture_orders,
)
from raahi.inputs import (
    escape_csv_cell,
    orders_to_csv_bytes,
    parse_orders_csv_text,
    template_csv_bytes,
)


def test_demo_fixture_seed42_deterministic_and_valid() -> None:
    o1 = generate_demo_orders(seed=42)
    o2 = generate_demo_orders(seed=42)
    assert len(o1) == 60
    assert o1 == o2
    assert {o.payment for o in o1} == {"COD", "prepaid"}
    assert {o.address_type for o in o1} == {"home", "office"}
    # Includes E17 regression parcels
    assert {"A101", "A102", "A103"}.issubset({o.order_id for o in o1})
    # Round-trip CSV export -> parse succeeds with zero errors
    csv_text = orders_to_csv_bytes(o1).decode("utf-8")
    parsed, errs = parse_orders_csv_text(csv_text)
    assert errs == []
    assert len(parsed) == 60


def test_template_and_three_parcel_fixture() -> None:
    tpl_text = template_csv_bytes().decode("utf-8")
    parsed, errs = parse_orders_csv_text(tpl_text)
    assert errs == []
    assert len(parsed) == 3
    assert parsed == three_parcel_fixture_orders()


def test_historical_attempts_chronological_and_unfiltered_exclusions() -> None:
    hist = generate_historical_attempts(seed=42)
    assert len(hist) == 9000
    assert hist["date"].max() < DEMO_PLANNING_DATE
    assert hist["date"].nunique() == 90
    statuses = set(hist["outcome_status"].unique())
    assert "cancelled_before_dispatch" in statuses
    assert "unknown" in statuses
    assert "completed" in statuses
    # Prior failures never exceed prior attempts
    assert (hist["prior_failures"] <= hist["prior_attempts"]).all()
    assert (hist["prior_attempts"] >= 0).all()


def test_validation_rejects_empty_and_zero_orders() -> None:
    orders, errs = parse_orders_csv_text("")
    assert orders == []
    assert any("empty" in e.cause.lower() for e in errs)

    header_only = (
        "order_id,date,entrance_id,lat,lon,weight_g,window_start,window_end,"
        "payment,address_type,address_complete,prior_attempts,prior_failures,preferred_slot\n"
    )
    orders, errs = parse_orders_csv_text(header_only)
    assert orders == []
    assert any("zero" in e.cause.lower() for e in errs)


def test_validation_rejects_malformed_examples_and_edge_cases() -> None:
    for name, bad_csv in malformed_csv_examples().items():
        orders, errs = parse_orders_csv_text(bad_csv)
        assert orders == [], f"Expected {name} to fail validation"
        assert len(errs) >= 1
        assert all(e.cause and e.remedy for e in errs)

    # Mixed dates & invalid coordinates & negative counts & missing fields
    header = (
        "order_id,date,entrance_id,lat,lon,weight_g,window_start,window_end,"
        "payment,address_type,address_complete,prior_attempts,prior_failures,preferred_slot\n"
    )
    mixed = (
        header
        + "X1,2026-12-15,E1,12.91,77.64,500,09:00,12:00,COD,home,1,1,0,\n"
        + "X2,2026-12-16,E2,95.0,190.0,0,10:00,10:00,COD,home,1,-1,0,morning\n"
    )
    orders, errs = parse_orders_csv_text(mixed)
    assert orders == []
    causes = " ".join(e.cause for e in errs)
    assert "Mixed planning dates" in causes
    assert "Latitude" in causes
    assert "Longitude" in causes
    assert "Non-positive weight_g" in causes
    assert "Negative prior_attempts" in causes
    assert "Invalid window" in causes


def test_csv_formula_injection_escaping() -> None:
    assert escape_csv_cell("=CMD()") == "'=CMD()"
    assert escape_csv_cell("+1+1") == "'+1+1"
    assert escape_csv_cell("-2+3") == "'-2+3"
    assert escape_csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert escape_csv_cell("A101") == "A101"
    assert escape_csv_cell(-5.6) == -5.6
    # Verify stress orders fixture parses cleanly
    stress = generate_stress_orders()
    assert len(stress) == 85

