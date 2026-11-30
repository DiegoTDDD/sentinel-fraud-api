"""Behavioural features shared by training and serving.

The same function runs over the synthetic stream during training and over the
tenant's stored history at serving time, so there is no training/serving skew.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from datetime import timedelta
from typing import Any

# Fixed reference rates (BRL per unit). Good enough for scaling amounts; a
# production deployment would read daily rates.
FX_TO_BRL = {"BRL": 1.0, "USD": 5.3, "EUR": 5.8, "GBP": 6.7, "ARS": 0.0058, "MXN": 0.29}

# Prior fraud risk per merchant category (0 to 1).
MCC_RISK = {
    "grocery": 0.05,
    "restaurants": 0.08,
    "fuel": 0.10,
    "pharmacy": 0.07,
    "clothing": 0.20,
    "travel": 0.45,
    "electronics": 0.60,
    "digital_goods": 0.75,
    "gambling": 0.85,
    "jewelry": 0.80,
}

FEATURE_NAMES = [
    "amount_log",
    "amount_to_customer_avg",
    "history_count_30d",
    "tx_count_24h",
    "amount_sum_24h",
    "seconds_since_last_tx",
    "is_night",
    "is_new_merchant_category",
    "is_foreign_country",
    "channel_ecommerce",
    "mcc_risk",
]

HISTORY_WINDOW = timedelta(days=30)
SHORT_WINDOW = timedelta(hours=24)
NAN = float("nan")


def to_brl(amount: float, currency: str) -> float:
    return amount * FX_TO_BRL[currency]


def compute_features(tx: dict[str, Any], history: Sequence[dict[str, Any]],
                     local_hour: int | None = None) -> dict[str, float]:
    """Compute features for ``tx`` from the same customer's earlier transactions.

    ``history`` may contain any transactions of the customer; only those strictly
    before ``tx`` and within the last 30 days are used. ``local_hour`` is the hour in
    the client's own time zone; when omitted, the timestamp's hour is used (training
    data is generated in local time).
    """
    ts = tx["timestamp"]
    amount_brl = to_brl(tx["amount"], tx["currency"])

    window = [h for h in history if ts - HISTORY_WINDOW <= h["timestamp"] < ts]
    recent = [h for h in window if h["timestamp"] >= ts - SHORT_WINDOW]

    if window:
        avg = sum(to_brl(h["amount"], h["currency"]) for h in window) / len(window)
        ratio = amount_brl / avg if avg > 0 else NAN
        last_ts = max(h["timestamp"] for h in window)
        since_last = (ts - last_ts).total_seconds()
        seen_categories = {h["merchant_category"] for h in window}
        home_country = Counter(h["country"] for h in window).most_common(1)[0][0]
        new_category = int(tx["merchant_category"] not in seen_categories)
        foreign = int(tx["country"] != home_country)
    else:
        ratio = NAN
        since_last = NAN
        new_category = 0
        foreign = 0

    return {
        "amount_log": math.log1p(amount_brl),
        "amount_to_customer_avg": ratio,
        "history_count_30d": float(len(window)),
        "tx_count_24h": float(len(recent)),
        "amount_sum_24h": sum(to_brl(h["amount"], h["currency"]) for h in recent),
        "seconds_since_last_tx": since_last,
        "is_night": int(0 <= (ts.hour if local_hour is None else local_hour) < 6),
        "is_new_merchant_category": new_category,
        "is_foreign_country": foreign,
        "channel_ecommerce": int(tx["channel"] == "ecommerce"),
        "mcc_risk": MCC_RISK[tx["merchant_category"]],
    }
