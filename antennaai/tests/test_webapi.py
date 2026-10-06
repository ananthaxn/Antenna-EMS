"""The web API: local-only middleware, antenna panel routes, LibreChat surface."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from antennaai.webapi.app import app


@pytest.fixture()
def client():
    # Host must look loopback: the middleware rejects anything else.
    return TestClient(app, base_url="http://127.0.0.1:8738")


def test_rejects_non_local_host():
    evil = TestClient(app, base_url="http://evil.example.com:8738")
    resp = evil.get("/api/antenna/health")
    assert resp.status_code == 403
    assert resp.json()["detail"] == "this server is local-only"


def test_health_reports_solver_and_mode(client):
    resp = client.get("/api/antenna/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["mode"] == "web"
    assert body["solver"] == "ok"


def test_create_design_and_state(client):
    resp = client.post("/api/antenna/designs", json={"name": "API Patch", "type": "patch"})
    assert resp.status_code == 200
    assert resp.json()["type"] == "patch"

    listed = client.get("/api/antenna/state").json()
    assert "API Patch" in listed["designs"]

    state = client.get("/api/antenna/designs/API Patch/state").json()
    assert state["name"] == "API Patch"
    assert state["type"] == "patch"
    assert state["runs"] == 0


def test_create_design_requires_name(client):
    resp = client.post("/api/antenna/designs", json={"name": "  "})
    assert resp.status_code == 400


def test_preview_svg_renders_on_demand(client):
    client.post("/api/antenna/designs", json={"name": "PrevViv", "type": "vivaldi"})
    resp = client.get("/api/antenna/designs/PrevViv/preview.svg")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in resp.text and "VIVALDI" in resp.text
    assert resp.headers["cache-control"] == "no-store"


def test_pick_design_binds_conversation(client):
    client.post("/api/antenna/designs", json={"name": "Picked", "type": "dipole"})
    resp = client.post("/api/antenna/design", json={"design": "Picked", "conversationId": None})
    assert resp.status_code == 200
    assert resp.json()["design"] == "Picked"


def test_unknown_design_is_404(client):
    resp = client.get("/api/antenna/designs/NoSuchDesign/state")
    assert resp.status_code == 404


def test_librechat_surface_answers(client):
    assert client.get("/api/config").status_code == 200
    endpoints = client.get("/api/endpoints")
    assert endpoints.status_code == 200
    models = client.get("/api/models")
    assert models.status_code == 200
    # no backend in tests (network guard) -> models may be empty, key must exist
    assert "Antenna" in models.json()


def test_unknown_api_is_librechat_404(client):
    resp = client.get("/api/definitely-not-a-route")
    assert resp.status_code == 404
    assert resp.json() == {"message": "Endpoint not found"}


def test_unbuilt_client_message(client, monkeypatch):
    from antennaai.webapi import app as app_mod

    real = app_mod.web_dist
    monkeypatch.setattr(app_mod, "web_dist", lambda: real().with_name("dist-empty"))
    resp = client.get("/")
    assert resp.status_code == 503
