"""US3: versioned schema migrations (feature 005)."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from conftest import TEST_DATABASE_URL, fresh_db_url
from sqlalchemy import inspect, text

from sentinel.db import Base, make_engine
from sentinel.migrate import BASELINE, alembic_config, head_revision, run_migrations


def current_revision(engine):
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def test_migrated_schema_matches_the_models():
    engine = make_engine("sqlite://")
    run_migrations(engine)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
    assert current_revision(engine) == head_revision()


def test_running_migrations_twice_is_harmless():
    engine = make_engine("sqlite://")
    run_migrations(engine)
    run_migrations(engine)
    assert current_revision(engine) == head_revision()


def test_legacy_database_without_history_is_upgraded_and_keeps_rows(tmp_path):
    """A database built by create_all in 001-004 has tables but no alembic_version."""
    engine = make_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, BASELINE)
        conn.execute(text("INSERT INTO tenants (name, api_key_hash, alert_threshold, created_at) "
                          "VALUES ('Legacy Bank', 'abc', 0.7, '2026-11-30 12:00:00')"))
        conn.execute(text("DROP TABLE alembic_version"))
    assert "alembic_version" not in inspect(engine).get_table_names()

    run_migrations(engine)

    assert current_revision(engine) == head_revision()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM tenants")).scalar() == "Legacy Bank"


@pytest.mark.skipif(TEST_DATABASE_URL.startswith("sqlite"),
                    reason="needs SENTINEL_TEST_DATABASE_URL pointing at PostgreSQL")
def test_postgres_schema_matches_the_models_after_migrations():
    engine = make_engine(fresh_db_url())
    run_migrations(engine)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    engine.dispose()
    assert diff == []


@pytest.mark.skipif(TEST_DATABASE_URL.startswith("sqlite"),
                    reason="needs SENTINEL_TEST_DATABASE_URL pointing at PostgreSQL")
def test_postgres_database_built_by_create_all_is_adopted():
    """Exactly what 001-004 deployments did: create_all of the 004 models, no history."""
    engine = make_engine(fresh_db_url())
    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, BASELINE)
        conn.execute(text("DROP TABLE alembic_version"))
        conn.execute(text("INSERT INTO tenants (name, api_key_hash, alert_threshold, created_at) "
                          "VALUES ('Legacy Bank', 'abc', 0.7, now())"))
    run_migrations(engine)
    assert current_revision(engine) == head_revision()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM tenants")).scalar() == "Legacy Bank"
    engine.dispose()


def test_upgrade_from_0002_keeps_analysts_and_adds_sign_in(tmp_path):
    """Feature 007: a 005/006 database with analysts gains email and password columns."""
    engine = make_engine(f"sqlite:///{tmp_path / 'v0002.db'}")
    cfg = alembic_config()
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0002")
        conn.execute(text("INSERT INTO tenants (name, api_key_hash, alert_threshold, created_at) "
                          "VALUES ('Acme', 'k1', 0.7, '2026-12-01 12:00:00')"))
        conn.execute(text("INSERT INTO analysts (tenant_id, name, role, api_key_hash, active, "
                          "created_at) VALUES (1, 'Ana', 'analyst', 'k2', 1, "
                          "'2026-12-01 12:00:00')"))
    run_migrations(engine)
    assert current_revision(engine) == head_revision() == "0003"
    with engine.connect() as conn:
        row = conn.execute(text("SELECT name, email, password_hash FROM analysts")).one()
    assert tuple(row) == ("Ana", None, None)
    assert {"auth_tokens", "login_failures"} <= set(inspect(engine).get_table_names())
