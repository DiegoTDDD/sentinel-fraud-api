"""Schema migrations (Alembic), applied at startup.

Databases created by versions 001 to 004 used ``create_all`` and have tables but no
``alembic_version``; they are stamped at the baseline revision, then upgraded.
"""

from __future__ import annotations

from importlib import resources

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.engine import Engine

BASELINE = "0001"


def alembic_config(url: str | None = None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(resources.files("sentinel").joinpath("migrations")))
    if url:
        cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def run_migrations(engine: Engine) -> None:
    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        tables = set(inspect(conn).get_table_names())
        if "alembic_version" not in tables and "tenants" in tables:
            command.stamp(cfg, BASELINE)
        command.upgrade(cfg, "head")
