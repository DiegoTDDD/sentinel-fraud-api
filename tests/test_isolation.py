from conftest import make_tx


def test_tenants_never_see_each_other(client, tenants):
    a, b = tenants["a"], tenants["b"]
    ra = client.post("/v1/transactions/score", json=make_tx("same-id", 9000), headers=a).json()
    rb = client.post("/v1/transactions/score", json=make_tx("same-id", 9500), headers=b).json()
    assert ra["transaction_id"] != rb["transaction_id"]  # same external_id is fine across tenants

    assert client.get(f"/v1/transactions/{ra['transaction_id']}", headers=b).status_code == 404
    assert client.get(f"/v1/alerts/{ra['alert_id']}", headers=b).status_code == 404
    decide = client.post(f"/v1/alerts/{ra['alert_id']}/decision",
                         json={"decision": "legitimate"}, headers=b)
    assert decide.status_code == 404

    list_a = client.get("/v1/alerts", headers=a).json()
    list_b = client.get("/v1/alerts", headers=b).json()
    assert list_a["total"] == 1 and list_b["total"] == 1
    assert list_a["items"][0]["id"] == ra["alert_id"]
    assert list_b["items"][0]["id"] == rb["alert_id"]


def test_threshold_change_does_not_affect_other_tenant(client, tenants):
    client.patch("/v1/tenant/settings", json={"alert_threshold": 0.2}, headers=tenants["a"])
    assert client.get("/v1/tenant/settings", headers=tenants["b"]).json() == {
        "alert_threshold": 0.7}


def test_feature_history_uses_only_own_tenant(client, tenants, app):
    for i in range(4):
        client.post("/v1/transactions/score",
                    json=make_tx(f"a-{i}", 100, customer_id="shared",
                                 timestamp=f"2026-11-30T1{i}:00:00Z"),
                    headers=tenants["a"])
    r = client.post("/v1/transactions/score",
                    json=make_tx("b-0", 100, customer_id="shared",
                                 timestamp="2026-11-30T15:00:00Z"),
                    headers=tenants["b"])
    from sentinel.models import Transaction

    with app.state.session_factory() as s:
        feats = s.get(Transaction, r.json()["transaction_id"]).features
    assert feats["history_count_30d"] == 0
