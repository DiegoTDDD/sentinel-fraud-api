"""Business workflows: tenants, scoring, alerts and decisions.

Every function that reads data takes the tenant explicitly and filters by it.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import timedelta, timezone
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sentinel import auth
from sentinel.config import MEDIUM_RISK_FLOOR, get_settings
from sentinel.features import HISTORY_WINDOW, compute_features
from sentinel.investigator import Evidence, Narrator, analyze
from sentinel.ml import Prediction
from sentinel.models import (
    Alert,
    Analyst,
    AuditEvent,
    Investigation,
    PolicyDocument,
    PolicySection,
    Tenant,
    Transaction,
    utcnow,
)
from sentinel.retrieval import BM25Index, Section, load_default_pack, split_sections
from sentinel.schemas import ScoreOut, TransactionIn
from sentinel.security import generate_api_key, hash_api_key


class Scorer(Protocol):
    version: str

    def predict(self, rows: list[dict[str, float]]) -> list[Prediction]: ...


class AlreadyDecided(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    """Who is calling: the tenant key (admin) or a named analyst account."""

    tenant: Tenant
    actor: str
    role: str  # "admin" or "analyst"
    analyst_id: int | None = None


TENANT_ADMIN = "tenant-admin"
NOTE_PREVIEW = 200


def principal_by_key(session: Session, key: str) -> Principal | None:
    key_hash = hash_api_key(key)
    tenant = session.scalar(select(Tenant).where(Tenant.api_key_hash == key_hash))
    if tenant is not None:
        return Principal(tenant, TENANT_ADMIN, "admin")
    analyst = session.scalar(select(Analyst).where(Analyst.api_key_hash == key_hash,
                                                   Analyst.active.is_(True)))
    if analyst is not None:
        return Principal(session.get(Tenant, analyst.tenant_id), analyst.name, analyst.role,
                         analyst.id)
    return None


def audit(session: Session, by: Principal | None, action: str, target_type: str | None = None,
          target_id: int | None = None, details: dict | None = None) -> None:
    """Stage an audit event; it is committed together with the change it describes."""
    if by is None:
        return
    session.add(AuditEvent(tenant_id=by.tenant.id, actor=by.actor, role=by.role, action=action,
                           target_type=target_type, target_id=target_id,
                           details=details or {}))


DEFAULT_PACK = load_default_pack()
REPEAT_VICTIM_WINDOW = timedelta(days=90)  # policies ESC-4.1 and ESC-4.2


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
    features = compute_features(payload, _history(session, tenant, data),
                                local_hour=data.local_hour)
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


def decide_alert(session: Session, alert: Alert, decision: str, note: str | None,
                 by: Principal | None = None) -> Alert:
    if alert.status != "open":
        raise AlreadyDecided(alert.id)
    alert.status, alert.decision, alert.note, alert.decided_at = "decided", decision, note, utcnow()
    alert.decided_by = by.actor if by else None
    audit(session, by, "alert.decided", "alert", alert.id,
          details={"decision": decision, "note": note[:NOTE_PREVIEW] if note else None})
    session.commit()
    return alert


def update_threshold(session: Session, tenant: Tenant, threshold: float,
                     by: Principal | None = None) -> Tenant:
    audit(session, by, "settings.updated", "tenant", tenant.id,
          details={"alert_threshold": {"from": tenant.alert_threshold, "to": threshold}})
    tenant.alert_threshold = threshold
    session.commit()
    return tenant



# ------------------------------------------------------------ investigations

def _tx_dict(t: Transaction) -> dict:
    return {"amount": t.amount, "currency": t.currency, "merchant_category": t.merchant_category,
            "channel": t.channel, "country": t.country, "timestamp": t.timestamp}


def gather_evidence(session: Session, tenant: Tenant, alert: Alert) -> Evidence:
    tx = alert.transaction
    customer_txs = session.scalars(
        select(Transaction).where(
            Transaction.tenant_id == tenant.id,
            Transaction.customer_id == tx.customer_id,
            Transaction.timestamp >= tx.timestamp - HISTORY_WINDOW,
            Transaction.timestamp < tx.timestamp,
        ).order_by(Transaction.timestamp)
    ).all()
    day_start = tx.timestamp - timedelta(hours=24)
    recent = [_tx_dict(t) for t in customer_txs if t.timestamp >= day_start]
    countries = Counter(t.country for t in customer_txs)
    prior = session.scalar(
        select(func.count()).select_from(Alert).join(Transaction).where(
            Alert.tenant_id == tenant.id, Alert.id != alert.id,
            Alert.decision == "confirmed_fraud", Transaction.customer_id == tx.customer_id,
            Transaction.timestamp >= tx.timestamp - REPEAT_VICTIM_WINDOW,
            Transaction.timestamp <= tx.timestamp)
    )
    features = {k: (float("nan") if v is None else v) for k, v in tx.features.items()}
    return Evidence(alert_id=alert.id, score=tx.risk_score, threshold=tenant.alert_threshold,
                    tx=_tx_dict(tx), features=features, reasons=list(tx.reasons),
                    recent_24h=recent,
                    usual_country=countries.most_common(1)[0][0] if countries else None,
                    prior_confirmed_fraud=int(prior or 0))


def tenant_sections(session: Session, tenant: Tenant) -> list[Section]:
    own = session.scalars(select(PolicySection).where(PolicySection.tenant_id == tenant.id)
                          .order_by(PolicySection.id)).all()
    return [*DEFAULT_PACK, *(Section(s.section_id, s.title, s.text, s.document_id) for s in own)]


def investigate_alert(session: Session, tenant: Tenant, alert: Alert,
                      narrator: Narrator, by: Principal | None = None) -> Investigation:
    dossier = analyze(gather_evidence(session, tenant, alert), tenant_sections(session, tenant),
                      narrator)
    record = session.scalar(select(Investigation).where(Investigation.alert_id == alert.id))
    if record is None:
        record = Investigation(tenant_id=tenant.id, alert_id=alert.id)
        session.add(record)
    record.typologies = dossier.typologies
    record.recommended_action = dossier.recommended_action
    record.priority = dossier.priority
    record.evidence = dossier.evidence
    record.citations = [asdict(c) for c in dossier.citations]
    record.narrative = dossier.narrative
    record.narrator = dossier.narrator
    record.created_at = utcnow()
    audit(session, by, "alert.investigated", "alert", alert.id,
          details={"recommended_action": dossier.recommended_action,
                   "priority": dossier.priority, "narrator": dossier.narrator})
    session.commit()
    return record


def get_investigation(session: Session, tenant: Tenant, alert_id: int) -> Investigation | None:
    return session.scalar(select(Investigation).where(Investigation.alert_id == alert_id,
                                                      Investigation.tenant_id == tenant.id))


# ------------------------------------------------------------------ policies

class NoSections(ValueError):
    pass


def add_policy(session: Session, tenant: Tenant, title: str, content: str,
               by: Principal | None = None) -> PolicyDocument:
    doc = PolicyDocument(tenant_id=tenant.id, title=title, content=content)
    session.add(doc)
    session.flush()
    sections = split_sections(content, fallback_prefix=f"DOC{doc.id}", document_id=doc.id)
    if not sections:
        session.rollback()
        raise NoSections("content must contain at least one '## ' heading")
    taken = {s.section_id for s in tenant_sections(session, tenant)}
    for s in sections:
        sid = s.section_id if s.section_id not in taken else f"DOC{doc.id}-{s.section_id}"
        taken.add(sid)
        doc.sections.append(PolicySection(tenant_id=tenant.id, section_id=sid, title=s.title,
                                          text=s.text))
    audit(session, by, "policy.added", "policy", doc.id,
          details={"title": title, "sections": len(doc.sections)})
    session.commit()
    return doc


def list_policies(session: Session, tenant: Tenant) -> list[PolicyDocument]:
    return list(session.scalars(select(PolicyDocument).where(PolicyDocument.tenant_id == tenant.id)
                                .order_by(PolicyDocument.id)).all())


def delete_policy(session: Session, tenant: Tenant, doc_id: int,
                  by: Principal | None = None) -> bool:
    doc = session.scalar(select(PolicyDocument).where(PolicyDocument.id == doc_id,
                                                      PolicyDocument.tenant_id == tenant.id))
    if doc is None:
        return False
    audit(session, by, "policy.deleted", "policy", doc.id, details={"title": doc.title})
    session.delete(doc)
    session.commit()
    return True


def search_policies(session: Session, tenant: Tenant, query: str,
                    limit: int) -> list[tuple[Section, float]]:
    return BM25Index(tenant_sections(session, tenant)).search(query, k=limit)


# --------------------------------------------------------------- dashboard

SEED_TX_LIMIT = 5000


class SeedLimitReached(Exception):
    pass


def stats(session: Session, tenant: Tenant) -> dict:
    scores = session.scalars(select(Transaction.risk_score)
                             .where(Transaction.tenant_id == tenant.id)).all()
    histogram = [0] * 10
    for s in scores:
        histogram[min(int(s * 10), 9)] += 1
    alerts = dict(session.execute(
        select(Alert.status, func.count()).where(Alert.tenant_id == tenant.id)
        .group_by(Alert.status)).all())
    decisions = dict(session.execute(
        select(Alert.decision, func.count()).where(Alert.tenant_id == tenant.id,
                                                   Alert.decision.is_not(None))
        .group_by(Alert.decision)).all())
    return {
        "transactions": len(scores),
        "alerts": {"open": alerts.get("open", 0), "decided": alerts.get("decided", 0)},
        "decisions": {"confirmed_fraud": decisions.get("confirmed_fraud", 0),
                      "legitimate": decisions.get("legitimate", 0)},
        "mean_score": round(sum(scores) / len(scores), 4) if scores else None,
        "threshold": tenant.alert_threshold,
        "score_histogram": histogram,
    }


def seed_demo(session: Session, tenant: Tenant, scorer: Scorer, customers: int, days: int,
              seed: int, by: Principal | None = None) -> dict:
    """Generate synthetic activity ending now and score it in time order."""
    from sentinel.synthetic import START, generate_transactions

    existing = session.scalar(select(func.count()).select_from(Transaction)
                              .where(Transaction.tenant_id == tenant.id)) or 0
    if existing >= SEED_TX_LIMIT:
        raise SeedLimitReached(existing)
    df = generate_transactions(n_customers=customers, days=days, seed=seed)
    # The generator works in local time; sample data is set in Brasilia time (UTC-3)
    # and sent with its offset, like a real client would.
    brasilia = timezone(timedelta(hours=-3))
    now_local = (utcnow() - timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
    shift = now_local - (START + timedelta(days=days))
    alerts = 0
    for row in df.to_dict("records"):
        data = TransactionIn(
            external_id=f"seed{seed}-{row['external_id'].rsplit('-', 1)[-1]}",
            customer_id=f"s{seed}-{row['customer_id']}", amount=float(row["amount"]),
            currency=row["currency"], merchant_category=row["merchant_category"],
            channel=row["channel"], country=row["country"],
            timestamp=(row["timestamp"].to_pydatetime() + shift).replace(tzinfo=brasilia))
        result, _ = score_transaction(session, tenant, data, scorer)
        alerts += result.alert_id is not None
    audit(session, by, "sample_data.loaded", "tenant", tenant.id,
          details={"seed": seed, "transactions": len(df), "alerts": alerts})
    session.commit()
    return {"seed": seed, "transactions": len(df), "alerts": alerts}


# ----------------------------------------------------------------- accounts

class EmailTaken(Exception):
    pass


def create_analyst(session: Session, tenant: Tenant, name: str, role: str,
                   by: Principal | None = None, email: str | None = None
                   ) -> tuple[Analyst, str, str | None]:
    """Create an account; returns (analyst, API key, setup token or None). Secrets shown once."""
    if email is not None:
        email = auth.normalise_email(email)
        if auth.email_taken(session, email):
            raise EmailTaken
    key = generate_api_key()
    analyst = Analyst(tenant_id=tenant.id, name=name, role=role, api_key_hash=hash_api_key(key),
                      email=email)
    session.add(analyst)
    session.flush()
    setup_token = auth.issue_setup_token(session, analyst) if email else None
    audit(session, by, "analyst.created", "analyst", analyst.id,
          details={"name": name, "role": role, "password_sign_in": email is not None})
    session.commit()
    return analyst, key, setup_token


def reset_password(session: Session, tenant: Tenant, analyst_id: int,
                   by: Principal | None = None) -> str | None:
    """New setup link for an analyst of this tenant; None when not found."""
    analyst = session.scalar(select(Analyst).where(Analyst.id == analyst_id,
                                                   Analyst.tenant_id == tenant.id,
                                                   Analyst.active.is_(True)))
    if analyst is None:
        return None
    if analyst.email is None:
        raise ValueError("This account signs in with a key only; it has no email.")
    token = auth.reset_password(session, analyst)
    audit(session, by, "analyst.password_reset", "analyst", analyst.id,
          details={"name": analyst.name})
    session.commit()
    return token


def principal_for(analyst: Analyst, tenant: Tenant) -> Principal:
    return Principal(tenant, analyst.name, analyst.role, analyst.id)


def list_analysts(session: Session, tenant: Tenant) -> list[Analyst]:
    return list(session.scalars(select(Analyst).where(Analyst.tenant_id == tenant.id)
                                .order_by(Analyst.id)).all())


def deactivate_analyst(session: Session, tenant: Tenant, analyst_id: int,
                       by: Principal | None = None) -> bool:
    analyst = session.scalar(select(Analyst).where(Analyst.id == analyst_id,
                                                   Analyst.tenant_id == tenant.id))
    if analyst is None:
        return False
    if analyst.active:
        analyst.active = False
        auth.revoke_all(session, analyst.id)
        audit(session, by, "analyst.deactivated", "analyst", analyst.id,
              details={"name": analyst.name})
        session.commit()
    return True


def list_audit(session: Session, tenant: Tenant, limit: int,
               offset: int) -> tuple[list[AuditEvent], int]:
    base = select(AuditEvent).where(AuditEvent.tenant_id == tenant.id)
    total = session.scalar(select(func.count()).select_from(base.subquery()))
    items = session.scalars(base.order_by(AuditEvent.id.desc()).limit(limit).offset(offset)).all()
    return list(items), int(total or 0)
