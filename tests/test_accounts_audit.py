"""US1 and US2 (feature 005): analyst accounts, roles and the audit trail."""

import pytest
from conftest import StubBundle, fresh_db_url, make_tx
from fastapi.testclient import TestClient

from sentinel.api import create_app


def create_analyst(client, admin, name="Ana", role="analyst"):
    r = client.post("/v1/analysts", json={"name": name, "role": role}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()


def alert_for(client, admin, ext="t1", amount=9000):
    return client.post("/v1/transactions/score", json=make_tx(ext, amount),
                       headers=admin).json()["alert_id"]


@pytest.fixture
def team(client, tenants):
    admin = tenants["a"]
    ana = create_analyst(client, admin)
    return {"admin": admin, "analyst": {"X-API-Key": ana["api_key"]}, "ana": ana}


# ---------------------------------------------------------------- accounts

def test_key_shown_once_and_never_listed(client, team):
    assert team["ana"]["api_key"].startswith("sk_")
    listed = client.get("/v1/analysts", headers=team["admin"]).json()
    assert [a["name"] for a in listed] == ["Ana"]
    assert all("api_key" not in a and "api_key_hash" not in a for a in listed)


def test_me_reports_actor_and_role(client, team):
    assert client.get("/v1/me", headers=team["analyst"]).json() == {
        "actor": "Ana", "role": "analyst", "tenant": "Acme Bank", "demo": False}
    me = client.get("/v1/me", headers=team["admin"]).json()
    assert me["actor"] == "tenant-admin" and me["role"] == "admin"


def test_analyst_can_work_alerts(client, team):
    alert_id = alert_for(client, team["admin"])
    h = team["analyst"]
    assert client.get("/v1/alerts", headers=h).json()["total"] == 1
    assert client.post(f"/v1/alerts/{alert_id}/investigate", headers=h).status_code == 200
    r = client.post(f"/v1/alerts/{alert_id}/decision",
                    json={"decision": "confirmed_fraud", "note": "ok"}, headers=h)
    assert r.status_code == 200 and r.json()["decided_by"] == "Ana"
    assert client.get("/v1/stats", headers=h).status_code == 200
    assert client.get("/v1/policies/search", params={"q": "card"}, headers=h).status_code == 200


FORBIDDEN_FOR_ANALYST = [
    ("post", "/v1/transactions/score", {"json": make_tx("z1")}),
    ("post", "/v1/transactions/score/bulk", {"json": {"transactions": [make_tx("z2")]}}),
    ("patch", "/v1/tenant/settings", {"json": {"alert_threshold": 0.5}}),
    ("post", "/v1/policies", {"json": {"title": "x", "content": "## [X-1] x\ny"}}),
    ("delete", "/v1/policies/1", {}),
    ("post", "/v1/analysts", {"json": {"name": "Eve", "role": "admin"}}),
    ("get", "/v1/analysts", {}),
    ("delete", "/v1/analysts/1", {}),
    ("get", "/v1/audit", {}),
    ("post", "/v1/demo/seed", {"json": {"customers": 2, "days": 1}}),
]


@pytest.mark.parametrize(("method", "path", "kwargs"), FORBIDDEN_FOR_ANALYST,
                         ids=[f"{m} {p}" for m, p, _ in FORBIDDEN_FOR_ANALYST])
def test_analyst_role_is_least_privilege(client, team, method, path, kwargs):
    r = getattr(client, method)(path, headers=team["analyst"], **kwargs)
    assert r.status_code == 403, (method, path, r.text)


def test_admin_analyst_can_manage(client, team):
    boss = create_analyst(client, team["admin"], name="Bea", role="admin")
    h = {"X-API-Key": boss["api_key"]}
    assert client.patch("/v1/tenant/settings", json={"alert_threshold": 0.6},
                        headers=h).status_code == 200
    assert client.get("/v1/audit", headers=h).status_code == 200


def test_deactivated_key_is_rejected_immediately(client, team):
    r = client.delete(f"/v1/analysts/{team['ana']['id']}", headers=team["admin"])
    assert r.status_code == 204
    assert client.get("/v1/alerts", headers=team["analyst"]).status_code == 401
    listed = client.get("/v1/analysts", headers=team["admin"]).json()
    assert listed[0]["active"] is False


def test_analysts_are_tenant_scoped(client, tenants, team):
    alert_b = alert_for(client, tenants["b"], "b1")
    h = team["analyst"]
    assert client.get(f"/v1/alerts/{alert_b}", headers=h).status_code == 404
    assert client.post(f"/v1/alerts/{alert_b}/decision", json={"decision": "legitimate"},
                       headers=h).status_code == 404
    assert client.delete(f"/v1/analysts/{team['ana']['id']}",
                         headers=tenants["b"]).status_code == 404


def test_account_validation(client, tenants):
    h = tenants["a"]
    assert client.post("/v1/analysts", json={"name": "", "role": "analyst"},
                       headers=h).status_code == 422
    assert client.post("/v1/analysts", json={"name": "X", "role": "root"},
                       headers=h).status_code == 422


def test_demo_cannot_create_accounts(monkeypatch):
    monkeypatch.setenv("SENTINEL_DEMO_API_KEY", "demo-acc")
    with TestClient(create_app(database_url=fresh_db_url(), bundle=StubBundle())) as c:
        r = c.post("/v1/analysts", json={"name": "Mallory", "role": "admin"},
                   headers={"X-API-Key": "demo-acc"})
        assert r.status_code == 403
        assert c.get("/v1/me", headers={"X-API-Key": "demo-acc"}).json()["demo"] is True


# ------------------------------------------------------------------- audit

def actions(client, admin):
    return [(e["actor"], e["action"]) for e in client.get("/v1/audit?limit=100",
                                                          headers=admin).json()["items"]]


def test_every_change_is_audited_with_its_actor(client, team, monkeypatch):
    admin, h = team["admin"], team["analyst"]
    alert_id = alert_for(client, admin)
    client.post(f"/v1/alerts/{alert_id}/investigate", headers=h)
    client.post(f"/v1/alerts/{alert_id}/decision",
                json={"decision": "legitimate", "note": "n" * 500}, headers=h)
    client.patch("/v1/tenant/settings", json={"alert_threshold": 0.65}, headers=admin)
    doc = client.post("/v1/policies", json={"title": "Acme", "content": "## [A-1] a\nb"},
                      headers=admin).json()
    client.delete(f"/v1/policies/{doc['id']}", headers=admin)
    monkeypatch.setenv("SENTINEL_ALLOW_SAMPLE_DATA", "true")
    client.post("/v1/demo/seed", json={"customers": 2, "days": 1}, headers=admin)
    client.delete(f"/v1/analysts/{team['ana']['id']}", headers=admin)

    got = actions(client, admin)
    for expected in [("tenant-admin", "analyst.created"), ("Ana", "alert.investigated"),
                     ("Ana", "alert.decided"), ("tenant-admin", "settings.updated"),
                     ("tenant-admin", "policy.added"), ("tenant-admin", "policy.deleted"),
                     ("tenant-admin", "sample_data.loaded"),
                     ("tenant-admin", "analyst.deactivated")]:
        assert expected in got, expected
    assert got[0] == ("tenant-admin", "analyst.deactivated")  # newest first


def test_audit_details_hold_no_secrets_and_short_notes(client, team):
    alert_id = alert_for(client, team["admin"])
    client.post(f"/v1/alerts/{alert_id}/decision",
                json={"decision": "legitimate", "note": "x" * 900}, headers=team["analyst"])
    items = client.get("/v1/audit?limit=100", headers=team["admin"]).json()["items"]
    text = str(items)
    assert team["ana"]["api_key"] not in text and "sk_" not in text
    decided = next(e for e in items if e["action"] == "alert.decided")
    assert decided["details"]["decision"] == "legitimate"
    assert len(decided["details"]["note"]) <= 200
    changed = next(e for e in items if e["action"] == "analyst.created")
    assert changed["details"] == {"name": "Ana", "role": "analyst", "password_sign_in": False}


def test_audit_trail_is_append_only_over_http(client, team):
    admin = team["admin"]
    for method in ("put", "patch", "delete"):
        assert getattr(client, method)("/v1/audit", headers=admin).status_code == 405
        assert getattr(client, method)("/v1/audit/1", headers=admin).status_code in (404, 405)


def test_audit_is_tenant_scoped(client, tenants, team):
    assert client.get("/v1/audit", headers=tenants["b"]).json()["total"] == 0
