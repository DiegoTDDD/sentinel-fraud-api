"""Model training, evaluation, persistence, scoring and explanations."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve

from sentinel.features import FEATURE_NAMES, compute_features
from sentinel.synthetic import generate_transactions

MODEL_FORMAT = 1
SMALL_AMOUNT_BRL = 50.0
NUM_ROUNDS = 300


@dataclass(frozen=True)
class Prediction:
    score: float
    reasons: list[str]


@dataclass
class ModelBundle:
    model: lgb.Booster
    version: str
    feature_names: list[str]
    metrics: dict[str, Any]
    training: dict[str, Any] = field(default_factory=dict)

    def _matrix(self, rows: list[dict[str, float]]) -> np.ndarray:
        return np.array([[float(r[f]) for f in self.feature_names] for r in rows], dtype=float)

    def predict(self, rows: list[dict[str, float]]) -> list[Prediction]:
        if not rows:
            return []
        x = self._matrix(rows)
        scores = self.model.predict(x)
        contribs = self.model.predict(x, pred_contrib=True)[:, :-1]
        return [
            Prediction(score=round(float(s), 6), reasons=explain(row, c, self.feature_names))
            for row, s, c in zip(rows, scores, contribs, strict=True)
        ]

    def card(self) -> dict[str, Any]:
        return {"version": self.version, "features": self.feature_names,
                "metrics": self.metrics, "training": self.training}


def _fmt_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{int(seconds)} seconds"
    if seconds < 3600:
        return f"{int(seconds // 60)} minutes"
    return f"{seconds / 3600:.1f} hours"


def _reason(feature: str, value: float) -> str | None:
    missing = isinstance(value, float) and math.isnan(value)
    match feature:
        case "amount_to_customer_avg":
            return None if missing else f"Amount is {value:.1f}x this customer's average"
        case "amount_log":
            brl = math.expm1(value)
            if brl < SMALL_AMOUNT_BRL:
                return f"Very small amount (R$ {brl:,.2f}), typical of card checks"
            return f"High amount (R$ {brl:,.2f})"
        case "tx_count_24h":
            return f"{int(value)} earlier transactions in the last 24 hours"
        case "amount_sum_24h":
            return f"R$ {value:,.2f} already spent in the last 24 hours"
        case "seconds_since_last_tx":
            if missing:
                return None
            return f"Only {_fmt_duration(value)} since the previous transaction"
        case "history_count_30d":
            return ("No purchase history for this customer" if value == 0
                    else f"Limited purchase history ({int(value)} transactions in 30 days)")
        case "is_night":
            return "Transaction at night (00:00 to 06:00)" if value else None
        case "is_new_merchant_category":
            return "First purchase in this merchant category" if value else None
        case "is_foreign_country":
            return "Country differs from the customer's usual country" if value else None
        case "channel_ecommerce":
            return "Card-not-present (e-commerce) transaction" if value else None
        case "mcc_risk":
            return "High-risk merchant category" if value >= 0.4 else None
    return None


def explain(row: dict[str, float], contribs: np.ndarray, names: list[str],
            top: int = 3) -> list[str]:
    """Turn positive SHAP contributions into up to ``top`` plain-language reasons."""
    order = np.argsort(-contribs)
    reasons: list[str] = []
    for i in order:
        if contribs[i] <= 0.05 or len(reasons) == top:
            break
        text = _reason(names[i], row[names[i]])
        if text and text not in reasons:
            reasons.append(text)
    return reasons or ["No unusual patterns detected"]


def featurize_stream(df: pd.DataFrame) -> pd.DataFrame:
    """Compute features for every row using only that customer's earlier rows."""
    feats: list[dict[str, float]] = [None] * len(df)  # type: ignore[list-item]
    records = df.to_dict("records")
    by_customer: dict[str, list[int]] = {}
    for idx, rec in enumerate(records):
        by_customer.setdefault(rec["customer_id"], []).append(idx)
    for idxs in by_customer.values():
        history: list[dict] = []
        for idx in sorted(idxs, key=lambda i: records[i]["timestamp"]):
            rec = records[idx]
            feats[idx] = compute_features(rec, history)
            history.append(rec)
    return pd.DataFrame(feats, columns=FEATURE_NAMES)


def _params(seed: int) -> dict[str, Any]:
    return {
        "objective": "binary",
        "learning_rate": 0.05,
        "num_leaves": 31,
        "min_data_in_leaf": 30,
        "feature_fraction": 0.9,
        "lambda_l2": 1.0,
        "seed": seed,
        "deterministic": True,
        "force_row_wise": True,
        "num_threads": 1,
        "verbose": -1,
    }


def train(df: pd.DataFrame, seed: int = 42, data_params: dict | None = None) -> ModelBundle:
    """Train on the earliest 80% of time and evaluate on the latest 20%."""
    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
    x = featurize_stream(df)
    y = df["is_fraud"].to_numpy()
    cut = df["timestamp"].quantile(0.8)
    tr, te = (df["timestamp"] < cut).to_numpy(), (df["timestamp"] >= cut).to_numpy()

    params = _params(seed)
    booster = lgb.train(params, lgb.Dataset(x[tr], label=y[tr], feature_name=FEATURE_NAMES),
                        num_boost_round=NUM_ROUNDS)
    p = booster.predict(x[te])
    fpr, tpr, _ = roc_curve(y[te], p)
    metrics = {
        "roc_auc": round(float(roc_auc_score(y[te], p)), 4),
        "pr_auc": round(float(average_precision_score(y[te], p)), 4),
        "recall_at_1pct_fpr": round(float(np.interp(0.01, fpr, tpr)), 4),
        "fraud_rate_test": round(float(y[te].mean()), 4),
        "n_train": int(tr.sum()),
        "n_test": int(te.sum()),
    }
    data_hash = hashlib.sha256(
        pd.util.hash_pandas_object(df, index=False).values.tobytes()).hexdigest()[:16]
    training = {"seed": seed, "num_rounds": NUM_ROUNDS, "params": params,
                "data": data_params or {}, "data_fingerprint": data_hash,
                "split": "time-based 80/20"}
    digest = hashlib.sha256(json.dumps(training, sort_keys=True, default=str).encode()).hexdigest()
    version = f"lgbm-v{MODEL_FORMAT}-s{seed}-{digest[:8]}"
    return ModelBundle(booster, version, list(FEATURE_NAMES), metrics, training)


def train_from_synthetic(n_customers: int = 2000, days: int = 45, seed: int = 42) -> ModelBundle:
    df = generate_transactions(n_customers=n_customers, days=days, seed=seed)
    return train(df, seed=seed,
                 data_params={"generator": "synthetic-v1", "n_customers": n_customers,
                              "days": days, "seed": seed})


def save_bundle(bundle: ModelBundle, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"format": MODEL_FORMAT, "model": bundle.model.model_to_string(),
                 "version": bundle.version, "feature_names": bundle.feature_names,
                 "metrics": bundle.metrics, "training": bundle.training}, path)
    path.with_name("model_card.json").write_text(json.dumps(bundle.card(), indent=2, default=str))


def load_bundle(path: str | Path) -> ModelBundle:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"Model artifact not found at {path}. Train one with: sentinel train")
    data = joblib.load(path)
    if data.get("format") != MODEL_FORMAT:
        raise ValueError(f"Unsupported model format {data.get('format')}")
    if data["feature_names"] != FEATURE_NAMES:
        raise ValueError("Model features do not match this version of Sentinel")
    return ModelBundle(lgb.Booster(model_str=data["model"]), data["version"],
                       data["feature_names"], data["metrics"], data["training"])
