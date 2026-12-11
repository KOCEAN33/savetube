# Testing and checks

## DB tests

```sh
make check-db
```

`make check-db` runs `scripts/test-db.sh make check`. For a subset, run `scripts/test-db.sh uv run --project backend pytest -q <args>`. The script reads `OP_SERVICE_ACCOUNT_TOKEN` from the keychain item `proxmox-talos-lab-op` and the password from `op read 'op://Homelab/savetube-dev-db/password'`, with no user approval. It prints no secret. Parallel runs are safe.

Tests that need ffmpeg use Homebrew `ffmpeg` and `ffprobe` on this Mac. Without them on PATH they skip.

CI runs the whole suite, DB tests included: the `backend` job of `.github/workflows/test.yml` starts a `postgres:18` service container, production's major version, and installs ffmpeg from apt. With `CI=true` and `SAVETUBE_TEST_DATABASE_URL` unset, `conftest.py` stops the run with a usage error instead of skipping. `image.yml` calls `test.yml`, so a release builds no image unless both `test.yml` jobs, `backend` and `frontend`, pass on that commit. The suite takes about 25 minutes, serially.

To repeat the CI run locally, start a throwaway server on a free port, wait until it accepts TCP connections, and point the suite at it. `pg_isready` without `-h` checks the Unix socket, which answers while initdb's temporary server runs:

```sh
docker run -d --name savetube-ci-pg -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:<port>:5432 postgres:18
until docker exec savetube-ci-pg pg_isready -h 127.0.0.1 -U postgres; do sleep 1; done
CI=true SAVETUBE_TEST_DATABASE_URL=postgres://postgres:postgres@localhost:<port>/postgres uv run --project backend pytest -q backend/tests
docker rm -f savetube-ci-pg
```

DB tests live in `backend/tests/test_db_*.py`, with shared fixtures and helpers in `conftest.py`.

## Refactor guards

- `backend/tests/test_e2e.py` runs uvicorn and the real `savetube worker` with `yt_dlp.YoutubeDL` faked through a `sitecustomize.py` on `PYTHONPATH`. It fails when an `/api` route has no call.
- `scripts/test-db.sh make e2e-smoke` drives Playwright over 8 pages. The ids, aria-labels, roles and URL params it targets must stay.
- `SAVETUBE_E2E_SHOTS=<dir>` makes the smoke save its screenshots there: the Downloads page filtered to failed jobs.

## Local UI

- Playwright: `uvx --with playwright python -I <script>` with `channel="chrome"`.
- Frontend: pnpm (`pnpm run typecheck`, `build`, `lint`).
- `make lint-comments` fails on a comment that breaks llm-wiki `practices/code-comments.md`. The pre-commit and pre-push hooks and the `lint` workflow run it. A fresh clone needs `brew install ast-grep` and `git config core.hooksPath .githooks`.
- `.comment-lint-baseline.json` lists the violations that predate the lint. It only shrinks: fix the comment, then run `node scripts/comment-lint.mjs --prune-baseline`.
- `e2e/app.py` serves the app with login skipped against a database `e2e/seed.py create` seeded. `scripts/test-db.sh e2e/instance.sh up <dir>` builds the frontend, seeds, and keeps that app running. `doctor <dir>` checks it and `down <dir>` removes it. `e2e/run.sh` wraps the smoke in one.
- The skill `verify-savetube` drives that instance as a user with `playwright-cli` and holds one recipe per mapped feature.

## yt-dlp repros

The local image `savetube:after` holds the worker's yt-dlp and ffmpeg.

```sh
docker run --rm --entrypoint sh -v <empty dir>:/out savetube:after -c "cd /out && yt-dlp ..."
```

## Production reads

The guard `postgres-admin-guard` refuses `kubectl exec` into the database pod. Ask the user to approve elevation, run `make -C ~/codes/kocean33/homelab/proxmox-talos-lab kube-elevate`, and read through the elevated kubeconfig until its `Valid until` time:

```sh
P=$(kubectl --context homelab-tailnet -n postgres get cluster postgres -o jsonpath='{.status.currentPrimary}')
KUBECONFIG=~/.kube/elevated/kubeconfig kubectl -n postgres exec -i "$P" -c postgres -- \
  env PGOPTIONS='-c default_transaction_read_only=on' psql -d savetube -X < queries.sql
```

To time an API query, print its SQL with `str(q.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))` and prefix it with `EXPLAIN (ANALYZE, BUFFERS)`.

`kubectl exec deploy/savetube-worker -c worker -- <cmd>` runs commands such as `find /archive`, `savetube extract-audio` and `savetube verify-recordings`.

`psql` 18 comes from Homebrew `libpq`.
