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
    demo_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "llama3.2:3b"
    llm_api_key: str | None = None
    llm_timeout: float = 120.0
    android_package: str | None = None
    android_sha256: str | None = None


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("SENTINEL_DATABASE_URL", "sqlite:///./sentinel.db"),
        model_path=os.getenv("SENTINEL_MODEL_PATH", "artifacts/model.joblib"),
        default_threshold=float(os.getenv("SENTINEL_DEFAULT_THRESHOLD", "0.7")),
        demo_api_key=os.getenv("SENTINEL_DEMO_API_KEY") or None,
        llm_base_url=os.getenv("SENTINEL_LLM_BASE_URL") or None,
        llm_model=os.getenv("SENTINEL_LLM_MODEL", "llama3.2:3b"),
        llm_api_key=os.getenv("SENTINEL_LLM_API_KEY") or None,
        llm_timeout=float(os.getenv("SENTINEL_LLM_TIMEOUT", "120")),
        android_package=os.getenv("SENTINEL_ANDROID_PACKAGE") or None,
        android_sha256=os.getenv("SENTINEL_ANDROID_SHA256") or None,
    )
