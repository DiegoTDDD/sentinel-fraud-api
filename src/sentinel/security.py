"""Secrets: API keys, bearer tokens and password hashes."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from functools import lru_cache
from importlib.resources import files

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
PASSWORD_MIN, PASSWORD_MAX = 12, 128


def generate_api_key() -> str:
    return "sk_" + secrets.token_urlsafe(32)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def generate_token(prefix: str) -> str:
    """256-bit random bearer token, e.g. ``ss_...`` (session) or ``st_...`` (setup)."""
    return f"{prefix}_" + secrets.token_urlsafe(32)


hash_token = hash_api_key


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                          maxmem=2 * 128 * n * r + 1024 * 1024, dklen=32)


def hash_password(password: str) -> str:
    """``scrypt$N$r$p$salt$hash``: parameters travel with the hash so they can be raised."""
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    try:
        scheme, n, r, p, salt, digest = (stored or "").split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest, validate=True)
        actual = _scrypt(password, base64.b64decode(salt, validate=True), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def burn_time(password: str) -> None:
    """Spend one hash on unknown accounts so timing does not reveal which emails exist."""
    verify_password(password, DUMMY_HASH)


class PasswordRejected(ValueError):
    pass


@lru_cache(maxsize=1)
def common_passwords() -> frozenset[str]:
    text = files("sentinel").joinpath("common_passwords.txt").read_text(encoding="utf-8")
    return frozenset(line.strip().lower() for line in text.splitlines() if line.strip())


def check_password_policy(password: str, email: str | None) -> None:
    if len(password) < PASSWORD_MIN:
        raise PasswordRejected(f"Use at least {PASSWORD_MIN} characters.")
    if len(password) > PASSWORD_MAX:
        raise PasswordRejected(f"Use at most {PASSWORD_MAX} characters.")
    lowered = password.lower()
    if lowered in common_passwords() or len(set(lowered)) < 4:
        raise PasswordRejected("That password is too common. A few unrelated words work well.")
    name = (email or "").split("@")[0].lower()
    parts = [name] if len(name) >= 3 else []
    parts += [p for p in name.replace("-", ".").replace("_", ".").split(".") if len(p) >= 4]
    if any(part in lowered for part in parts):
        raise PasswordRejected("Do not use your email in the password.")
