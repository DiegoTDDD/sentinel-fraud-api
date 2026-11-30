import math
from datetime import datetime, timedelta

from sentinel.features import FEATURE_NAMES, compute_features, to_brl

T0 = datetime(2026, 11, 1, 14, 0)


def tx(amount=100.0, minutes=0, category="grocery", country="BR", channel="pos", currency="BRL"):
    return {
        "amount": amount,
        "currency": currency,
        "merchant_category": category,
        "channel": channel,
        "country": country,
        "timestamp": T0 + timedelta(minutes=minutes),
    }


def test_returns_all_features_in_order():
    feats = compute_features(tx(), [])
    assert list(feats) == FEATURE_NAMES


def test_no_history_uses_missing_values_not_guesses():
    f = compute_features(tx(), [])
    assert f["history_count_30d"] == 0
    assert math.isnan(f["amount_to_customer_avg"])
    assert math.isnan(f["seconds_since_last_tx"])
    assert f["is_new_merchant_category"] == 0
    assert f["is_foreign_country"] == 0


def test_ratio_to_customer_average():
    history = [tx(100, -3000), tx(200, -2000)]
    f = compute_features(tx(1500, 0), history)
    assert f["amount_to_customer_avg"] == 10.0


def test_24h_window_counts_only_recent():
    history = [tx(50, -60 * 30), tx(50, -60 * 5), tx(70, -10)]
    f = compute_features(tx(100, 0), history)
    assert f["tx_count_24h"] == 2
    assert f["amount_sum_24h"] == 120.0
    assert f["seconds_since_last_tx"] == 600.0


def test_history_older_than_30_days_ignored():
    history = [tx(1000, -60 * 24 * 40), tx(100, -60)]
    f = compute_features(tx(100, 0), history)
    assert f["history_count_30d"] == 1
    assert f["amount_to_customer_avg"] == 1.0


def test_future_history_is_never_used():
    history = [tx(100, -60), tx(99999, 60)]
    f = compute_features(tx(100, 0), history)
    assert f["history_count_30d"] == 1


def test_night_new_category_foreign_and_channel_flags():
    history = [tx(100, -60 * 20, category="grocery", country="BR")]
    night = tx(100, 0, category="jewelry", country="US", channel="ecommerce")
    night["timestamp"] = T0.replace(hour=3)
    f = compute_features(night, history)
    assert f["is_night"] == 1
    assert f["is_new_merchant_category"] == 1
    assert f["is_foreign_country"] == 1
    assert f["channel_ecommerce"] == 1
    assert f["mcc_risk"] > compute_features(tx(), [])["mcc_risk"]


def test_currency_conversion_to_brl():
    assert to_brl(10, "BRL") == 10
    assert to_brl(10, "USD") > 10
    f_usd = compute_features(tx(100, currency="USD"), [])
    f_brl = compute_features(tx(100, currency="BRL"), [])
    assert f_usd["amount_log"] > f_brl["amount_log"]
