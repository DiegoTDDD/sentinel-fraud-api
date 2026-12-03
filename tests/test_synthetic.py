from sentinel.config import CHANNELS, MERCHANT_CATEGORIES, SUPPORTED_CURRENCIES
from sentinel.synthetic import generate_transactions

COLUMNS = {
    "external_id", "customer_id", "amount", "currency", "merchant_category",
    "channel", "country", "timestamp", "is_fraud", "fraud_pattern",
}


def test_same_seed_same_data():
    a = generate_transactions(n_customers=50, days=10, seed=7)
    b = generate_transactions(n_customers=50, days=10, seed=7)
    assert a.equals(b)


def test_different_seed_different_data():
    a = generate_transactions(n_customers=50, days=10, seed=7)
    b = generate_transactions(n_customers=50, days=10, seed=8)
    assert not a.equals(b)


def test_schema_and_valid_values():
    df = generate_transactions(n_customers=80, days=15, seed=1)
    assert COLUMNS <= set(df.columns)
    assert (df["amount"] > 0).all()
    assert set(df["currency"]) <= set(SUPPORTED_CURRENCIES)
    assert set(df["merchant_category"]) <= set(MERCHANT_CATEGORIES)
    assert set(df["channel"]) <= set(CHANNELS)
    assert df["external_id"].is_unique
    assert df["timestamp"].is_monotonic_increasing


def test_fraud_rate_is_realistic_and_patterns_labelled():
    df = generate_transactions(n_customers=600, days=30, seed=3)
    rate = df["is_fraud"].mean()
    assert 0.01 <= rate <= 0.04
    patterns = set(df.loc[df["is_fraud"] == 1, "fraud_pattern"])
    assert {"card_testing", "account_takeover", "high_risk_spree"} <= patterns
    assert (df.loc[df["is_fraud"] == 0, "fraud_pattern"] == "none").all()


def test_a_quiet_sample_with_no_transactions_is_an_empty_frame_not_a_crash():
    """Found while testing 007: 2 customers over 1 day can produce no activity (seed 13)."""
    df = generate_transactions(n_customers=2, days=1, seed=13)
    assert len(df) == 0
    assert {"external_id", "customer_id", "amount", "timestamp", "is_fraud"} <= set(df.columns)
