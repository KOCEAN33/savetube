# Testing and checks

## CI run on this Mac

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
