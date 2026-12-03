"""Sign-in for people (feature 007): setup links, password sessions and lockout.

Machines keep using API keys; people use email, password and short-lived sessions."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from sentinel.models import Analyst, AuthToken, LoginFailure, Tenant
from sentinel.models import utcnow as _utcnow
from sentinel.security import (
    burn_time,
    check_password_policy,
    generate_token,
    hash_password,
    hash_token,
    verify_password,
)

SETUP_TTL = timedelta(hours=72)
SESSION_IDLE = timedelta(minutes=60)
SESSION_MAX = timedelta(hours=12)
LOCK_WINDOW = timedelta(minutes=15)
LOCK_AFTER = 5
BAD_LOGIN = "Email or password is incorrect."
BAD_SETUP = "This setup link is not valid any more. Ask your admin for a new one."


def utcnow():
    """Indirection so tests can move the clock for this module only."""
    return _utcnow()


class AuthError(Exception):
    def __init__(self, status: int, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.retry_after = retry_after


def normalise_email(email: str) -> str:
    return email.strip().lower()


def _issue(session: Session, analyst: Analyst, kind: str, ttl: timedelta) -> str:
    token = generate_token("ss" if kind == "session" else "st")
    now = utcnow()
    session.add(AuthToken(analyst_id=analyst.id, kind=kind, token_hash=hash_token(token),
                          created_at=now, expires_at=now + ttl))
    return token


def revoke_all(session: Session, analyst_id: int, kinds: tuple[str, ...] = ("session", "setup")
               ) -> None:
    session.execute(update(AuthToken)
                    .where(AuthToken.analyst_id == analyst_id, AuthToken.kind.in_(kinds),
                           AuthToken.revoked_at.is_(None))
                    .values(revoked_at=utcnow()))


def issue_setup_token(session: Session, analyst: Analyst) -> str:
    """A new one-time link; any earlier unused link for the same analyst stops working."""
    revoke_all(session, analyst.id, ("setup",))
    return _issue(session, analyst, "setup", SETUP_TTL)


def _live(session: Session, token: str, kind: str) -> tuple[AuthToken, Analyst] | None:
    row = session.scalar(select(AuthToken).where(AuthToken.token_hash == hash_token(token),
                                                 AuthToken.kind == kind))
    if row is None or row.revoked_at is not None or row.expires_at <= utcnow():
        return None
    analyst = session.get(Analyst, row.analyst_id)
    if analyst is None or not analyst.active:
        return None
    return row, analyst


def set_password_with_token(session: Session, token: str, password: str
                            ) -> tuple[Analyst, str]:
    """Use a setup link: set the password, end other sessions, return a fresh session."""
    found = _live(session, token, "setup")
    if found is None:
        raise AuthError(400, BAD_SETUP)
    row, analyst = found
    check_password_policy(password, analyst.email)  # raises before the link is used up
    analyst.password_hash = hash_password(password)
    analyst.password_set_at = utcnow()
    revoke_all(session, analyst.id)
    row.revoked_at = utcnow()
    return analyst, _issue(session, analyst, "session", SESSION_MAX)


def _failures(session: Session, email_hash: str) -> list:
    since = utcnow() - LOCK_WINDOW
    return list(session.scalars(select(LoginFailure.created_at)
                                .where(LoginFailure.email_hash == email_hash,
                                       LoginFailure.created_at > since)
                                .order_by(LoginFailure.created_at)).all())


def login(session: Session, email: str, password: str) -> tuple[Analyst | None, str | None]:
    """Return (analyst, session token) on success, or (analyst or None, None) on failure.

    Raises AuthError(429) while the email is locked. The caller audits and commits."""
    email = normalise_email(email)
    email_hash = hash_token(email)
    recent = _failures(session, email_hash)
    if len(recent) >= LOCK_AFTER:
        unlock = recent[-LOCK_AFTER] + LOCK_WINDOW
        wait = max(1, int((unlock - utcnow()).total_seconds()))
        raise AuthError(429, "Too many failed sign-ins. Try again later.", retry_after=wait)
    analyst = session.scalar(select(Analyst).where(Analyst.email == email))
    ok = False
    if analyst is not None and analyst.active and analyst.password_hash:
        ok = verify_password(password, analyst.password_hash)
    else:
        burn_time(password)
    if not ok:
        session.add(LoginFailure(email_hash=email_hash, created_at=utcnow()))
        known = analyst if analyst is not None and analyst.active else None
        return known, None
    session.execute(delete(LoginFailure).where(LoginFailure.email_hash == email_hash))
    return analyst, _issue(session, analyst, "session", SESSION_MAX)


def analyst_by_session(session: Session, token: str) -> tuple[Analyst, Tenant] | None:
    """Resolve a session token, enforcing idle and absolute expiry, and touch it."""
    found = _live(session, token, "session")
    if found is None:
        return None
    row, analyst = found
    now = utcnow()
    if now - (row.last_used_at or row.created_at) > SESSION_IDLE:
        return None
    row.last_used_at = now
    session.commit()
    return analyst, session.get(Tenant, analyst.tenant_id)


def logout(session: Session, token: str) -> None:
    session.execute(update(AuthToken)
                    .where(AuthToken.token_hash == hash_token(token),
                           AuthToken.kind == "session", AuthToken.revoked_at.is_(None))
                    .values(revoked_at=utcnow()))


def reset_password(session: Session, analyst: Analyst) -> str:
    """Old password stops working, every session ends, a new setup link is returned."""
    analyst.password_hash = None
    analyst.password_set_at = None
    revoke_all(session, analyst.id)
    return _issue(session, analyst, "setup", SETUP_TTL)


def prune_failures(session: Session) -> None:
    """Drop failure rows older than the lock window (called on successful sign-ins)."""
    session.execute(delete(LoginFailure)
                    .where(LoginFailure.created_at <= utcnow() - LOCK_WINDOW))


def email_taken(session: Session, email: str) -> bool:
    return bool(session.scalar(select(func.count()).select_from(Analyst)
                               .where(Analyst.email == normalise_email(email))))
