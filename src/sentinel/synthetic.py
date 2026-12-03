"""Seeded generator of realistic card transactions with labelled fraud.

Legitimate behaviour: each customer has a home country, a typical ticket size,
a daily activity rate and a few favourite merchant categories. Some legitimate
noise is added on purpose (trips abroad, occasional big purchases, late-night
shopping) so fraud is not trivially separable.

Fraud patterns:
- card_testing: a burst of small e-commerce charges at risky merchants, often at night.
- account_takeover: one or two large e-commerce purchases from another country
  in categories the customer never uses.
- high_risk_spree: several medium-to-large charges in gambling or digital goods
  within a few hours.
- stealth: a single ordinary-looking online purchase at home. Deliberately hard
  to catch, so evaluation reflects the fact that some fraud looks normal.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from sentinel.config import MERCHANT_CATEGORIES

START = datetime(2026, 1, 1)
HOME_COUNTRIES = ["BR"] * 8 + ["AR", "MX"]
CURRENCY_BY_COUNTRY = {"BR": "BRL", "AR": "ARS", "MX": "MXN", "US": "USD", "PT": "EUR",
                       "ES": "EUR", "GB": "GBP", "FR": "EUR", "NG": "USD", "RU": "USD"}
FX_FROM_BRL = {"BRL": 1.0, "ARS": 1 / 0.0058, "MXN": 1 / 0.29, "USD": 1 / 5.3,
               "EUR": 1 / 5.8, "GBP": 1 / 6.7}
TRAVEL_COUNTRIES = ["US", "PT", "ES", "GB", "FR"]
FRAUD_COUNTRIES = ["US", "NG", "RU", "GB"]
EVERYDAY = ["grocery", "restaurants", "fuel", "pharmacy", "clothing"]
RISKY = ["electronics", "digital_goods", "jewelry", "travel"]


def _amount_in(currency: str, brl: float) -> float:
    return round(brl * FX_FROM_BRL[currency], 2)


def generate_transactions(n_customers: int = 2000, days: int = 45, seed: int = 42,
                          fraud_victim_rate: float = 0.3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows: list[dict] = []

    for c in range(n_customers):
        cid = f"cust-{c:05d}"
        home = HOME_COUNTRIES[rng.integers(len(HOME_COUNTRIES))]
        home_cur = CURRENCY_BY_COUNTRY[home]
        ticket = float(rng.lognormal(mean=4.3, sigma=0.6))  # typical ticket in BRL
        rate = float(rng.uniform(0.4, 2.5))  # transactions per day
        n_fav = int(rng.integers(2, 5))
        favs = list(rng.choice(EVERYDAY, size=min(n_fav, len(EVERYDAY)), replace=False))
        if rng.random() < 0.35:
            favs.append(str(rng.choice(RISKY)))
        night_owl = rng.random() < 0.15
        gamer = rng.random() < 0.12  # legit bursts of small digital purchases
        if gamer:
            favs.append("digital_goods")
        trip_day = int(rng.integers(0, days)) if rng.random() < 0.08 else -1
        # Customers join over time, so short histories exist for both classes.
        start_day = 0 if rng.random() < 0.6 else int(rng.integers(0, max(days // 2, 1)))

        for d in range(start_day, days):
            for _ in range(rng.poisson(rate)):
                hour = int(rng.integers(0, 24)) if night_owl else int(
                    np.clip(rng.normal(14, 4), 6, 23))
                ts = START + timedelta(days=d, hours=hour, minutes=int(rng.integers(60)))
                abroad = trip_day >= 0 and trip_day <= d < trip_day + 5
                country = str(rng.choice(TRAVEL_COUNTRIES)) if abroad else home
                currency = CURRENCY_BY_COUNTRY[country]
                big = rng.random() < 0.04
                brl = ticket * float(rng.lognormal(0, 0.45)) * (rng.uniform(4, 10) if big else 1)
                category = str(rng.choice(favs)) if rng.random() < 0.9 else str(
                    rng.choice(MERCHANT_CATEGORIES[:7]))
                if abroad and rng.random() < 0.3:
                    category = "travel"
                if big and rng.random() < 0.5:
                    category = str(rng.choice(["electronics", "jewelry", "travel"]))
                channel = "ecommerce" if (category in RISKY and rng.random() < 0.6) or \
                    rng.random() < 0.15 else str(rng.choice(["pos", "contactless"]))
                rows.append(dict(customer_id=cid, amount=_amount_in(currency, brl),
                                 currency=currency, merchant_category=category,
                                 channel=channel, country=country, timestamp=ts,
                                 is_fraud=0, fraud_pattern="none"))
            if gamer and rng.random() < 0.15:
                ts = START + timedelta(days=d, hours=int(rng.integers(0, 24)))
                for _ in range(int(rng.integers(2, 6))):
                    ts += timedelta(seconds=int(rng.integers(30, 900)))
                    rows.append(dict(customer_id=cid, currency=home_cur,
                                     amount=_amount_in(home_cur, float(rng.uniform(2, 40))),
                                     merchant_category="digital_goods", channel="ecommerce",
                                     country=home, timestamp=ts, is_fraud=0,
                                     fraud_pattern="none"))

        if rng.random() < fraud_victim_rate:
            rows.extend(_fraud_episode(rng, cid, home, ticket, start_day, days))

    columns = ["customer_id", "amount", "currency", "merchant_category", "channel", "country",
               "timestamp", "is_fraud", "fraud_pattern"]
    df = pd.DataFrame(rows, columns=columns).sort_values(["timestamp", "customer_id"],
                                                         kind="stable")
    df = df.reset_index(drop=True)
    df.insert(0, "external_id", [f"tx-{seed}-{i:07d}" for i in range(len(df))])
    return df


def _fraud_episode(rng: np.random.Generator, cid: str, home: str, ticket: float,
                   start_day: int, days: int) -> list[dict]:
    home_cur = CURRENCY_BY_COUNTRY[home]
    pattern = str(rng.choice(["card_testing", "account_takeover", "high_risk_spree", "stealth"],
                             p=[0.3, 0.25, 0.15, 0.3]))
    day = int(rng.integers(start_day, days))
    hour = int(rng.integers(0, 6)) if rng.random() < 0.6 else int(rng.integers(6, 24))
    base = START + timedelta(days=day, hours=hour, minutes=int(rng.integers(60)))
    out: list[dict] = []

    def add(ts, brl, category, country, currency):
        out.append(dict(customer_id=cid, amount=_amount_in(currency, brl), currency=currency,
                        merchant_category=category, channel="ecommerce", country=country,
                        timestamp=ts, is_fraud=1, fraud_pattern=pattern))

    if pattern == "card_testing":
        ts = base
        for _ in range(int(rng.integers(3, 9))):
            ts += timedelta(seconds=int(rng.integers(20, 1800)))
            abroad = rng.random() < 0.5
            add(ts, float(rng.uniform(1, 25)), str(rng.choice(["digital_goods", "electronics"])),
                "US" if abroad else home, "USD" if abroad else home_cur)
    elif pattern == "account_takeover":
        country = str(rng.choice(FRAUD_COUNTRIES)) if rng.random() < 0.55 else home
        ts = base
        for _ in range(int(rng.integers(1, 3))):
            ts += timedelta(minutes=int(rng.integers(5, 90)))
            add(ts, ticket * float(rng.uniform(2.5, 15)),
                str(rng.choice(["electronics", "jewelry", "travel", "clothing"])), country,
                CURRENCY_BY_COUNTRY[country])
    elif pattern == "stealth":
        ts = base.replace(hour=int(rng.integers(9, 21)))
        for _ in range(int(rng.integers(1, 3))):
            ts += timedelta(hours=int(rng.integers(1, 30)))
            add(ts, ticket * float(rng.uniform(0.8, 2.5)),
                str(rng.choice(["clothing", "restaurants", "grocery", "pharmacy"])), home,
                home_cur)
    else:
        ts = base
        for _ in range(int(rng.integers(3, 7))):
            ts += timedelta(minutes=int(rng.integers(3, 45)))
            add(ts, ticket * float(rng.uniform(1, 4)),
                str(rng.choice(["gambling", "digital_goods"])), home, home_cur)
    return out
