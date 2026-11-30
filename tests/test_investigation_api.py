from conftest import make_tx

SCORE = "/v1/transactions/score"


def post(client, headers, **kw):
    r = client.post(SCORE, json=make_tx(**kw), headers=headers)
    assert r.status_code in (200, 201), r.text
    return r.json()


def takeover_alert(client, h, customer="cust-ato"):
    for i in range(3):
        post(client, h, external_id=f"{customer}-h{i}", customer_id=customer, amount=100,
             timestamp=f"2026-11-2{i + 1}T12:00:00Z")
    return post(client, h, external_id=f"{customer}-x", customer_id=customer, amount=7500,
                merchant_category="jewelry", channel="ecommerce", country="NG",
                timestamp="2026-11-29T15:00:00Z")["alert_id"]


def test_investigate_takeover_alert(client, tenants):
    h = tenants["a"]
    alert_id = takeover_alert(client, h)
    r = client.post(f"/v1/alerts/{alert_id}/investigate", headers=h)
    assert r.status_code == 200
    d = r.json()
    assert d["alert_id"] == alert_id
    assert d["typologies"] == ["account_takeover"]
    assert d["recommended_action"] == "block_card"
    assert d["priority"] == "P2"
    ids = [c["section_id"] for c in d["citations"]]
    assert "CARD-3.2" in ids and "ESC-4.1" in ids
    assert d["narrator"] == "template"
    assert any("75.0x" in e for e in d["evidence"])
    stored = client.get(f"/v1/alerts/{alert_id}/investigation", headers=h)
    assert stored.status_code == 200 and stored.json() == d


def test_reinvestigating_refreshes_single_record(client, tenants, app):
    h = tenants["a"]
    alert_id = takeover_alert(client, h)
    client.post(f"/v1/alerts/{alert_id}/investigate", headers=h)
    client.post(f"/v1/alerts/{alert_id}/investigate", headers=h)
    from sentinel.models import Investigation

    with app.state.session_factory() as s:
        assert s.query(Investigation).count() == 1


def test_card_testing_burst_end_to_end(client, tenants):
    h = tenants["a"]
    client.patch("/v1/tenant/settings", json={"alert_threshold": 0.0001}, headers=h)
    alert_id = None
    for i in range(4):
        alert_id = post(client, h, external_id=f"ct-{i}", customer_id="cust-ct", amount=9,
                        merchant_category="digital_goods", channel="ecommerce",
                        timestamp=f"2026-11-30T03:0{i}:00Z")["alert_id"]
    d = client.post(f"/v1/alerts/{alert_id}/investigate", headers=h).json()
    assert "card_testing" in d["typologies"]
    assert d["recommended_action"] == "block_card"
    assert "CARD-3.1" in [c["section_id"] for c in d["citations"]]


def test_repeat_victim_is_escalated(client, tenants):
    h = tenants["a"]
    first = takeover_alert(client, h, customer="cust-rep")
    client.post(f"/v1/alerts/{first}/decision", json={"decision": "confirmed_fraud"}, headers=h)
    second = post(client, h, external_id="rep-2", customer_id="cust-rep", amount=8000,
                  merchant_category="travel", channel="ecommerce", country="RU",
                  timestamp="2026-11-29T16:00:00Z")["alert_id"]
    d = client.post(f"/v1/alerts/{second}/investigate", headers=h).json()
    assert d["priority"] == "P1"
    assert "ESC-4.2" in [c["section_id"] for c in d["citations"]]


def test_investigation_is_tenant_scoped(client, tenants):
    alert_id = takeover_alert(client, tenants["a"])
    assert client.post(f"/v1/alerts/{alert_id}/investigate",
                       headers=tenants["b"]).status_code == 404
    assert client.get(f"/v1/alerts/{alert_id}/investigation",
                      headers=tenants["b"]).status_code == 404
    assert client.get(f"/v1/alerts/{alert_id}/investigation",
                      headers=tenants["a"]).status_code == 404  # not investigated yet


def test_policy_library_and_search(client, tenants):
    h = tenants["a"]
    docs = client.get("/v1/policies", headers=h).json()
    assert docs[0]["source"] == "default" and docs[0]["sections"] >= 12
    r = client.get("/v1/policies/search", params={"q": "customer travelling abroad"}, headers=h)
    top3 = [x["section_id"] for x in r.json()["results"][:3]]
    assert "FP-6.1" in top3
    assert client.get("/v1/policies/search", params={"q": ""}, headers=h).status_code == 422


ACME_POLICY = """# Acme gambling rules

## [ACME-1] Gambling spree limits
Any gambling spree with several gambling or digital goods transactions within hours must be held
and reported to the Acme gambling desk.
"""


def test_uploaded_policy_is_tenant_only_and_cited(client, tenants):
    a, b = tenants["a"], tenants["b"]
    up = client.post("/v1/policies", json={"title": "Acme rules", "content": ACME_POLICY},
                     headers=a)
    assert up.status_code == 201
    doc = up.json()
    assert doc["source"] == "tenant" and doc["sections"] == 1

    def ids(headers):
        r = client.get("/v1/policies/search", params={"q": "gambling desk"}, headers=headers)
        return [x["section_id"] for x in r.json()["results"]]

    assert "ACME-1" in ids(a)
    assert "ACME-1" not in ids(b)

    for headers in (a, b):
        client.patch("/v1/tenant/settings", json={"alert_threshold": 0.0001}, headers=headers)
    results = {}
    for name, headers in (("a", a), ("b", b)):
        alert_id = None
        for i, cat in enumerate(["gambling", "digital_goods", "gambling"]):
            alert_id = post(client, headers, external_id=f"sp-{name}-{i}", customer_id="cust-sp",
                            amount=250, merchant_category=cat, channel="ecommerce",
                            timestamp=f"2026-11-30T1{i}:00:00Z")["alert_id"]
        d = client.post(f"/v1/alerts/{alert_id}/investigate", headers=headers).json()
        assert d["typologies"] == ["high_risk_spree"]
        results[name] = [c["section_id"] for c in d["citations"]]
    assert "ACME-1" in results["a"]
    assert "ACME-1" not in results["b"]


def test_policy_upload_validation_and_delete(client, tenants):
    a, b = tenants["a"], tenants["b"]
    bad = client.post("/v1/policies", json={"title": "x", "content": "no headings here"},
                      headers=a)
    assert bad.status_code == 422
    doc_id = client.post("/v1/policies", json={"title": "Acme", "content": ACME_POLICY},
                         headers=a).json()["id"]
    assert client.delete(f"/v1/policies/{doc_id}", headers=b).status_code == 404
    assert client.delete(f"/v1/policies/{doc_id}", headers=a).status_code == 204
    r = client.get("/v1/policies/search", params={"q": "gambling desk"}, headers=a)
    assert "ACME-1" not in [x["section_id"] for x in r.json()["results"]]
