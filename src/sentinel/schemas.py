"""Request and response models for the public API (v1)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from sentinel.config import CHANNELS, MERCHANT_CATEGORIES, SUPPORTED_CURRENCIES

EMAIL_PATTERN = r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$"

class TransactionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    external_id: str = Field(min_length=1, max_length=64)
    customer_id: str = Field(min_length=1, max_length=64)
    amount: float = Field(gt=0, le=10_000_000)
    currency: str
    merchant_category: str
    channel: str
    country: str = Field(min_length=2, max_length=2)
    timestamp: datetime
    # Hour of day in the offset the client sent (local time). Derived, never read from input.
    local_hour: int | None = Field(default=None, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def _capture_local_hour(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            data.pop("local_hour", None)
            ts = data.get("timestamp")
            try:
                parsed = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts))
                data["local_hour"] = parsed.hour
            except (TypeError, ValueError):
                pass  # the timestamp field validator reports the error
        return data

    @field_validator("currency")
    @classmethod
    def _currency(cls, v: str) -> str:
        v = v.upper()
        if v not in SUPPORTED_CURRENCIES:
            raise ValueError(f"unsupported currency; use one of {', '.join(SUPPORTED_CURRENCIES)}")
        return v

    @field_validator("merchant_category")
    @classmethod
    def _category(cls, v: str) -> str:
        v = v.lower()
        if v not in MERCHANT_CATEGORIES:
            options = ", ".join(MERCHANT_CATEGORIES)
            raise ValueError(f"unknown merchant_category; use one of {options}")
        return v

    @field_validator("channel")
    @classmethod
    def _channel(cls, v: str) -> str:
        v = v.lower()
        if v not in CHANNELS:
            raise ValueError(f"unknown channel; use one of {', '.join(CHANNELS)}")
        return v

    @field_validator("country")
    @classmethod
    def _country(cls, v: str) -> str:
        if not v.isalpha():
            raise ValueError("country must be an ISO 3166-1 alpha-2 code")
        return v.upper()

    @field_validator("timestamp")
    @classmethod
    def _timestamp(cls, v: datetime) -> datetime:
        if v.tzinfo is not None:
            v = v.astimezone(UTC).replace(tzinfo=None)
        return v


class BulkIn(BaseModel):
    transactions: list[TransactionIn] = Field(min_length=1, max_length=500)


class ScoreOut(BaseModel):
    transaction_id: int
    external_id: str
    risk_score: float
    risk_level: Literal["low", "medium", "high"]
    reasons: list[str]
    alert_id: int | None
    model_version: str


class BulkOut(BaseModel):
    results: list[ScoreOut]


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_id: str
    customer_id: str
    amount: float
    currency: str
    merchant_category: str
    channel: str
    country: str
    timestamp: datetime
    risk_score: float
    risk_level: str
    reasons: list[str]
    model_version: str


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transaction_id: int
    risk_score: float
    status: str
    decision: str | None
    note: str | None
    created_at: datetime
    decided_at: datetime | None
    decided_by: str | None = None


class AlertDetailOut(AlertOut):
    transaction: TransactionOut


class AlertPage(BaseModel):
    items: list[AlertDetailOut]
    total: int
    limit: int
    offset: int


class DecisionIn(BaseModel):
    decision: Literal["confirmed_fraud", "legitimate"]
    note: str | None = Field(default=None, max_length=1000)


class TenantSettings(BaseModel):
    alert_threshold: float = Field(gt=0, le=1)


class CitationOut(BaseModel):
    section_id: str
    title: str
    excerpt: str
    score: float


class InvestigationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alert_id: int
    typologies: list[str]
    recommended_action: Literal["block_card", "hold_and_verify", "manual_review", "release"]
    priority: Literal["P1", "P2", "P3"]
    evidence: list[str]
    citations: list[CitationOut]
    narrative: str
    narrator: str
    created_at: datetime


class PolicyIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=200_000)


class PolicySectionOut(BaseModel):
    section_id: str
    title: str
    text: str
    source: Literal["default", "tenant"]
    document_id: int | None


class PolicyDocumentOut(BaseModel):
    id: int | None
    title: str
    source: Literal["default", "tenant"]
    sections: int
    created_at: datetime | None


class PolicySearchHit(BaseModel):
    section_id: str
    title: str
    excerpt: str
    score: float
    source: Literal["default", "tenant"]
    document_id: int | None


class PolicySearchOut(BaseModel):
    query: str
    results: list[PolicySearchHit]


class SeedIn(BaseModel):
    customers: int = Field(default=40, ge=1, le=80)
    days: int = Field(default=14, ge=1, le=21)


class SeedOut(BaseModel):
    seed: int
    transactions: int
    alerts: int


class StatsOut(BaseModel):
    transactions: int
    alerts: dict[str, int]
    decisions: dict[str, int]
    mean_score: float | None
    threshold: float
    score_histogram: list[int]


class AnalystIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    role: Literal["analyst", "admin"] = "analyst"
    email: str | None = Field(default=None, max_length=254, pattern=EMAIL_PATTERN,
                              description="Lets the analyst sign in with a password; "
                                          "a one-time setup link is returned.")


class AnalystOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    role: str
    active: bool
    created_at: datetime
    email: str | None = None
    has_password: bool = False


class AnalystCreated(AnalystOut):
    api_key: str
    setup_token: str | None = Field(
        default=None, description="One-time, 72 hours. Open /app/#/setup/<token> to choose "
                                  "a password. Shown only once.")


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class SetupPasswordIn(BaseModel):
    token: str = Field(min_length=10, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class SessionOut(BaseModel):
    session_token: str
    actor: str
    role: str
    tenant: str
    idle_minutes: int
    max_hours: int


class SetupTokenOut(BaseModel):
    setup_token: str


class MeOut(BaseModel):
    actor: str
    role: str
    tenant: str
    demo: bool


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor: str
    role: str
    action: str
    target_type: str | None
    target_id: int | None
    details: dict
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int
    limit: int
    offset: int
