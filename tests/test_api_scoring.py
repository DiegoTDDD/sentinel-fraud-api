from conftest import fresh_db_url, make_tx


def test_health_reports_model_version(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "model_version": "stub-1"}


def test_missing_or_invalid_key_is_rejected_and_nothing_stored(client, tenants):
    assert client.post("/v1/transactions/score", json=make_tx()).status_code == 401
    bad = {"X-API-Key": "sk_wrong"}
    assert client.post("/v1/transactions/score", json=make_tx(), headers=bad).status_code == 401
    r = client.post("/v1/transactions/score", json=make_tx(), headers=tenants["a"])
    assert r.status_code == 201  # same external_id still new: nothing was stored before


def test_score_response_shape(client, tenants):
    r = client.post("/v1/transactions/score", json=make_tx(amount=2000), headers=tenants["a"])
    assert r.status_code == 201
    body = r.json()
    assert body["risk_score"] == 0.2
    assert body["risk_level"] == "low"
    assert body["reasons"] == ["Stub reason"]
    assert body["model_version"] == "stub-1"
    assert body["alert_id"] is None
    got = client.get(f"/v1/transactions/{body['transaction_id']}", headers=tenants["a"])
    assert got.status_code == 200 and got.json()["amount"] == 2000


def test_risk_levels(client, tenants):
    levels = {}
    for i, amount in enumerate([1000, 5000, 9000]):
        r = client.post("/v1/transactions/score", json=make_tx(f"tx-{i}", amount),
                        headers=tenants["a"])
        levels[amount] = r.json()["risk_level"]
    assert levels == {1000: "low", 5000: "medium", 9000: "high"}


def test_validation_errors_are_field_level(client, tenants):
    cases = [
        make_tx(amount=-5),
        make_tx(currency="JPY"),
        make_tx(merchant_category="spaceships"),
        make_tx(channel="fax"),
        {k: v for k, v in make_tx().items() if k != "amount"},
    ]
    for body in cases:
        r = client.post("/v1/transactions/score", json=body, headers=tenants["a"])
        assert r.status_code == 422, body
        assert r.json()["detail"][0]["loc"][-1] in {"amount", "currency", "merchant_category",
                                                    "channel"}


def test_duplicate_external_id_returns_original_result(client, tenants):
    first = client.post("/v1/transactions/score", json=make_tx(amount=8000), headers=tenants["a"])
    again = client.post("/v1/transactions/score", json=make_tx(amount=10), headers=tenants["a"])
    assert first.status_code == 201 and again.status_code == 200
    assert again.json() == first.json()


def test_history_feeds_features(client, tenants, app):
    for i in range(3):
        client.post("/v1/transactions/score",
                    json=make_tx(f"h-{i}", 100, timestamp=f"2026-11-30T1{i}:00:00Z"),
                    headers=tenants["a"])
    r = client.post("/v1/transactions/score",
                    json=make_tx("h-3", 1000, timestamp="2026-11-30T13:30:00Z"),
                    headers=tenants["a"])
    from sentinel.models import Transaction

    with app.state.session_factory() as s:
        feats = s.get(Transaction, r.json()["transaction_id"]).features
    assert feats["tx_count_24h"] == 3
    assert feats["amount_to_customer_avg"] == 10.0


def test_bulk_scoring_keeps_order_and_limits_size(client, tenants):
    txs = [make_tx(f"b-{i}", 1000 * (i + 1)) for i in range(5)]
    r = client.post("/v1/transactions/score/bulk", json={"transactions": txs},
                    headers=tenants["a"])
    assert r.status_code == 200
    assert [x["external_id"] for x in r.json()["results"]] == [f"b-{i}" for i in range(5)]
    too_many = {"transactions": [make_tx(f"x-{i}") for i in range(501)]}
    assert client.post("/v1/transactions/score/bulk", json=too_many,
                       headers=tenants["a"]).status_code == 422


def test_service_refuses_to_start_without_model(tmp_path, monkeypatch):
    import pytest
    from fastapi.testclient import TestClient

    from sentinel.api import create_app

    monkeypatch.setenv("SENTINEL_MODEL_PATH", str(tmp_path / "missing.joblib"))
    with pytest.raises(FileNotFoundError):
        with TestClient(create_app(database_url=fresh_db_url())):
            pass
