# Testing and checks

## Suites

`make check` runs the backend tests on 6 processes, and `TEST_WORKERS` changes that. `make e2e-smoke` runs the smoke checks in 6 groups, each on an instance of its own, and `SAVETUBE_E2E_GROUPS=1` runs them one by one. A test or check that passes alone and fails beside others is a defect.

On an Apple silicon Mac both use a Postgres process of the Mac's own on a Unix socket, which `scripts/test-db.sh` installs in `~/.cache/savetube-test-pg` and leaves running. To open a shell in it:

```sh
scripts/test-db.sh sh -c 'psql "$SAVETUBE_TEST_DATABASE_URL"'
```

## CI run on this Mac

Homebrew's ffmpeg is a newer major version than the image's, so a test that passes on this Mac can fail in CI: Debian's SVT-AV1 refuses frames under 64 pixels. To repeat the CI run locally, run the suite in the same base image against a throwaway server. The engine may be remote, so the checkout goes in through stdin, not a bind mount. `pg_isready` without `-h` checks the Unix socket, which answers while initdb's temporary server runs:

```sh
docker network create savetube-ci
docker run -d --name savetube-ci-pg --network savetube-ci -e POSTGRES_PASSWORD=postgres postgres:18
until docker exec savetube-ci-pg pg_isready -h 127.0.0.1 -U postgres; do sleep 1; done
git ls-files -z -co --exclude-standard | COPYFILE_DISABLE=1 tar --no-xattrs --null -T - -cf - |
  docker run -i --rm --network savetube-ci python:3.14-slim-trixie bash -c '
  mkdir /src && cd /src && tar -xf - &&
  apt-get update && apt-get install -y --no-install-recommends ffmpeg && pip install uv &&
  CI=true UV_PROJECT_ENVIRONMENT=/tmp/venv SAVETUBE_TEST_DATABASE_URL=postgres://postgres:postgres@savetube-ci-pg:5432/postgres \
  uv run --project backend pytest -q -n auto --dist worksteal backend/tests'
docker rm -f savetube-ci-pg && docker network rm savetube-ci
```

## yt-dlp repros

The local image `savetube:after` holds the worker's yt-dlp and ffmpeg. The engine may be remote, so the files come back with `docker cp`, not a bind mount.

```sh
docker run --name ytdlp-repro --entrypoint sh savetube:after -c "mkdir /tmp/out && cd /tmp/out && yt-dlp ..."
docker cp ytdlp-repro:/tmp/out ./ytdlp-out && docker rm ytdlp-repro
```

## Production reads

The guard `postgres-admin-guard` refuses `kubectl exec` into the database pod. Ask the user to approve elevation, run `make -C ~/codes/kocean33/homelab/proxmox-talos-lab kube-elevate`, and read through the elevated kubeconfig until its `Valid until` time:

```sh
P=$(kubectl --context homelab-tailnet -n postgres-workloads get cluster postgres-workloads -o jsonpath='{.status.currentPrimary}')
KUBECONFIG=~/.kube/elevated/kubeconfig kubectl -n postgres-workloads exec -i "$P" -c postgres -- \
  env PGOPTIONS='-c default_transaction_read_only=on' psql -d savetube -X < queries.sql
```
