import pytest

from sentinel.ml import train_from_synthetic


@pytest.fixture(scope="session")
def trained_bundle():
    """Model trained once per test session on a mid-sized synthetic dataset."""
    return train_from_synthetic(n_customers=1500, days=40, seed=42)


import math  # noqa: E402
import os  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from sentinel.api import create_app  # noqa: E402
from sentinel.ml import Prediction  # noqa: E402


class StubBundle:
    """Predictable scorer for API tests: score = amount in BRL / 10,000 (capped at 1)."""

    version = "stub-1"
    metrics: dict = {}

    def predict(self, rows):
        return [Prediction(score=min(1.0, round(math.expm1(r["amount_log"]) / 10_000, 6)),
                           reasons=["Stub reason"]) for r in rows]


TEST_DATABASE_URL = os.getenv("SENTINEL_TEST_DATABASE_URL", "sqlite://")


def fresh_db_url() -> str:
    """A clean database for one app: in-memory SQLite, or a wiped PostgreSQL schema in CI."""
    if TEST_DATABASE_URL.startswith("sqlite"):
        return TEST_DATABASE_URL
    from sqlalchemy import create_engine, text

    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    return TEST_DATABASE_URL


@pytest.fixture
def app():
    return create_app(database_url=fresh_db_url(), bundle=StubBundle())


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def tenants(app, client):
    """Two tenants; returns {'a': headers, 'b': headers}."""
    from sentinel.services import create_tenant

    with app.state.session_factory() as s:
        _, key_a = create_tenant(s, "Acme Bank")
        _, key_b = create_tenant(s, "Globex Pay")
    return {"a": {"X-API-Key": key_a}, "b": {"X-API-Key": key_b}}


def make_tx(external_id="tx-1", amount=100.0, customer_id="cust-1",
            timestamp="2026-11-30T14:00:00Z", **overrides):
    body = {"external_id": external_id, "customer_id": customer_id, "amount": amount,
            "currency": "BRL", "merchant_category": "grocery", "channel": "pos",
            "country": "BR", "timestamp": timestamp}
    body.update(overrides)
    return body
