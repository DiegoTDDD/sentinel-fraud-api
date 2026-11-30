"""Alert investigation: evidence, typologies, recommendation, citations, narrative.

The recommendation is deterministic (Constitution VI). A language model, when
configured, only writes the narrative, and its citations are validated against
the sections retrieved for the case.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from sentinel.features import to_brl
from sentinel.retrieval import BM25Index, Section

ONLINE_TESTING_CATEGORIES = {"digital_goods", "electronics"}
HIGH_RISK_CATEGORIES = {"gambling", "digital_goods"}
SMALL_AMOUNT_BRL = 150.0
SPREE_TOTAL_BRL = 300.0
MAX_CITATIONS = 5
CITATION = re.compile(r"\[([A-Z0-9][A-Z0-9.\-]+)\]")

TYPOLOGY_INFO = {
    # name: (label, action, primary section, retrieval keywords)
    "card_testing": ("card testing", "block_card", "CARD-3.1",
                     "card testing burst small online charges digital goods electronics"),
    "account_takeover": ("account takeover", "block_card", "CARD-3.2",
                         "account takeover large purchase new category different country"),
    "high_risk_spree": ("high-risk merchant spree", "hold_and_verify", "CARD-3.3",
                        "spree gambling digital goods several transactions hours"),
    "foreign_new_category": ("cross-border purchase in a new category", "hold_and_verify",
                             "CARD-3.5", "purchase abroad new category travel notice"),
    "night_ecommerce": ("night-time card-not-present activity", "manual_review", "CARD-3.4",
                        "night card not present"),
}
ACTION_SEVERITY = {"block_card": 3, "hold_and_verify": 2, "manual_review": 1, "release": 0}
ACTION_TEXT = {
    "block_card": "block the card and contact the customer",
    "hold_and_verify": "hold further transactions and verify with the customer",
    "manual_review": "review the customer's recent activity manually",
    "release": "release the transaction and record it as legitimate",
}


@dataclass
class Evidence:
    alert_id: int
    score: float
    threshold: float
    tx: dict
    features: dict
    reasons: list[str]
    recent_24h: list[dict]  # the customer's earlier transactions in the 24 h before this one
    usual_country: str | None
    prior_confirmed_fraud: int


@dataclass(frozen=True)
class Citation:
    section_id: str
    title: str
    excerpt: str
    score: float


@dataclass
class Dossier:
    typologies: list[str]
    recommended_action: str
    priority: str
    evidence: list[str]
    citations: list[Citation]
    narrative: str
    narrator: str
    notes: list[str] = field(default_factory=list)


class Narrator(Protocol):
    name: str

    def write(self, ev: Evidence, dossier: Dossier) -> tuple[str, str]:
        """Return (narrative, narrator name actually used)."""


# ---------------------------------------------------------------- typologies

def _brl(t: dict) -> float:
    return to_brl(t["amount"], t["currency"])


def _flag(ev: Evidence, name: str) -> bool:
    return bool(ev.features.get(name) or 0)


def detect_typologies(ev: Evidence) -> list[str]:
    window = [*ev.recent_24h, ev.tx]
    online = ev.tx["channel"] == "ecommerce"
    found: list[str] = []

    small_online = [t for t in window if t["channel"] == "ecommerce"
                    and t["merchant_category"] in ONLINE_TESTING_CATEGORIES
                    and _brl(t) <= SMALL_AMOUNT_BRL]
    if online and len(small_online) >= 3:
        found.append("card_testing")

    ratio = ev.features.get("amount_to_customer_avg")
    if (online and ratio is not None and ratio == ratio and ratio >= 5
            and _flag(ev, "is_new_merchant_category")):
        found.append("account_takeover")

    risky = [t for t in window if t["merchant_category"] in HIGH_RISK_CATEGORIES]
    if ("card_testing" not in found and ev.tx["merchant_category"] in HIGH_RISK_CATEGORIES
            and len(risky) >= 3 and sum(_brl(t) for t in risky) >= SPREE_TOTAL_BRL):
        found.append("high_risk_spree")

    if (_flag(ev, "is_foreign_country") and _flag(ev, "is_new_merchant_category")
            and "account_takeover" not in found):
        found.append("foreign_new_category")

    if online and _flag(ev, "is_night"):  # local-time feature, not the stored UTC hour
        found.append("night_ecommerce")
    return found


def recommend(typologies: list[str], score: float, prior_confirmed: int,
              threshold: float) -> tuple[str, str]:
    if typologies:
        action = max((TYPOLOGY_INFO[t][1] for t in typologies), key=ACTION_SEVERITY.__getitem__)
    else:
        action = "manual_review" if score >= 0.4 else "release"
    priority = "P1" if score >= 0.9 else "P2" if score >= threshold else "P3"
    if prior_confirmed:  # confirmed fraud in the last 90 days (ESC-4.1, ESC-4.2)
        priority = "P1"
    return action, priority


# ------------------------------------------------------------------ evidence

def evidence_lines(ev: Evidence) -> list[str]:
    tx, f = ev.tx, ev.features
    lines = [f"Risk score {ev.score:.3f} against an alert threshold of {ev.threshold:.2f}"]
    category = tx["merchant_category"].replace("_", " ")
    lines.append(f"{tx['amount']:,.2f} {tx['currency']}, {category} merchant, {tx['channel']}, "
                 f"{tx['country']}, {tx['timestamp']:%H:%M} UTC")
    if ev.recent_24h:
        online = sum(1 for t in ev.recent_24h if t["channel"] == "ecommerce")
        lines.append(f"{len(ev.recent_24h)} earlier transactions in the previous 24 hours "
                     f"({online} card-not-present)")
    ratio = f.get("amount_to_customer_avg")
    if ratio is not None and ratio == ratio and ratio >= 2:
        lines.append(f"Amount is {ratio:.1f}x the customer's 30-day average")
    if f.get("is_foreign_country") and ev.usual_country:
        lines.append(f"Country {tx['country']} differs from the customer's usual country "
                     f"{ev.usual_country}")
    if f.get("is_new_merchant_category"):
        lines.append(f"First purchase in the {tx['merchant_category']} category")
    if ev.prior_confirmed_fraud:
        lines.append(f"Customer has {ev.prior_confirmed_fraud} alert(s) previously confirmed "
                     "as fraud in the last 90 days")
    lines.extend(f"Model signal: {r}" for r in ev.reasons if r != "No unusual patterns detected")
    return lines


# ----------------------------------------------------------------- citations

def _excerpt(text: str, limit: int = 280) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3].rsplit(" ", 1)[0] + "..."


def select_citations(sections: list[Section], ev: Evidence, typologies: list[str],
                     action: str) -> list[Citation]:
    index = BM25Index(sections)
    query = " ".join([*(TYPOLOGY_INFO[t][3] for t in typologies), *ev.reasons])
    ranked = index.search(query, k=len(sections))
    score_of = {s.section_id: sc for s, sc in ranked}
    by_id = {s.section_id: s for s in sections}

    wanted = [TYPOLOGY_INFO[t][2] for t in typologies]
    if not typologies:
        wanted.append("ESC-4.3" if action == "manual_review" else "FP-6.1")
    if ev.prior_confirmed_fraud:
        wanted.append("ESC-4.2")
    wanted.append("ESC-4.1")

    chosen: list[str] = []
    for sid in [*wanted, *(s.section_id for s, _ in ranked)]:
        if sid in by_id and sid not in chosen:
            chosen.append(sid)
        if len(chosen) == MAX_CITATIONS:
            break
    return [Citation(sid, by_id[sid].title, _excerpt(by_id[sid].text), score_of.get(sid, 0.0))
            for sid in chosen]


# ----------------------------------------------------------------- narrators

class TemplateNarrator:
    name = "template"

    def write(self, ev: Evidence, dossier: Dossier) -> tuple[str, str]:
        cited = {c.section_id for c in dossier.citations}
        parts = [f"Alert {ev.alert_id} scored {ev.score:.3f}."]
        for t in dossier.typologies:
            label, _, sid, _ = TYPOLOGY_INFO[t]
            ref = f" [{sid}]" if sid in cited else ""
            parts.append(f"The activity matches {label}{ref}.")
        if not dossier.typologies:
            ref = next((f" [{s}]" for s in ("ESC-4.3", "FP-6.1") if s in cited), "")
            parts.append(f"No known fraud typology matches this transaction{ref}.")
        if ev.prior_confirmed_fraud and "ESC-4.2" in cited:
            parts.append("The customer was a confirmed fraud victim before, so the priority "
                         "is escalated [ESC-4.2].")
        action_ref = next((f" [{TYPOLOGY_INFO[t][2]}]" for t in dossier.typologies
                           if TYPOLOGY_INFO[t][1] == dossier.recommended_action
                           and TYPOLOGY_INFO[t][2] in cited), "")
        parts.append(f"Recommended action: {ACTION_TEXT[dossier.recommended_action]}"
                     f"{action_ref}.")
        esc = " [ESC-4.1]" if "ESC-4.1" in cited else ""
        parts.append(f"Priority {dossier.priority}{esc}.")
        return " ".join(parts), self.name


# --------------------------------------------------------------------- run

def analyze(ev: Evidence, sections: list[Section], narrator: Narrator) -> Dossier:
    typologies = detect_typologies(ev)
    action, priority = recommend(typologies, ev.score, ev.prior_confirmed_fraud, ev.threshold)
    dossier = Dossier(typologies=typologies, recommended_action=action, priority=priority,
                      evidence=evidence_lines(ev),
                      citations=select_citations(sections, ev, typologies, action),
                      narrative="", narrator="")
    dossier.narrative, dossier.narrator = narrator.write(ev, dossier)
    return dossier


def cited_ids(text: str) -> set[str]:
    return set(CITATION.findall(text))


__all__ = ["Citation", "Dossier", "Evidence", "TemplateNarrator", "analyze", "cited_ids",
           "datetime", "detect_typologies", "recommend"]
