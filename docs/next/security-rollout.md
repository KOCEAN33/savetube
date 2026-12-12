# Security rollout

Production runs the fail-closed OIDC group check, the `job-guard` ConfigMap with the homelab-platform `job-guard` ValidatingAdmissionPolicy bound to `savetube-prod`, the stored-path containment, and PodSecurity `enforce: baseline` with `warn` and `audit` at `restricted` on `savetube-prod`.

## Next steps

1. No real recorder Job has been created under `job-guard` yet (unverified). When the next live recording starts, check that its `savetube-recorder-<id>` Job exists and the scheduler log shows no `ValidatingAdmissionPolicy 'job-guard'` refusal. A refusal stops every recording: compare the Job with the live `job-guard` ConfigMap.

Later, each its own task: Postgres roles per process (homelab-platform `managed.roles`, grants, ExternalSecrets, then `database.<process>` in production values); a savetube AppProject limiting destinations, sources and namespaced kinds; dropping the root `staging-owner` init container so PodSecurity can enforce restricted; the containment check on `web/api/videos.py` media serving.

## Pointers

- `kubectl --as` impersonation does not reach the API server through the `homelab-tailnet` context, so a `--dry-run=server --as=system:serviceaccount:...` check runs as the caller and proves nothing. Dry-run a Job as the scheduler from inside its pod: POST it to `https://kubernetes.default.svc/apis/batch/v1/namespaces/savetube-prod/jobs?dryRun=All` with the pod's ServiceAccount token.
