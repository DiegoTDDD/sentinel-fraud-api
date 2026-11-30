"""Business workflows: tenants, scoring, alerts and decisions.

Every function that reads data takes the tenant explicitly and filters by it.
"""

from __future__ import annotations

import math
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sentinel.config import MEDIUM_RISK_FLOOR, get_settings
from sentinel.features import HISTORY_WINDOW, compute_features
from sentinel.ml import Prediction
from sentinel.models import Alert, Tenant, Transaction, utcnow
from sentinel.schemas import ScoreOut, TransactionIn
from sentinel.security import generate_api_key, hash_api_key


class Scorer(Protocol):
    version: str

    def predict(self, rows: list[dict[str, float]]) -> list[Prediction]: ...


class AlreadyDecided(Exception):
    pass


def create_tenant(session: Session, name: str,
                  threshold: float | None = None) -> tuple[Tenant, str]:
    """Create a tenant and return it with its plaintext API key (shown only once)."""
    key = generate_api_key()
    tenant = Tenant(name=name, api_key_hash=hash_api_key(key),
                    alert_threshold=threshold or get_settings().default_threshold)
    session.add(tenant)
    session.commit()
    return tenant, key


def ensure_tenant(session: Session, name: str, key: str) -> Tenant:
    """Return the tenant that owns ``key``, creating it if needed (idempotent)."""
    tenant = tenant_by_key(session, key)
    if tenant is None:
        tenant = Tenant(name=name, api_key_hash=hash_api_key(key),
                        alert_threshold=get_settings().default_threshold)
        session.add(tenant)
        session.commit()
    return tenant


def tenant_by_key(session: Session, key: str) -> Tenant | None:
    return session.scalar(select(Tenant).where(Tenant.api_key_hash == hash_api_key(key)))


def risk_level(score: float, threshold: float) -> str:
    if score >= threshold:
        return "high"
    if score >= MEDIUM_RISK_FLOOR:
        return "medium"
    return "low"


def _to_out(tx: Transaction) -> ScoreOut:
    return ScoreOut(transaction_id=tx.id, external_id=tx.external_id, risk_score=tx.risk_score,
                    risk_level=tx.risk_level, reasons=tx.reasons,
                    alert_id=tx.alert.id if tx.alert else None, model_version=tx.model_version)


def _find(session: Session, tenant: Tenant, external_id: str) -> Transaction | None:
    return session.scalar(select(Transaction).where(Transaction.tenant_id == tenant.id,
                                                    Transaction.external_id == external_id))


def _history(session: Session, tenant: Tenant, data: TransactionIn) -> list[dict]:
    rows = session.scalars(
        select(Transaction).where(
            Transaction.tenant_id == tenant.id,
            Transaction.customer_id == data.customer_id,
            Transaction.timestamp >= data.timestamp - HISTORY_WINDOW,
            Transaction.timestamp < data.timestamp,
        ).order_by(Transaction.timestamp)
    )
    return [{"amount": r.amount, "currency": r.currency, "merchant_category": r.merchant_category,
             "country": r.country, "channel": r.channel, "timestamp": r.timestamp} for r in rows]


def _json_safe(features: dict[str, float]) -> dict[str, float | None]:
    return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in features.items()}


def score_transaction(session: Session, tenant: Tenant, data: TransactionIn,
                      scorer: Scorer) -> tuple[ScoreOut, bool]:
    """Score, store and (if needed) alert. Returns (result, created)."""
    existing = _find(session, tenant, data.external_id)
    if existing:
        return _to_out(existing), False

    payload = data.model_dump()
    features = compute_features(payload, _history(session, tenant, data))
    (pred,) = scorer.predict([features])
    tx = Transaction(tenant_id=tenant.id, **payload, risk_score=pred.score,
                     risk_level=risk_level(pred.score, tenant.alert_threshold),
                     reasons=pred.reasons, features=_json_safe(features),
                     model_version=scorer.version)
    session.add(tx)
    if pred.score >= tenant.alert_threshold:
        tx.alert = Alert(tenant_id=tenant.id, risk_score=pred.score)
    try:
        session.commit()
    except IntegrityError:  # concurrent duplicate: return the stored one
        session.rollback()
        return _to_out(_find(session, tenant, data.external_id)), False
    return _to_out(tx), True


def get_transaction(session: Session, tenant: Tenant, tx_id: int) -> Transaction | None:
    return session.scalar(select(Transaction).where(Transaction.id == tx_id,
                                                    Transaction.tenant_id == tenant.id))


def list_alerts(session: Session, tenant: Tenant, status: str | None, limit: int,
                offset: int) -> tuple[list[Alert], int]:
    base = select(Alert).where(Alert.tenant_id == tenant.id)
    if status:
        base = base.where(Alert.status == status)
    total = session.scalar(select(func.count()).select_from(base.subquery()))
    items = session.scalars(base.order_by(Alert.risk_score.desc(), Alert.id)
                            .limit(limit).offset(offset)).all()
    return list(items), int(total or 0)


def get_alert(session: Session, tenant: Tenant, alert_id: int) -> Alert | None:
    return session.scalar(select(Alert).where(Alert.id == alert_id,
                                              Alert.tenant_id == tenant.id))


def decide_alert(session: Session, alert: Alert, decision: str, note: str | None) -> Alert:
    if alert.status != "open":
        raise AlreadyDecided(alert.id)
    alert.status, alert.decision, alert.note, alert.decided_at = "decided", decision, note, utcnow()
    session.commit()
    return alert


def update_threshold(session: Session, tenant: Tenant, threshold: float) -> Tenant:
    tenant.alert_threshold = threshold
    session.commit()
    return tenant

