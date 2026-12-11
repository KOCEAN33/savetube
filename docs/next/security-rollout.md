# Security rollout

main holds the fail-closed OIDC group check with a per-request recheck, the chart's required `oidc.requiredGroup` and per-process DB Secrets, the `job-guard` ConfigMap, and the stored-path containment (`backend/savetube/containment.py`). The platform side is the `job-guard` ValidatingAdmissionPolicy on the unpushed homelab-platform branch `savetube-job-policy` (worktree `~/codes/homelab-platform/savetube-job-policy`).

Each step reaches production, so each needs the user's go. Run them in this order:

1. Read-only production checks, through the elevation in `docs/guides/testing.md` § Production reads. Every count must be 0, or the containment check refuses that video's delete, staging move, audio copy and swap:
   ```sql
   SELECT count(*) FROM video WHERE dir_path IS NOT NULL AND (
     split_part(dir_path, '/', 1) NOT LIKE '% [' || channel_id || ']'
     OR split_part(dir_path, '/', 2) NOT IN ('videos', 'shorts', 'lives', 'members')
     OR split_part(dir_path, '/', 3) NOT LIKE '% [' || id || ']'
     OR split_part(dir_path, '/', 4) <> '');
   ```
   Also check that no channel, type or `.originals` directory under `/archive` is a symlink: `kubectl exec deploy/savetube-worker -c worker -- find /archive -maxdepth 2 -type l`.
2. Release savetube: `gh workflow run image.yml --ref main`. It ships the `job-guard` ConfigMap. Production values set `oidc.requiredGroup`, so web starts.
3. Push homelab-platform `savetube-job-policy` to its main. It must land after step 2: with no `job-guard` ConfigMap, the policy refuses every Job in `savetube-prod`, CronJob Jobs included. Then run the dry-run smoke check its report names, and remove the worktree.
4. homelab-workloads `savetube/appset.yaml`: under `template.spec.syncPolicy`, add `managedNamespaceMetadata.labels` `pod-security.kubernetes.io/enforce: baseline`, `warn: restricted`, `audit: restricted`.

Later, each its own task: Postgres roles per process (homelab-platform `managed.roles`, grants, ExternalSecrets, then `database.<process>` in production values); a savetube AppProject limiting destinations, sources and namespaced kinds; dropping the root `staging-owner` init container so PodSecurity can enforce restricted; the containment check on `web/api/videos.py` media serving.
