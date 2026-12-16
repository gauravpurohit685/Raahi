"""Regression tests for Phase 2B: fixed-shift payroll, parcel splitting, OSRM client/fallback, and 10-40% failure scenarios."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import httpx

from raahi.costs import build_per_order_ledger, compute_plan_cost
from raahi.fixtures import (
    SUPPORTED_FAILURE_PREVALENCES,
    calibrate_orders_for_prevalence,
    generate_demo_orders,
    generate_historical_attempts,
    generate_historical_attempts_for_prevalence,
    three_parcel_fixture_orders,
)
from raahi.models import Order, ScenarioSettings, ist_to_seconds
from raahi.planning import run_plan_c, run_plan_d
from raahi.replay import verify_plan_coverage
from raahi.risk import train_risk_model
from raahi.travel import build_travel_matrix, clear_matrix_cache, get_route_geometry


def test_fixed_shift_payment_excludes_minute_savings_and_reconciles_ledger() -> None:
    orders = generate_demo_orders(seed=42)
    settings_fixed = ScenarioSettings(payment_model="fixed_shift")
    mat = build_travel_matrix(orders, settings_fixed, generated_date=orders[0].date)
    rb = train_risk_model(generate_historical_attempts(seed=42), settings_fixed.review_threshold)

    pc = run_plan_c(orders, mat, settings_fixed, rb)
    pd_res = run_plan_d(pc, orders, mat, settings_fixed, rb, allow_parcel_split=True)

    bdc = compute_plan_cost(pc, len(orders), 0, settings_fixed, risk_available=True)
    bdd = compute_plan_cost(pd_res, len(orders), 0, settings_fixed, risk_available=True)

    expected_fixed_payroll = 4 * 540.0 * 2.0  # 4 riders * 9 hours * Rs 2/min = Rs 4320
    assert bdc.labour_rs == expected_fixed_payroll
    assert bdd.labour_rs == expected_fixed_payroll
    assert bdd.expected_total_rs <= bdc.expected_total_rs

    allocs, rec = build_per_order_ledger(pd_res, orders, settings_fixed, risk_available=True)
    assert len(allocs) == len(orders)
    assert abs(rec["sum_labour_rs"] - expected_fixed_payroll) < 1e-9
    assert abs(rec["sum_total_rs"] - bdd.expected_total_rs) < 1e-9


def test_plan_d_parcel_level_splitting_improves_upon_whole_visit_plan_d() -> None:
    orders = generate_demo_orders(seed=42)
    settings = ScenarioSettings()
    mat = build_travel_matrix(orders, settings, generated_date=orders[0].date)
    rb = train_risk_model(generate_historical_attempts(seed=42), settings.review_threshold)

    pc = run_plan_c(orders, mat, settings, rb)
    pd_whole = run_plan_d(pc, orders, mat, settings, rb, allow_parcel_split=False)
    pd_split = run_plan_d(pc, orders, mat, settings, rb, allow_parcel_split=True)

    assert verify_plan_coverage(pd_split, orders) == []
    assert pd_split.is_complete and pd_split.is_feasible

    bd_whole = compute_plan_cost(pd_whole, len(orders), 0, settings, True)
    bd_split = compute_plan_cost(pd_split, len(orders), 0, settings, True)
    assert bd_split.expected_total_rs <= bd_whole.expected_total_rs


def test_osrm_table_route_and_offline_fallback(monkeypatch, tmp_path: Path) -> None:
    clear_matrix_cache()
    orders = three_parcel_fixture_orders()
    settings_osrm = ScenarioSettings(
        routing_provider="osrm",
        osrm_base_url="http://mock-osrm.local",
        osrm_profile="driving",
    )

    class _FakeResp:
        def __init__(self, payload: dict):
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url: str, params=None):
            if "/table/v1/" in url:
                # Asymmetric road distances & durations for [HUB_HSR, E17]
                return _FakeResp(
                    {
                        "code": "Ok",
                        "distances": [[0.0, 1450.2], [1620.8, 0.0]],
                        "durations": [[0.0, 260.4], [295.1, 0.0]],
                    }
                )
            if "/route/v1/" in url:
                return _FakeResp(
                    {
                        "code": "Ok",
                        "routes": [
                            {
                                "geometry": {
                                    "type": "LineString",
                                    "coordinates": [[77.6389, 12.9116], [77.6415, 12.9119], [77.6446, 12.9121]],
                                }
                            }
                        ],
                    }
                )
            raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    mat = build_travel_matrix(orders, settings_osrm, generated_date="2026-12-15", cache_dir=tmp_path)
    assert not mat.is_estimated
    assert not mat.fallback_used
    assert mat.dist("HUB_HSR", "E17") == 1450
    assert mat.dist("E17", "HUB_HSR") == 1621
    assert mat.dur("HUB_HSR", "E17") == 260
    assert mat.dur("E17", "HUB_HSR") == 295

    geom = get_route_geometry([(12.9116, 77.6389), (12.9121, 77.6446)], settings_osrm, cache_dir=tmp_path)
    assert geom["geometry_source"] == "osrm_road"
    assert not geom["fallback_used"]
    assert len(geom["coordinates"]) == 3

    # Now test graceful fallback when OSRM endpoint fails
    clear_matrix_cache()
    settings_fail = replace(settings_osrm, osrm_base_url="http://unreachable-osrm.local")

    class _FailClient(_FakeClient):
        def get(self, url: str, params=None):
            raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(httpx, "Client", _FailClient)
    mat_fb = build_travel_matrix(orders, settings_fail, generated_date="2026-12-15", cache_dir=tmp_path / "fb")
    assert mat_fb.is_estimated
    assert mat_fb.fallback_used
    assert "Connection refused" in mat_fb.fallback_reason

    geom_fb = get_route_geometry([(12.9116, 77.6389), (12.9121, 77.6446)], settings_fail, cache_dir=tmp_path / "fb")
    assert geom_fb["geometry_source"] == "schematic"
    assert geom_fb["fallback_used"]


def test_configurable_prevalence_scenarios_achieve_targets() -> None:
    orders = generate_demo_orders(seed=42)
    for target in SUPPORTED_FAILURE_PREVALENCES:
        hist_df, meta = generate_historical_attempts_for_prevalence(target, seed=42)
        assert abs(meta["achieved_prevalence"] - target) <= 0.015
        rb = train_risk_model(hist_df, review_threshold=0.40)
        assert rb.available
        cal_orders = calibrate_orders_for_prevalence(orders, target, seed=42)
        assert len(cal_orders) == len(orders)
