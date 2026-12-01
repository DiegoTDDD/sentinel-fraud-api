from conftest import StubBundle, fresh_db_url, make_tx
from fastapi.testclient import TestClient

from sentinel import services
from sentinel.api import create_app


def score(client, h, ext, amount):
    return client.post("/v1/transactions/score", json=make_tx(ext, amount), headers=h).json()


def test_stats_are_tenant_scoped_and_consistent(client, tenants):
    a, b = tenants["a"], tenants["b"]
    for i, amount in enumerate([500, 7500, 9500, 8000]):
        score(client, a, f"t{i}", amount)
    first_alert = score(client, a, "t9", 9900)["alert_id"]
    client.post(f"/v1/alerts/{first_alert}/decision", json={"decision": "confirmed_fraud"},
                headers=a)
    s = client.get("/v1/stats", headers=a).json()
    assert s["transactions"] == 5
    assert s["alerts"] == {"open": 3, "decided": 1}
    assert s["decisions"] == {"confirmed_fraud": 1, "legitimate": 0}
    assert s["threshold"] == 0.7
    assert len(s["score_histogram"]) == 10 and sum(s["score_histogram"]) == 5
    assert s["score_histogram"][0] == 1 and s["score_histogram"][9] == 2
    assert 0 < s["mean_score"] < 1
    empty = client.get("/v1/stats", headers=b).json()
    assert empty["transactions"] == 0 and empty["mean_score"] is None


def test_seed_generates_scored_activity_for_caller_only(client, tenants, monkeypatch):
    monkeypatch.setenv("SENTINEL_ALLOW_SAMPLE_DATA", "true")
    r = client.post("/v1/demo/seed", json={"customers": 6, "days": 4}, headers=tenants["a"])
    assert r.status_code == 201
    body = r.json()
    assert body["transactions"] > 0 and isinstance(body["seed"], int)
    assert client.get("/v1/stats", headers=tenants["a"]).json()["transactions"] == body[
        "transactions"]
    assert client.get("/v1/stats", headers=tenants["b"]).json()["transactions"] == 0


def test_seed_limits(client, tenants, monkeypatch):
    monkeypatch.setenv("SENTINEL_ALLOW_SAMPLE_DATA", "true")
    h = tenants["a"]
    too_big = client.post("/v1/demo/seed", json={"customers": 81, "days": 4}, headers=h)
    assert too_big.status_code == 422
    too_long = client.post("/v1/demo/seed", json={"customers": 5, "days": 22}, headers=h)
    assert too_long.status_code == 422
    monkeypatch.setattr(services, "SEED_TX_LIMIT", 3)
    for i in range(3):
        score(client, h, f"x{i}", 100)
    full = client.post("/v1/demo/seed", json={"customers": 5, "days": 3}, headers=h)
    assert full.status_code == 409


def test_seed_requires_key(client):
    assert client.post("/v1/demo/seed", json={}).status_code == 401


def test_demo_info(monkeypatch):
    monkeypatch.delenv("SENTINEL_DEMO_API_KEY", raising=False)
    with TestClient(create_app(database_url=fresh_db_url(), bundle=StubBundle())) as c:
        assert c.get("/demo-info").status_code == 404
    monkeypatch.setenv("SENTINEL_DEMO_API_KEY", "demo-xyz")
    with TestClient(create_app(database_url=fresh_db_url(), bundle=StubBundle())) as c:
        assert c.get("/demo-info").json() == {"api_key": "demo-xyz"}


def test_dashboard_files_are_served_with_csp(client):
    page = client.get("/app/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "<title>Sentinel" in page.text
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    for asset, kind in (("/app/app.js", "javascript"), ("/app/app.css", "css")):
        r = client.get(asset)
        assert r.status_code == 200 and kind in r.headers["content-type"]
    assert page.headers["x-content-type-options"] == "nosniff"


def test_root_redirects_to_dashboard(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/app/"


def test_dashboard_never_uses_innerhtml():
    """FR-305: server text is rendered through text nodes only."""
    from importlib import resources

    js = resources.files("sentinel").joinpath("web/app.js").read_text("utf-8")
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "eval(" not in js
