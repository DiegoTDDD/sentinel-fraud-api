import math

from sentinel.features import FEATURE_NAMES
from sentinel.ml import load_bundle, save_bundle, train_from_synthetic

NORMAL = {
    "amount_log": math.log1p(80), "amount_to_customer_avg": 1.0, "history_count_30d": 40,
    "tx_count_24h": 1, "amount_sum_24h": 70, "seconds_since_last_tx": 20000, "is_night": 0,
    "is_new_merchant_category": 0, "is_foreign_country": 0, "channel_ecommerce": 0,
    "mcc_risk": 0.05,
}
TAKEOVER = {
    "amount_log": math.log1p(2400), "amount_to_customer_avg": 12.0, "history_count_30d": 40,
    "tx_count_24h": 1, "amount_sum_24h": 90, "seconds_since_last_tx": 900, "is_night": 1,
    "is_new_merchant_category": 1, "is_foreign_country": 1, "channel_ecommerce": 1,
    "mcc_risk": 0.8,
}


def test_meets_quality_floor_on_time_holdout(trained_bundle):
    m = trained_bundle.metrics
    assert m["roc_auc"] >= 0.90, m
    assert m["pr_auc"] >= 0.60, m
    assert 0.005 < m["fraud_rate_test"] < 0.05


def test_records_version_features_and_metrics(trained_bundle):
    assert trained_bundle.version.startswith("lgbm-")
    assert trained_bundle.feature_names == FEATURE_NAMES
    assert {"roc_auc", "pr_auc", "n_train", "n_test"} <= set(trained_bundle.metrics)


def test_training_is_deterministic():
    a = train_from_synthetic(n_customers=200, days=20, seed=5)
    b = train_from_synthetic(n_customers=200, days=20, seed=5)
    assert a.version == b.version
    assert a.predict([TAKEOVER, NORMAL]) == b.predict([TAKEOVER, NORMAL])


def test_fraud_pattern_scores_far_above_normal(trained_bundle):
    fraud, normal = trained_bundle.predict([TAKEOVER, NORMAL])
    assert fraud.score > 0.7
    assert normal.score < 0.1
    assert 0.0 <= normal.score <= 1.0


def test_explanations_are_plain_language_top3(trained_bundle):
    fraud, normal = trained_bundle.predict([TAKEOVER, NORMAL])
    assert 1 <= len(fraud.reasons) <= 3
    assert all(isinstance(r, str) and r and "_" not in r for r in fraud.reasons)
    assert normal.reasons


def test_missing_history_is_handled(trained_bundle):
    row = dict(NORMAL, amount_to_customer_avg=float("nan"),
               seconds_since_last_tx=float("nan"), history_count_30d=0)
    (pred,) = trained_bundle.predict([row])
    assert 0.0 <= pred.score <= 1.0


def test_save_and_load_roundtrip(trained_bundle, tmp_path):
    path = tmp_path / "model.joblib"
    save_bundle(trained_bundle, path)
    loaded = load_bundle(path)
    assert loaded.version == trained_bundle.version
    assert loaded.predict([TAKEOVER]) == trained_bundle.predict([TAKEOVER])


def test_version_changes_when_training_data_changes():
    a = train_from_synthetic(n_customers=150, days=15, seed=5)
    b = train_from_synthetic(n_customers=150, days=15, seed=6)
    assert a.version != b.version
    assert a.training["data_fingerprint"] != b.training["data_fingerprint"]


def test_amount_reason_wording_matches_the_amount():
    """Found in the UI check: a US$2.55 card check was explained as 'High amount'."""
    from sentinel.ml import _reason

    assert _reason("amount_log", math.log1p(13.51)).startswith("Very small amount (R$ 13.51)")
    assert _reason("amount_log", math.log1p(2400)) == "High amount (R$ 2,400.00)"
