"""Verify data-backed dashboard APIs from an empty synthetic deployment."""

from __future__ import annotations

import json
import hashlib
from pathlib import Path

import httpx
import pandas as pd
from fastapi.testclient import TestClient

import backend.main as backend_main
from backend.main import create_app
from backend.services.engine import BASE_DIR, DEFAULT_HISTORY_CSV
from raahi.fixtures import generate_demo_orders
from raahi.inputs import parse_orders_csv_text


def assert_exact_case(path: Path) -> None:
    """Catch paths that pass on Windows but fail on a case-sensitive Linux filesystem."""
    current = path
    while current != BASE_DIR:
        assert current.name in {entry.name for entry in current.parent.iterdir()}, str(current)
        current = current.parent


def test_bundled_data_and_clean_dashboard_apis(tmp_path, monkeypatch):
    monkeypatch.setenv("RAAHI_PUBLIC_DEMO", "1")
    real_send = httpx.Client.send

    def refuse_external(self, request, *args, **kwargs):
        if request.url.host != "testserver":
            raise AssertionError(f"Unexpected external request: {request.url}")
        return real_send(self, request, *args, **kwargs)

    monkeypatch.setattr(
        httpx.Client,
        "send",
        refuse_external,
    )

    assert DEFAULT_HISTORY_CSV.is_file()
    history = pd.read_csv(DEFAULT_HISTORY_CSV)
    assert len(history) > 1000
    assert len(generate_demo_orders(seed=42)) == 60
    assert len(parse_orders_csv_text((BASE_DIR / "data/demo/demo_orders.csv").read_text(encoding="utf-8"))[0]) == 60
    assert len(json.loads((BASE_DIR / "data/final_benchmark_30seed.json").read_text(encoding="utf-8"))) > 0

    for path in (BASE_DIR / "data/precomputed").iterdir():
        if path.suffix == ".json":
            json.loads(path.read_text(encoding="utf-8"))
    manifest = json.loads((BASE_DIR / "data/precomputed/manifest.json").read_text(encoding="utf-8"))
    for name, expected_digest in manifest["files"].items():
        assert hashlib.sha256((BASE_DIR / "data/precomputed" / name).read_bytes()).hexdigest() == expected_digest
    assert len(manifest["files"]) == 31
    assert (BASE_DIR / "data/precomputed/risk_seed42.pkl").is_file()
    for path in (
        DEFAULT_HISTORY_CSV,
        BASE_DIR / "data/demo/demo_orders.csv",
        BASE_DIR / "data/final_benchmark_30seed.json",
        BASE_DIR / "data/precomputed/demo_seed42_plans.json",
        BASE_DIR / "data/precomputed/risk_seed42.pkl",
        *(BASE_DIR / "data/templates").glob("*.csv"),
        *(BASE_DIR / "data/precomputed").glob("*osrm*.json"),
    ):
        assert_exact_case(path)

    db = tmp_path / "empty.sqlite3"
    assert not db.exists()
    monkeypatch.chdir(tmp_path)
    with TestClient(create_app(db_path=db)) as client:
        session = {"X-Raahi-Session": "c" * 32}
        dashboard_paths = [
            "/api/v1/health",
            "/api/v1/scenarios",
            "/api/v1/plans/compare?baseline=S1",
            "/api/v1/risk/predictions?plan=D",
            "/api/v1/consolidation?plan=D",
            "/api/v1/routes/geometry?plan=D",
            "/api/v1/riders/assignments?plan=D&rider_id=all",
            "/api/v1/snapshots",
            "/api/v1/orders?page=1&page_size=25&plan=D",
            "/api/v1/costs/breakdown?plan=D",
            "/api/v1/rider/outcomes",
            "/api/v1/benchmarks",
            "/api/v1/sim/state",
            "/api/v1/demo-mode/state",
            "/api/v1/customer/tokens",
            "/api/v1/business/roi",
            "/api/v1/analytics/geo?plan=D&rider_id=all&min_sample_size=3",
        ]
        for path in dashboard_paths:
            response = client.get(path, headers=session)
            assert response.status_code == 200, (path, response.text[:300])
            assert response.json() is not None

        health = client.get("/api/v1/health", headers=session).json()
        assert health["order_count"] == 60
        assert health["risk_model_available"] is True
        assert health["routing_mode"] == "osrm_cached"
        benchmarks = client.get("/api/v1/benchmarks", headers=session).json()
        assert len(benchmarks["bench_30_seed"]) == 7
        assert len(benchmarks["model_evaluations"]) == 3
        tokens = client.get("/api/v1/customer/tokens", headers=session).json()["tokens"]
        assert len(tokens) == 60
        assert client.get(f"/api/v1/customer/track/{tokens[0]['token']}", headers=session).status_code == 200

        for kind in ("orders", "historical_attempts", "riders", "delivery_outcomes"):
            template = client.get(f"/api/v1/templates/{kind}")
            assert template.status_code == 200 and len(template.content) > 100
        assert client.get("/api/v1/orders/template").status_code == 200
        for kind in ("manifest", "ledger", "exceptions", "orders"):
            export = client.get(f"/api/v1/exports/{kind}?plan=D", headers=session)
            assert export.status_code == 200 and export.content
    assert db.exists()

    monkeypatch.setattr(backend_main, "BASE_DIR", tmp_path)
    with TestClient(create_app(db_path="relative.sqlite3")) as relative_client:
        assert relative_client.get("/api/v1/health").json()["order_count"] == 60
    assert (tmp_path / "relative.sqlite3").exists()
