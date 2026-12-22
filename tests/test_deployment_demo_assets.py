"""Bundled road data, model loading, and independent public visitors."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.services.engine import _load_default_risk_bundle
from raahi.travel import clear_matrix_cache


def test_bundled_seed42_survives_routing_outage_and_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("RAAHI_PUBLIC_DEMO", "1")
    _load_default_risk_bundle.cache_clear()
    clear_matrix_cache()

    def no_training(*args, **kwargs):
        raise AssertionError("Default model retrained during startup")

    monkeypatch.setattr("backend.services.engine.train_risk_model", no_training)
    original_send = httpx.Client.send

    def no_osrm(self, request, *args, **kwargs):
        if request.url.host == "router.project-osrm.org":
            raise httpx.ConnectError("OSRM unavailable", request=request)
        return original_send(self, request, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "send", no_osrm)
    database = tmp_path / "public.sqlite3"
    a = {"X-Raahi-Session": "a" * 32}
    b = {"X-Raahi-Session": "b" * 32}
    with TestClient(create_app(db_path=database)) as client:
        ha = client.get("/api/v1/health", headers=a).json()
        hb = client.get("/api/v1/health", headers=b).json()
        assert ha["order_count"] == hb["order_count"] == 60
        assert ha["risk_model_available"] and hb["risk_model_available"]
        assert ha["routing_mode"] == hb["routing_mode"] == "osrm_cached"
        for plan in ("A", "B", "C", "D", "S1", "S2", "S3"):
            geometry = client.get(f"/api/v1/routes/geometry?plan={plan}", headers=b).json()
            assert geometry["routing_mode"] == "osrm_cached"
            assert not geometry["fallback_used"]
            assert geometry["routes"] and all(route["geometry_source"] == "osrm_road" and route["cache_hit"] for route in geometry["routes"])
        total_a = client.get("/api/v1/costs/breakdown", headers=a).json()["breakdown"]["expected_total_rs"]
        total_b = client.get("/api/v1/costs/breakdown", headers=b).json()["breakdown"]["expected_total_rs"]
        assert total_a == total_b
        token_a = client.get("/api/v1/customer/tokens", headers=a).json()["tokens"][0]
        token_b = client.get("/api/v1/customer/tokens", headers=b).json()["tokens"][0]
        assert token_a["token"] != token_b["token"]
        assert client.get(f"/api/v1/customer/track/{token_b['token']}", headers=a).json()["order_id"] == token_b["order_id"]
        assert client.post("/api/v1/demo/load", json={"fixture": "three_parcel"}, headers=a).json()["order_count"] == 3
        assert client.get("/api/v1/health", headers=b).json()["order_count"] == 60
        assert client.get(f"/api/v1/orders?session_id={'a' * 32}").json()["total"] == 3
        assert client.get(f"/api/v1/orders?session_id={'b' * 32}").json()["total"] == 60
        assert client.post("/api/v1/demo/reset", headers=b).json()["order_count"] == 60
        for plan in ("A", "B", "C", "D", "S1", "S2", "S3"):
            reset_geometry = client.get(f"/api/v1/routes/geometry?plan={plan}", headers=b).json()
            assert reset_geometry["routing_mode"] == "osrm_cached"
            assert all(route["geometry_source"] == "osrm_road" for route in reset_geometry["routes"])

    with TestClient(create_app(db_path=database)) as restarted:
        assert restarted.get("/api/v1/health", headers=a).json()["order_count"] == 60

    monkeypatch.setenv("RAAHI_PUBLIC_DEMO", "0")
    with TestClient(create_app(db_path=tmp_path / "local.sqlite3")) as local:
        batch_id = local.get("/api/v1/scenarios").json()["active_batch_id"]
        assert local.patch(f"/api/v1/scenarios/{batch_id}/settings", json={"routing_provider": "osrm"}).status_code == 200
        assert local.post("/api/v1/optimise", json={"sync": True}).json()["status"] == "completed"
        local_total = local.get("/api/v1/costs/breakdown").json()["breakdown"]["expected_total_rs"]
        assert local_total == total_b
