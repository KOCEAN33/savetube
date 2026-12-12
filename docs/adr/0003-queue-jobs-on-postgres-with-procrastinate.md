# 3. Queue jobs on Postgres with procrastinate, with no Redis

Status: accepted. Decided by the owner before this record; the pointer to that decision was not kept.

savetube already runs one Postgres database for its rows. The archive queue uses procrastinate, a Python job queue on that database, so the deployment runs no Redis or other broker beside it.

## Consequences

- procrastinate's own SQL migrations run through alembic (docs/traps.md).