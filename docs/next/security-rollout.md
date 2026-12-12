# Security rollout

Production runs the fail-closed OIDC group check, the `job-guard` ConfigMap with the homelab-platform `job-guard` ValidatingAdmissionPolicy bound to `savetube-prod`, the stored-path containment on every file change and on media serving, Reloader annotations on web, worker and scheduler, and PodSecurity `enforce: restricted` on `savetube-prod`. No pod runs as root: the pod-level `fsGroup` with `OnRootMismatch` hands new volume roots to the app group, and the archive and staging roots are `1000:1000` mode `2775`, so the kubelet never walks the archive tree.

## Next steps

1. No real recorder Job has been created under `job-guard` yet (unverified). When the next live recording starts, check that its `savetube-recorder-<id>` Job exists and the scheduler log shows no `ValidatingAdmissionPolicy 'job-guard'` refusal. A refusal stops every recording: compare the Job with the live `job-guard` ConfigMap.

Later: a two-role Postgres split (owner 6cfe09ed 2026-12-13 03:15). The owner role `savetube` runs the migrate step; one DML-only role `savetube_app` (SELECT, INSERT, UPDATE, DELETE, sequence USAGE and SELECT) serves web, worker, scheduler and recorder. Prepared, unmerged, and it needs the user's database approval before any commit or push:

- homelab-platform worktree `~/codes/homelab-platform/savetube-db-roles` (branch `savetube-db-roles`, uncommitted, since a commit under `manifest/postgres-workloads/` needs the user's go): the `savetube_app` managed role and its `savetube-app-db` ExternalSecret.
- homelab-workloads worktree `~/codes/kocean33/homelab/homelab-workloads-worktrees/savetube-db-roles` (branch `savetube-db-roles`, local only): the `savetube-db-app` ExternalSecret and `database` values pointing every process but migrate at it.
- Still missing: the 1Password field `savetube/app-db-password`, and the grants. The proposal is that savetube's migrate step, logged in as the owner, grants the DML rights on every table and sequence in `public` (procrastinate's included) and sets `ALTER DEFAULT PRIVILEGES` for later ones. Without the grants the runtime role reads nothing.

## Pointers

- `kubectl --as` impersonation does not reach the API server through the `homelab-tailnet` context, so a `--dry-run=server --as=system:serviceaccount:...` check runs as the caller and proves nothing. Dry-run a Job as the scheduler from inside its pod: POST it to `https://kubernetes.default.svc/apis/batch/v1/namespaces/savetube-prod/jobs?dryRun=All` with the pod's ServiceAccount token.
