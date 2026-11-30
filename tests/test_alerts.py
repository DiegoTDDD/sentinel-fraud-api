from conftest import make_tx


def score(client, headers, ext, amount):
    return client.post("/v1/transactions/score", json=make_tx(ext, amount), headers=headers).json()


def test_alert_created_at_or_above_threshold_only(client, tenants):
    h = tenants["a"]
    high = score(client, h, "t1", 8500)
    low = score(client, h, "t2", 2000)
    edge = score(client, h, "t3", 7000)
    assert high["alert_id"] is not None
    assert low["alert_id"] is None
    assert edge["alert_id"] is not None  # threshold is inclusive (0.7)
    alert = client.get(f"/v1/alerts/{high['alert_id']}", headers=h).json()
    assert alert["status"] == "open"
    assert alert["transaction"]["external_id"] == "t1"


def test_threshold_read_update_and_validation(client, tenants):
    h = tenants["a"]
    assert client.get("/v1/tenant/settings", headers=h).json() == {"alert_threshold": 0.7}
    for bad in (0, 1.5):
        r = client.patch("/v1/tenant/settings", json={"alert_threshold": bad}, headers=h)
        assert r.status_code == 422
    r = client.patch("/v1/tenant/settings", json={"alert_threshold": 0.3}, headers=h)
    assert r.json() == {"alert_threshold": 0.3}


def test_new_threshold_applies_only_to_new_transactions(client, tenants):
    h = tenants["a"]
    before = score(client, h, "t1", 4000)
    client.patch("/v1/tenant/settings", json={"alert_threshold": 0.3}, headers=h)
    after = score(client, h, "t2", 4000)
    assert before["alert_id"] is None
    assert after["alert_id"] is not None and after["risk_level"] == "high"
    assert client.get("/v1/alerts", headers=h).json()["total"] == 1


def test_alerts_listed_by_risk_desc_with_pagination(client, tenants):
    h = tenants["a"]
    for i, amount in enumerate([7500, 9900, 8200, 9100]):
        score(client, h, f"t{i}", amount)
    page = client.get("/v1/alerts?limit=2&offset=0", headers=h).json()
    assert page["total"] == 4 and page["limit"] == 2
    assert [a["risk_score"] for a in page["items"]] == [0.99, 0.91]
    page2 = client.get("/v1/alerts?limit=2&offset=2", headers=h).json()
    assert [a["risk_score"] for a in page2["items"]] == [0.82, 0.75]


def test_decide_alert_and_reject_second_decision(client, tenants):
    h = tenants["a"]
    alert_id = score(client, h, "t1", 9000)["alert_id"]
    r = client.post(f"/v1/alerts/{alert_id}/decision",
                    json={"decision": "confirmed_fraud", "note": "Card reported stolen"}, headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "decided" and body["decision"] == "confirmed_fraud"
    assert body["note"] == "Card reported stolen" and body["decided_at"]
    again = client.post(f"/v1/alerts/{alert_id}/decision", json={"decision": "legitimate"},
                        headers=h)
    assert again.status_code == 409
    assert client.get("/v1/alerts?status=open", headers=h).json()["total"] == 0
    assert client.get("/v1/alerts?status=decided", headers=h).json()["total"] == 1


def test_invalid_decision_value(client, tenants):
    h = tenants["a"]
    alert_id = score(client, h, "t1", 9000)["alert_id"]
    r = client.post(f"/v1/alerts/{alert_id}/decision", json={"decision": "maybe"}, headers=h)
    assert r.status_code == 422


def test_alert_list_includes_transaction_summary(client, tenants):
    h = tenants["a"]
    score(client, h, "t1", 9000)
    item = client.get("/v1/alerts", headers=h).json()["items"][0]
    assert item["transaction"]["external_id"] == "t1"
    assert item["transaction"]["amount"] == 9000
