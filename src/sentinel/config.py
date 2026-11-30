"""Runtime settings read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass

SUPPORTED_CURRENCIES = ("BRL", "USD", "EUR", "GBP", "ARS", "MXN")
MERCHANT_CATEGORIES = (
    "grocery",
    "restaurants",
    "fuel",
    "pharmacy",
    "clothing",
    "travel",
    "electronics",
    "digital_goods",
    "gambling",
    "jewelry",
)
CHANNELS = ("pos", "ecommerce", "contactless")
MEDIUM_RISK_FLOOR = 0.4


@dataclass(frozen=True)
class Settings:
    database_url: str
    model_path: str
    default_threshold: float


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("SENTINEL_DATABASE_URL", "sqlite:///./sentinel.db"),
        model_path=os.getenv("SENTINEL_MODEL_PATH", "artifacts/model.joblib"),
        default_threshold=float(os.getenv("SENTINEL_DEFAULT_THRESHOLD", "0.7")),
    )
