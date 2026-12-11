import os
import subprocess
import sys

import pytest

from savetube.config import Settings

PG_DEV = (
    "postgres://savetube:p%40ss@pg-dev.lab.hiriri.com:5432/savetube"
    "?sslmode=verify-full&sslrootcert=/Users/me/.postgresql/postgres-dev-ca.crt"
)


def test_dsn_keeps_tls_parameters_for_sqlalchemy():
    s = Settings(database_url=PG_DEV)
    assert s.sqlalchemy_url == (
        "postgresql+psycopg://savetube:p%40ss@pg-dev.lab.hiriri.com:5432/savetube"
        "?sslmode=verify-full&sslrootcert=/Users/me/.postgresql/postgres-dev-ca.crt"
    )


def test_procrastinate_gets_the_dsn_unchanged():
    assert Settings(database_url=PG_DEV).conninfo == PG_DEV


def test_postgresql_scheme_is_accepted():
    s = Settings(database_url="postgresql://u@db:5432/x")
    assert s.sqlalchemy_url == "postgresql+psycopg://u@db:5432/x"


def test_the_password_stays_out_of_repr():
    assert "p%40ss" not in repr(Settings(database_url=PG_DEV))


def test_another_scheme_is_refused():
    with pytest.raises(ValueError):
        Settings(database_url="mysql://u@db/x")


def test_log_level_defaults_to_info_and_reads_any_case():
    assert Settings().log_level == "INFO"
    assert Settings(log_level="debug").log_level == "DEBUG"
    with pytest.raises(ValueError):
        Settings(log_level="loud")


@pytest.mark.parametrize("group", [None, "", "  "])
def test_web_refuses_to_start_without_a_required_group(group):
    with pytest.raises(ValueError) as e:
        Settings(oidc_required_group=group).check_web()
    assert "SAVETUBE_OIDC_REQUIRED_GROUP" in str(e.value)
    assert "SAVETUBE_OIDC_ALLOW_ANY_USER" in str(e.value)


def test_web_starts_with_a_required_group():
    Settings(oidc_required_group="savetube-admin").check_web()


def test_web_starts_without_a_group_when_any_user_is_allowed(monkeypatch):
    monkeypatch.setenv("SAVETUBE_OIDC_ALLOW_ANY_USER", "true")
    Settings(_env_file=None, oidc_required_group=None).check_web()


def test_web_command_exits_with_the_reason_and_no_traceback(tmp_path):
    # Outside the backend directory, so no developer .env fills the group in.
    env = {k: v for k, v in os.environ.items() if not k.startswith("SAVETUBE_")}
    r = subprocess.run(
        [sys.executable, "-c", "import savetube; savetube.main()", "web"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert r.returncode == 1
    assert "SAVETUBE_OIDC_REQUIRED_GROUP" in r.stderr
    assert "Traceback" not in r.stderr
