from conftest import StubBundle, make_tx
from fastapi.testclient import TestClient

from sentinel.api import create_app
from sentinel.models import Tenant

DEMO_KEY = "demo-public-key-for-tests"


def test_demo_tenant_is_created_from_env(monkeypatch):
    monkeypatch.setenv("SENTINEL_DEMO_API_KEY", DEMO_KEY)
    app = create_app(database_url="sqlite://", bundle=StubBundle())
    with TestClient(app) as client:
        r = client.post("/v1/transactions/score", json=make_tx(),
                        headers={"X-API-Key": DEMO_KEY})
        assert r.status_code == 201


def test_demo_tenant_not_duplicated_on_restart(monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_DEMO_API_KEY", DEMO_KEY)
    url = f"sqlite:///{tmp_path / 'demo.db'}"
    for _ in range(2):
        app = create_app(database_url=url, bundle=StubBundle())
        with TestClient(app):
            pass
    with app.state.session_factory() as s:
        assert s.query(Tenant).count() == 1


def test_no_demo_tenant_without_env(monkeypatch):
    monkeypatch.delenv("SENTINEL_DEMO_API_KEY", raising=False)
    app = create_app(database_url="sqlite://", bundle=StubBundle())
    with TestClient(app):
        with app.state.session_factory() as s:
            assert s.query(Tenant).count() == 0


def test_root_redirects_to_docs(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307)
    assert r.headers["location"] == "/docs"
