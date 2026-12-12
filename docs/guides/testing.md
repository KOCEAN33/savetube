# Testing and checks

## DB tests

```sh
make check-db
```

`make check-db` runs `scripts/test-db.sh make check`. For a subset, run `scripts/test-db.sh uv run --project backend pytest -q <args>`. The script reads `OP_SERVICE_ACCOUNT_TOKEN` from the keychain item `proxmox-talos-lab-op` and the password from `op read 'op://Homelab/savetube-dev-db/password'`, with no user approval. It prints no secret. Parallel runs are safe.

Tests that need ffmpeg use Homebrew `ffmpeg` and `ffprobe` on this Mac. Without them on PATH they skip.

CI runs the whole suite, DB tests included: the `backend` job of `.github/workflows/test.yml` runs in `python:3.14-slim-trixie`, the production image's base, with Debian's ffmpeg as the image installs it, and starts a `postgres:18` service container, production's major version. With `CI=true` and `SAVETUBE_TEST_DATABASE_URL` unset, `conftest.py` stops the run with a usage error instead of skipping. `image.yml` calls `test.yml`, so a release builds no image unless both `test.yml` jobs, `backend` and `frontend`, pass on that commit. test_chart.py needs `helm` on PATH.

Homebrew's ffmpeg is a newer major version than the image's, so a test that passes on this Mac can fail in CI: Debian's SVT-AV1 refuses frames under 64 pixels. To repeat the CI run locally, run the suite in the same base image against a throwaway server. `pg_isready` without `-h` checks the Unix socket, which answers while initdb's temporary server runs:

```sh
docker network create savetube-ci
docker run -d --name savetube-ci-pg --network savetube-ci -e POSTGRES_PASSWORD=postgres postgres:18
until docker exec savetube-ci-pg pg_isready -h 127.0.0.1 -U postgres; do sleep 1; done
docker run --rm --network savetube-ci -v "$PWD":/src -w /src python:3.14-slim-trixie bash -c '
  apt-get update && apt-get install -y --no-install-recommends ffmpeg && pip install uv &&
  CI=true UV_PROJECT_ENVIRONMENT=/tmp/venv SAVETUBE_TEST_DATABASE_URL=postgres://postgres:postgres@savetube-ci-pg:5432/postgres \
  uv run --project backend pytest -q backend/tests'
docker rm -f savetube-ci-pg && docker network rm savetube-ci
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
- The frontend API types come from the backend: `make api-types` regenerates `frontend/src/lib/api/schema.d.ts` with openapi-typescript from `savetube.web.openapi`, and `types.ts` names its types. A type or field fact changes in the Pydantic model, a field fact as `Field(description=...)`. `make api-types-check` fails on a stale file; the pre-push hook and the `lint` workflow run it. `.ignore` keeps the generated file out of the comment lint, since its comments copy the backend's docstrings and descriptions.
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
P=$(kubectl --context homelab-tailnet -n postgres-workloads get cluster postgres-workloads -o jsonpath='{.status.currentPrimary}')
KUBECONFIG=~/.kube/elevated/kubeconfig kubectl -n postgres-workloads exec -i "$P" -c postgres -- \
  env PGOPTIONS='-c default_transaction_read_only=on' psql -d savetube -X < queries.sql
```

To time an API query, print its SQL with `str(q.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))` and prefix it with `EXPLAIN (ANALYZE, BUFFERS)`.

`kubectl exec deploy/savetube-worker -c worker -- <cmd>` runs commands such as `find /archive`, `savetube extract-audio` and `savetube verify-recordings`.

`psql` 18 comes from Homebrew `libpq`.
