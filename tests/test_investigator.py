from datetime import datetime, timedelta

import pytest

from sentinel.investigator import (
    Evidence,
    TemplateNarrator,
    analyze,
    detect_typologies,
    recommend,
)
from sentinel.retrieval import load_default_pack

T = datetime(2026, 11, 30, 14, 10)
NIGHT = datetime(2026, 11, 30, 3, 10)
SECTIONS = load_default_pack()


def tx(amount=100.0, category="grocery", channel="pos", country="BR", minutes=0, currency="BRL",
       night=False):
    base = NIGHT if night else T
    return {"amount": amount, "currency": currency, "merchant_category": category,
            "channel": channel, "country": country, "timestamp": base + timedelta(minutes=minutes)}


def features(**kw):
    base = {"amount_to_customer_avg": 1.0, "is_new_merchant_category": 0, "is_foreign_country": 0,
            "is_night": 0, "channel_ecommerce": 0, "tx_count_24h": 0}
    base.update(kw)
    return base


def evidence(current, recent=(), score=0.95, prior=0, usual="BR", **feat):
    return Evidence(alert_id=1, score=score, threshold=0.7, tx=current,
                    features=features(**feat), reasons=["Model reason"], recent_24h=list(recent),
                    usual_country=usual, prior_confirmed_fraud=prior)


CARD_TESTING = evidence(
    tx(9, "digital_goods", "ecommerce", minutes=0, night=True),
    [tx(5, "digital_goods", "ecommerce", minutes=-m, night=True) for m in (3, 7, 12)],
    is_night=1, channel_ecommerce=1)
TAKEOVER = evidence(
    tx(4200, "jewelry", "ecommerce", "NG"), [], amount_to_customer_avg=11.0,
    is_new_merchant_category=1, is_foreign_country=1, channel_ecommerce=1)
SPREE = evidence(
    tx(250, "gambling", "ecommerce"),
    [tx(180, "gambling", "ecommerce", minutes=-30),
     tx(220, "digital_goods", "ecommerce", minutes=-70)],
    channel_ecommerce=1, score=0.82)
FOREIGN_NEW = evidence(
    tx(300, "clothing", "pos", "PT"), [], amount_to_customer_avg=2.0,
    is_new_merchant_category=1, is_foreign_country=1, score=0.75)
NIGHT_ONLY = evidence(
    tx(120, "restaurants", "ecommerce", night=True), [], is_night=1, channel_ecommerce=1,
    score=0.72)
NO_MATCH = evidence(tx(150, "grocery", "pos"), [], score=0.74)


def test_typologies_detected():
    assert "card_testing" in detect_typologies(CARD_TESTING)
    assert "night_ecommerce" in detect_typologies(CARD_TESTING)
    assert detect_typologies(TAKEOVER) == ["account_takeover"]
    assert detect_typologies(SPREE) == ["high_risk_spree"]
    assert detect_typologies(FOREIGN_NEW) == ["foreign_new_category"]
    assert detect_typologies(NIGHT_ONLY) == ["night_ecommerce"]
    assert detect_typologies(NO_MATCH) == []


def test_card_testing_needs_three_small_online_charges():
    two = evidence(tx(9, "digital_goods", "ecommerce"),
                   [tx(5, "digital_goods", "ecommerce", minutes=-3)], channel_ecommerce=1)
    assert "card_testing" not in detect_typologies(two)


@pytest.mark.parametrize(("ev", "action", "primary"), [
    (CARD_TESTING, "block_card", "CARD-3.1"),
    (TAKEOVER, "block_card", "CARD-3.2"),
    (SPREE, "hold_and_verify", "CARD-3.3"),
    (FOREIGN_NEW, "hold_and_verify", "CARD-3.5"),
    (NIGHT_ONLY, "manual_review", "CARD-3.4"),
    (NO_MATCH, "manual_review", "ESC-4.3"),
])
def test_investigation_eval_action_and_primary_citation(ev, action, primary):
    """SC-202: correct action for every scenario; primary policy always cited."""
    dossier = analyze(ev, SECTIONS, TemplateNarrator())
    assert dossier.recommended_action == action
    assert primary in [c.section_id for c in dossier.citations]
    assert "ESC-4.1" in [c.section_id for c in dossier.citations]
    assert len(dossier.citations) <= 5


def test_priority_from_score_and_escalation_for_repeat_victims():
    assert recommend(["account_takeover"], 0.95, 0, 0.7) == ("block_card", "P1")
    assert recommend(["high_risk_spree"], 0.8, 0, 0.7) == ("hold_and_verify", "P2")
    assert recommend(["high_risk_spree"], 0.8, 1, 0.7) == ("hold_and_verify", "P1")
    assert recommend([], 0.5, 0, 0.7) == ("manual_review", "P3")
    assert recommend([], 0.2, 0, 0.7) == ("release", "P3")


def test_repeat_victim_cites_escalation_policy():
    ev = evidence(tx(250, "gambling", "ecommerce"), SPREE.recent_24h, channel_ecommerce=1,
                  score=0.82, prior=1)
    dossier = analyze(ev, SECTIONS, TemplateNarrator())
    assert dossier.priority == "P1"
    assert "ESC-4.2" in [c.section_id for c in dossier.citations]
    assert any("previously confirmed as fraud" in e for e in dossier.evidence)


def test_template_narrative_cites_only_selected_sections():
    dossier = analyze(TAKEOVER, SECTIONS, TemplateNarrator())
    cited = set(__import__("re").findall(r"\[([A-Z0-9.\-]+)\]", dossier.narrative))
    assert cited and cited <= {c.section_id for c in dossier.citations}
    assert dossier.narrator == "template"
    assert "block" in dossier.narrative.lower()


def test_evidence_lines_are_plain_language():
    dossier = analyze(TAKEOVER, SECTIONS, TemplateNarrator())
    text = " ".join(dossier.evidence)
    assert "11.0x" in text and "NG" in text and "jewelry" in text


def test_score_shown_with_enough_precision_to_match_priority():
    ev = evidence(tx(4200, "jewelry", "ecommerce", "NG"), [], score=0.89735,
                  amount_to_customer_avg=11.0, is_new_merchant_category=1,
                  is_foreign_country=1, channel_ecommerce=1)
    dossier = analyze(ev, SECTIONS, TemplateNarrator())
    assert dossier.priority == "P2"
    assert "0.897" in dossier.evidence[0] and "0.90 " not in dossier.evidence[0]


def test_excerpts_are_ascii_truncated():
    dossier = analyze(TAKEOVER, SECTIONS, TemplateNarrator())
    assert all(c.excerpt.isascii() for c in dossier.citations)
