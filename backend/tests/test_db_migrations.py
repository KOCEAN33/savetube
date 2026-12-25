"""Migrations that run while the web still serves."""

import threading
import time

import pytest
import sqlalchemy as sa
from conftest import ADMIN_URL, _sql_rows

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="SAVETUBE_TEST_DATABASE_URL unset")


@pytest.mark.own_database
def test_0040_waits_for_a_reader_of_a_source_and_its_listing(settings):
    from alembic import command

    from savetube.db.migrate import alembic_config

    cfg = alembic_config(settings.sqlalchemy_url)
    command.downgrade(cfg, "0039")
    engine = sa.create_engine(settings.sqlalchemy_url)
    upgrade = threading.Thread(target=command.upgrade, args=(cfg, "0040"))

    # The preview reads the source, then its listing, in one transaction.
    with engine.begin() as reader:
        reader.execute(sa.text("SELECT id FROM source"))
        upgrade.start()
        deadline = time.monotonic() + 10
        while not _sql_rows(
            settings,
            "SELECT 1 FROM pg_stat_activity"
            " WHERE datname = current_database() AND wait_event_type = 'Lock'",
        ):
            assert time.monotonic() < deadline, "the migration never waited for the reader"
            time.sleep(0.05)
        # A migration that holds listing_entry by now deadlocks with this read.
        reader.execute(sa.text("SET LOCAL lock_timeout = '500ms'"))
        reader.execute(sa.text("SELECT video_id FROM listing_entry"))
    upgrade.join(timeout=30)
    engine.dispose()

    assert not upgrade.is_alive()
    assert _sql_rows(settings, "SELECT version_num FROM alembic_version") == [("0040",)]
