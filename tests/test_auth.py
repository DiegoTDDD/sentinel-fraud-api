"""Feature 007: analyst sign-in with email and password."""

from datetime import timedelta

import pytest

from sentinel import auth
from sentinel.models import utcnow
from sentinel.security import (
    PasswordRejected,
    check_password_policy,
    hash_password,
    verify_password,
)

GOOD = "correct horse battery staple"
OTHER = "another long passphrase 42"


# ---------------------------------------------------------------- passwords

def test_scrypt_hash_records_parameters_and_verifies():
    h = hash_password(GOOD)
    assert h.startswith("scrypt$16384$8$1$")
    assert GOOD not in h
    assert verify_password(GOOD, h)
    assert not verify_password(GOOD + "!", h)
    assert hash_password(GOOD) != h  # random salt


def test_verify_rejects_malformed_hashes():
    assert not verify_password(GOOD, "")
    assert not verify_password(GOOD, "md5$abc")
    assert not verify_password(GOOD, "scrypt$x$y$z$a$b")


@pytest.mark.parametrize("password, reason", [
    ("short pass", "at least 12"),
    ("x" * 129, "at most 128"),
    ("password1234", "too common"),
    ("ana.souza-2026-ok", "your email"),
])
def test_password_policy(password, reason):
    with pytest.raises(PasswordRejected, match=reason):
        check_password_policy(password, "ana.souza@acme.com")


def test_policy_accepts_a_long_passphrase():
    check_password_policy(GOOD, "ana@acme.com")


# ---------------------------------------------------------------- helpers

def invite(client, admin, name="Ana", email="Ana@Acme.com", role="analyst"):
    r = client.post("/v1/analysts", json={"name": name, "email": email, "role": role},
                    headers=admin)
    assert r.status_code == 201, r.text
    return r.json()


def setup(client, token, password=GOOD):
    return client.post("/v1/auth/setup-password", json={"token": token, "password": password})


def login(client, email="ana@acme.com", password=GOOD):
    return client.post("/v1/auth/login", json={"email": email, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def ana(client, tenants):
    created = invite(client, tenants["a"])
    assert setup(client, created["setup_token"]).status_code == 200
    return created


# ---------------------------------------------------------------- invite and setup

def test_invite_returns_setup_token_and_stores_email_lowercase(client, tenants):
    created = invite(client, tenants["a"])
    assert created["email"] == "ana@acme.com"
    assert created["setup_token"].startswith("st_")
    assert created["has_password"] is False
    listed = client.get("/v1/analysts", headers=tenants["a"]).json()
    assert listed[0]["email"] == "ana@acme.com"
    assert all("setup_token" not in a and "password_hash" not in a for a in listed)


def test_invite_without_email_still_works_key_only(client, tenants):
    r = client.post("/v1/analysts", json={"name": "Bot"}, headers=tenants["a"])
    assert r.status_code == 201
    assert r.json()["setup_token"] is None and r.json()["email"] is None


def test_email_is_unique_across_tenants(client, tenants):
    invite(client, tenants["a"])
    r = client.post("/v1/analysts", json={"name": "Copy", "email": "ANA@acme.com"},
                    headers=tenants["b"])
    assert r.status_code == 409


def test_invalid_email_is_rejected(client, tenants):
    r = client.post("/v1/analysts", json={"name": "X", "email": "not-an-email"},
                    headers=tenants["a"])
    assert r.status_code == 422


def test_setup_signs_in_and_token_is_single_use(client, tenants):
    created = invite(client, tenants["a"])
    r = setup(client, created["setup_token"])
    assert r.status_code == 200
    session = r.json()["session_token"]
    assert client.get("/v1/me", headers=bearer(session)).json()["actor"] == "Ana"
    again = setup(client, created["setup_token"], OTHER)
    assert again.status_code == 400
    assert login(client, password=OTHER).status_code == 401


def test_setup_token_expires_after_72_hours(client, tenants, monkeypatch):
    created = invite(client, tenants["a"])
    later = utcnow() + timedelta(hours=72, minutes=1)
    monkeypatch.setattr(auth, "utcnow", lambda: later)
    assert setup(client, created["setup_token"]).status_code == 400


def test_setup_enforces_password_policy(client, tenants):
    created = invite(client, tenants["a"])
    r = setup(client, created["setup_token"], "password1234")
    assert r.status_code == 422 and "common" in r.json()["detail"]
    assert setup(client, created["setup_token"]).status_code == 200  # token not burnt


# ---------------------------------------------------------------- sign in and out

def test_login_gives_a_session_with_the_analyst_role(client, ana, tenants):
    r = login(client, email="ANA@acme.com ")
    assert r.status_code == 200
    body = r.json()
    assert body["session_token"].startswith("ss_")
    assert body["idle_minutes"] == 60 and body["max_hours"] == 12
    h = bearer(body["session_token"])
    assert client.get("/v1/me", headers=h).json()["role"] == "analyst"
    assert client.patch("/v1/tenant/settings", json={"alert_threshold": 0.5},
                        headers=h).status_code == 403


def test_logout_ends_the_session(client, ana):
    token = login(client).json()["session_token"]
    assert client.post("/v1/auth/logout", headers=bearer(token)).status_code == 204
    assert client.get("/v1/me", headers=bearer(token)).status_code == 401


def test_idle_expiry(client, ana, monkeypatch):
    token = login(client).json()["session_token"]
    later = utcnow() + timedelta(minutes=61)
    monkeypatch.setattr(auth, "utcnow", lambda: later)
    assert client.get("/v1/me", headers=bearer(token)).status_code == 401


def test_activity_extends_idle_but_not_beyond_12_hours(client, ana, monkeypatch):
    token = login(client).json()["session_token"]
    start = utcnow()
    for minutes in range(50, 12 * 60, 50):
        monkeypatch.setattr(auth, "utcnow", lambda m=minutes: start + timedelta(minutes=m))
        assert client.get("/v1/me", headers=bearer(token)).status_code == 200, minutes
    monkeypatch.setattr(auth, "utcnow", lambda: start + timedelta(hours=12, minutes=1))
    assert client.get("/v1/me", headers=bearer(token)).status_code == 401


def test_garbage_bearer_and_both_credentials(client, ana, tenants):
    assert client.get("/v1/me", headers=bearer("ss_nope")).status_code == 401
    token = login(client).json()["session_token"]
    both = {**bearer(token), **tenants["a"]}
    assert client.get("/v1/me", headers=both).status_code == 400


def test_setup_token_is_not_a_session(client, tenants):
    created = invite(client, tenants["a"])
    assert client.get("/v1/me", headers=bearer(created["setup_token"])).status_code == 401


# ---------------------------------------------------------------- guessing

def test_failures_look_the_same_whatever_the_reason(client, ana, tenants):
    invite(client, tenants["a"], name="Bea", email="bea@acme.com")  # no password yet
    wrong = login(client, password=OTHER)
    unknown = login(client, email="nobody@acme.com")
    no_password = login(client, email="bea@acme.com", password=GOOD)
    assert wrong.status_code == unknown.status_code == no_password.status_code == 401
    assert wrong.json() == unknown.json() == no_password.json()


def test_five_failures_lock_the_email_for_15_minutes(client, ana, monkeypatch):
    for _ in range(5):
        assert login(client, password=OTHER).status_code == 401
    locked = login(client)
    assert locked.status_code == 429
    assert 0 < int(locked.headers["Retry-After"]) <= 15 * 60
    later = utcnow() + timedelta(minutes=16)
    monkeypatch.setattr(auth, "utcnow", lambda: later)
    assert login(client).status_code == 200


def test_unknown_emails_lock_too(client):
    for _ in range(5):
        login(client, email="ghost@acme.com")
    assert login(client, email="ghost@acme.com").status_code == 429


def test_success_clears_failures(client, ana):
    for _ in range(4):
        login(client, password=OTHER)
    assert login(client).status_code == 200
    for _ in range(4):
        login(client, password=OTHER)
    assert login(client).status_code == 200


def test_failure_records_store_no_email(app, client):
    from sentinel.models import LoginFailure

    login(client, email="ghost@acme.com")
    with app.state.session_factory() as s:
        row = s.query(LoginFailure).one()
    assert "ghost" not in row.email_hash and len(row.email_hash) == 64


# ---------------------------------------------------------------- admin control

def test_reset_password_ends_sessions_and_old_password(client, ana, tenants):
    token = login(client).json()["session_token"]
    r = client.post(f"/v1/analysts/{ana['id']}/reset-password", headers=tenants["a"])
    assert r.status_code == 200 and r.json()["setup_token"].startswith("st_")
    assert client.get("/v1/me", headers=bearer(token)).status_code == 401
    assert login(client).status_code == 401
    assert setup(client, r.json()["setup_token"], OTHER).status_code == 200
    assert login(client, password=OTHER).status_code == 200


def test_reset_needs_email_and_same_tenant(client, ana, tenants):
    assert client.post(f"/v1/analysts/{ana['id']}/reset-password",
                       headers=tenants["b"]).status_code == 404
    bot = client.post("/v1/analysts", json={"name": "Bot"}, headers=tenants["a"]).json()
    assert client.post(f"/v1/analysts/{bot['id']}/reset-password",
                       headers=tenants["a"]).status_code == 409


def test_analyst_session_cannot_manage_accounts(client, ana):
    h = bearer(login(client).json()["session_token"])
    assert client.post(f"/v1/analysts/{ana['id']}/reset-password", headers=h).status_code == 403
    assert client.post("/v1/analysts", json={"name": "X"}, headers=h).status_code == 403


def test_admin_analyst_with_session_can_invite(client, tenants):
    boss = invite(client, tenants["a"], name="Boss", email="boss@acme.com", role="admin")
    setup(client, boss["setup_token"])
    h = bearer(login(client, email="boss@acme.com").json()["session_token"])
    assert client.post("/v1/analysts", json={"name": "New", "email": "new@acme.com"},
                       headers=h).status_code == 201


def test_deactivation_ends_sessions_and_blocks_login(client, ana, tenants):
    token = login(client).json()["session_token"]
    assert client.delete(f"/v1/analysts/{ana['id']}", headers=tenants["a"]).status_code == 204
    assert client.get("/v1/me", headers=bearer(token)).status_code == 401
    assert login(client).status_code == 401


def test_audit_records_sign_in_events_without_secrets(client, ana, tenants):
    token = login(client).json()["session_token"]
    login(client, password=OTHER)
    client.post("/v1/auth/logout", headers=bearer(token))
    client.post(f"/v1/analysts/{ana['id']}/reset-password", headers=tenants["a"])
    items = client.get("/v1/audit?limit=50", headers=tenants["a"]).json()["items"]
    actions = [e["action"] for e in items]
    for action in ["auth.password_set", "auth.login", "auth.login_failed", "auth.logout",
                   "analyst.password_reset"]:
        assert action in actions, action
    text = str(items)
    for secret in [GOOD, OTHER, token, ana["setup_token"], "ana@acme.com"]:
        assert secret not in text


def test_demo_tenant_cannot_invite(monkeypatch):
    from conftest import StubBundle, fresh_db_url
    from fastapi.testclient import TestClient

    from sentinel.api import create_app

    monkeypatch.setenv("SENTINEL_DEMO_API_KEY", "demo-auth")
    with TestClient(create_app(database_url=fresh_db_url(), bundle=StubBundle())) as c:
        r = c.post("/v1/analysts", json={"name": "X", "email": "x@y.com"},
                   headers={"X-API-Key": "demo-auth"})
        assert r.status_code == 403
