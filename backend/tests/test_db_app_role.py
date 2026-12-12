"""migrate grants the DML-only runtime role its rights on every table and sequence in
public, procrastinate's included, and on the ones created after it. A database whose
cluster has no such role yet migrates anyway."""

import logging
import secrets

import psycopg
import pytest
import sqlalchemy as sa

from savetube.db.migrate import migrate
from tests.conftest import ADMIN_URL, _events

pytestmark = [
    pytest.mark.skipif(not ADMIN_URL, reason="SAVETUBE_TEST_DATABASE_URL unset"),
    pytest.mark.own_database,
]

DML = ("SELECT", "INSERT", "UPDATE", "DELETE")


@pytest.fixture
def app_role(admin_engine):
    """A role of its own per test. Requested before `settings`, so its database, which
    holds the grants, is dropped before the role."""
    name = f"savetube_app_test_{secrets.token_hex(4)}"
    with admin_engine.connect() as c:
        try:
            c.execute(sa.text(f"CREATE ROLE {name} NOLOGIN"))
        except sa.exc.ProgrammingError as e:
            if isinstance(e.orig, psycopg.errors.InsufficientPrivilege):
                pytest.skip("the test admin role lacks CREATEROLE; CI's superuser runs this")
            raise
    yield name
    with admin_engine.connect() as c:
        c.execute(sa.text(f"DROP ROLE IF EXISTS {name}"))


def _query(settings, sql, **params):
    with psycopg.connect(settings.conninfo, autocommit=True) as conn:
        return conn.execute(sql, params).fetchall()


def _execute(settings, sql):
    with psycopg.connect(settings.conninfo, autocommit=True) as conn:
        conn.execute(sql)


def _tables(settings):
    rows = _query(settings, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    return {r[0] for r in rows}


def _missing_table_rights(settings, role):
    return {
        (t, p)
        for t in _tables(settings)
        for p in DML
        if not _query(
            settings,
            "SELECT has_table_privilege(%(r)s, format('public.%%I', %(t)s::text), %(p)s)",
            r=role,
            t=t,
            p=p,
        )[0][0]
    }


def _sequences(settings):
    rows = _query(settings, "SELECT sequencename FROM pg_sequences WHERE schemaname = 'public'")
    return {r[0] for r in rows}


def _missing_sequence_rights(settings, role):
    return {
        (s, p)
        for s in _sequences(settings)
        for p in ("USAGE", "SELECT")
        if not _query(
            settings,
            "SELECT has_sequence_privilege(%(r)s, format('public.%%I', %(s)s::text), %(p)s)",
            r=role,
            s=s,
            p=p,
        )[0][0]
    }


def test_migrate_grants_the_app_role_dml_on_every_table_and_sequence(app_role, settings):
    migrate(settings, app_role=app_role)

    tables = _tables(settings)
    assert {"video", "job", "procrastinate_jobs", "alembic_version"} <= tables
    assert "procrastinate_jobs_id_seq" in _sequences(settings)
    assert _missing_table_rights(settings, app_role) == set()
    assert _missing_sequence_rights(settings, app_role) == set()


def test_the_app_role_gets_no_ddl_rights(app_role, settings):
    migrate(settings, app_role=app_role)

    [[create, truncate, owners]] = _query(
        settings,
        "SELECT has_schema_privilege(%(r)s, 'public', 'CREATE'),"
        " has_table_privilege(%(r)s, 'public.video', 'TRUNCATE'),"
        " (SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tableowner = %(r)s)",
        r=app_role,
    )
    assert (create, truncate, owners) == (False, False, 0)


def test_tables_created_after_migrate_carry_the_grants(app_role, settings):
    migrate(settings, app_role=app_role)
    _execute(settings, "CREATE TABLE later_table (id bigserial PRIMARY KEY)")

    assert _missing_table_rights(settings, app_role) == set()
    assert _missing_sequence_rights(settings, app_role) == set()
    assert "later_table_id_seq" in _sequences(settings)


def test_migrate_without_the_app_role_logs_and_succeeds(settings, caplog):
    absent = f"savetube_app_absent_{secrets.token_hex(4)}"
    caplog.set_level(logging.INFO, logger="savetube")

    migrate(settings, app_role=absent)

    [line] = _events(caplog, "migrate.app_role_missing")
    assert line.savetube_fields == {"role": absent}
