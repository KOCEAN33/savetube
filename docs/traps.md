# Traps

Failures paid for once that the code does not show.

## Permission classifier

- `.claude/settings.local.json` needs entries for `gh pr merge`, `git rebase`, `git merge`, `git pull`, `git push origin`, and `gh workflow run`. Without these entries the auto mode classifier blocks them as "Merge Without Review".
- The classifier denies the elevated production `psql` read until the user approves elevation in the session. See `docs/guides/testing.md` for the command.
- Copying an archive file out of the worker pod with `kubectl exec ... cat` is denied as "Production Reads". Download the same video with the local `savetube:after` image instead.
- A kubectl loop that watches a deploy is denied as "Production Deploy", and an Argo CD refresh annotation is denied too. Neither is needed: Argo CD deploys a release through webhooks, and the user does not want a deploy polled.

## Tools

- The harness `isolation: worktree` starts from the local main, which can lag far behind origin. Make worktrees with `git worktree add -b <branch> ../savetube-wt-<name> origin/main`.
- A command run through `kubectl exec` writes nothing to pod logs or Loki, and Python buffers its stdout until exit.
- `bsk` on `savetube.lab.hiriri.com` fails, because the page holds another extension's frame. The user checks the production UI.
- Host `uvx yt-dlp` lacks a JS challenge solver and may miss formats. Use the local image.
- respx cannot mock Authlib or Starlette's TestClient, because both use `httpx2`.
- pytest-cov fails 200 tests with `TypeError: 'InternalTraversal' object is not callable` from SQLAlchemy's Cython `_cache_key_cy.py`, with every coverage core. `DISABLE_SQLALCHEMY_CEXT_RUNTIME=1` does not help.
- A yt-dlp behind YouTube's current player fails its JS challenges (`[jsc] Error solving ... TypeError: a.addOnDisposeCallback is not a function`, then `n challenge solving failed`). A live recording then gets no formats and waits as if the stream had not started. A new yt-dlp release fixes it even with the same `yt-dlp-ejs`: test it in the worker pod by unpacking its wheel under `/tmp` and running `PYTHONPATH=<dir> python -m yt_dlp -F`.
- yt-dlp's default player clients fail `tv` on a members-only video ("The page needs to be reloaded") and fall back to `web_embedded`, whose media googlevideo answers with HTTP 403 while extraction succeeds. `--test` fetches too few bytes to show it. Reproduce with a full download, and compare `--extractor-args youtube:player_client=mweb`.
- A replaced cookie file drops its profile's `membership` rows. Until a poll that lists a members-only video of the channel checks it again, its members-only jobs wait (`no_member`). Ask the scheduler to poll the source now: `kubectl exec deploy/savetube-scheduler -c scheduler -- python -c "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8082/poll/<id>', method='POST'))"`.
- The `savetube-cookies` Secret syncs from 1Password every hour. `kubectl annotate externalsecret savetube-cookies force-sync=$(date +%s) --overwrite` syncs it at once.
- Argo CD self-heal reverts `kubectl scale` on a savetube Deployment within seconds. Stopping downloads takes the user's pause switch.
- `kubectl logs` loses a replaced pod's lines. Loki keeps them for 30 days: `curl -s -G https://loki.lab.hiriri.com/loki/api/v1/query_range --data-urlencode 'query={namespace="savetube-prod", container="worker"} |= "..."' --data-urlencode since=720h`.
- yt-dlp's live-from-start download is marked experimental and broke at least four times in 2026 (yt-dlp issues 15751, 15274, 16237, 15921). Check there first when recordings fail after a yt-dlp upgrade or a YouTube change.
- From-start works only while the stream's DVR window, 120 hours, still holds the start. A stream with DVR disabled records from the join time only.
- yt-dlp's progress hook fires only when bytes arrive. A download that logs no progress for several minutes and has not reached its merge step is stalled.

## Cluster and database

- The platform's job-guard ValidatingAdmissionPolicy (homelab-platform `manifest/kube-system/job-guard.yaml`) checks each recorder Job's spec, which RBAC's `jobs: create` does not: the creating ServiceAccount, the images, ServiceAccount, claims, Secrets and ConfigMaps, and fixed rules (no token, no host access, no privilege, non-root). The chart's ConfigMap `job-guard` holds its parameters, rendered from the helpers the recorder CronJob uses. While that ConfigMap is missing, the binding refuses every Job create and update in the namespace, so the ConfigMap must exist before the binding names the namespace.
- `kubectl --as` impersonation does not reach the API server through the `homelab-tailnet` context, so a `--dry-run=server --as=system:serviceaccount:...` check runs as the caller and proves nothing. Dry-run a Job as the scheduler from inside its pod: POST it to `https://kubernetes.default.svc/apis/batch/v1/namespaces/savetube-prod/jobs?dryRun=All` with the pod's ServiceAccount token.
- The database address is PgBouncer in transaction mode, where a prepared statement or a LISTEN does not survive. psycopg never prepares statements, and the worker polls the queue with LISTEN/NOTIFY off.
- `savetube migrate` installs procrastinate's schema only on an empty database, and alembic autogenerate skips the `procrastinate_*` tables. A procrastinate upgrade that adds SQL migrations needs an alembic revision that applies them, or the worker stops at the first query with `UndefinedColumn`. The DB tests start from an empty database and do not show it; `backend/tests/test_procrastinate_schema.py` does.
- homelab-workloads templates the `savetube-db` URL from the vault password. A base64 password holds `/` and `+`, so the template escapes it with `urlquery`, or the URL splits at the `/`.

## Code

- Without staging, `Settings.download_root` and `incoming_root` are one directory. A replace downloads in `<job id>/` and remuxes in `<job id>/remux/` under them, so code that clears the remux directory never clears its parent.
- `web/api/` and `jobs/` are packages whose `__init__.py` re-exports the old public names. A test patches a name on the submodule whose call site reads it, such as `jobs.runners.download`, `jobs.guards.PAUSE_POLL_SECONDS` or `web.api.scan.CHANNEL_PLAYLISTS_TIMEOUT`. Patching the package name has no effect.
