"""procrastinate's SQL migrations against those the deployed database holds."""

from pathlib import Path

from procrastinate.schema import SchemaManager

# The newest procrastinate migration in the production schema. An alembic revision that applies
# later ones raises it.
APPLIED = "03.04.00_50_post_add_retry_failed_job_procedure.sql"


# The other database tests install the schema fresh, so they pass on an upgrade that breaks
# a database installed before it.
def test_every_procrastinate_migration_is_applied():
    newest = max(p.name for p in Path(SchemaManager.get_migrations_path()).glob("*.sql"))
    assert newest == APPLIED, "write an alembic revision for the migrations after APPLIED"
