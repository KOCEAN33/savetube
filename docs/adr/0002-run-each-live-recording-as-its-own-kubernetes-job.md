# 2. Run each live recording as its own Kubernetes Job

Status: accepted. Decided by the owner before this record; the pointer to that decision was not kept.

A recording runs for hours, and an unarchived live is gone once it ends. A recording inside a long-running role would be cut by every rollout of that role. Each live therefore gets its own Job, made by the scheduler from a suspended CronJob that holds the pod spec, so a rollout of `web`, `scheduler`, or `worker` never cuts a recording.

## Consequences

- The scheduler needs RBAC to read the CronJob and to create and list Jobs in its namespace, and the platform's job-guard admission policy must admit those Jobs (docs/traps.md).
- The recorder works without the database (`docs/architecture.md`, invariants), so a database outage costs no live.
