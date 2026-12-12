# Security rollout

Production runs the fail-closed OIDC group check, the `job-guard` ConfigMap with the homelab-platform `job-guard` ValidatingAdmissionPolicy bound to `savetube-prod`, the stored-path containment on every file change and on media serving, Reloader annotations on web, worker and scheduler, PodSecurity `enforce: restricted` on `savetube-prod`, and a two-role Postgres split (owner 6cfe09ed 2026-12-13 03:15): only the migrate step logs in as the schema owner `savetube`, and web, worker, scheduler and recorder log in as the DML-only `savetube_app`, whose rights `backend/savetube/db/migrate.py` grants on every migrate. No pod runs as root: the pod-level `fsGroup` with `OnRootMismatch` hands new volume roots to the app group, and the archive and staging roots are `1000:1000` mode `2775`, so the kubelet never walks the archive tree.

## Next steps

1. No real recorder Job has been created under `job-guard` yet (unverified). When the next live recording starts, check that its `savetube-recorder-<id>` Job exists and the scheduler log shows no `ValidatingAdmissionPolicy 'job-guard'` refusal. A refusal stops every recording: compare the Job with the live `job-guard` ConfigMap.

## Pointers

- `kubectl --as` impersonation does not reach the API server through the `homelab-tailnet` context, so a `--dry-run=server --as=system:serviceaccount:...` check runs as the caller and proves nothing. Dry-run a Job as the scheduler from inside its pod: POST it to `https://kubernetes.default.svc/apis/batch/v1/namespaces/savetube-prod/jobs?dryRun=All` with the pod's ServiceAccount token.
