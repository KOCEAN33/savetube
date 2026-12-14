#!/usr/bin/env bash
# test-db.sh [command...]: start the dev Postgres container, or reuse the one
# that exists, wait until it answers, then run the command from the repo root
# with SAVETUBE_TEST_DATABASE_URL pointing at it. Without a command it only
# brings the server up.
#
# The container listens on loopback only and holds no secret, so its password
# is fixed. Its data is a named volume on the docker engine and is disposable:
# `docker rm -f savetube-dev-pg && docker volume rm savetube-dev-pg` wipes it.
set -euo pipefail
cd "$(dirname "$0")/.."

NAME=savetube-dev-pg
PORT=25433
READY_TIMEOUT_S=60

case "$(docker container inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null || true)" in
  true) ;;
  false) docker start "$NAME" >/dev/null ;;
  *)
    docker run -d --name "$NAME" -p "127.0.0.1:$PORT:5432" \
      -e POSTGRES_USER=savetube -e POSTGRES_PASSWORD=savetube \
      -v "$NAME:/var/lib/postgresql" postgres:18 >/dev/null
    ;;
esac

# `pg_isready` without -h checks the Unix socket, which answers while initdb's
# temporary server runs. The engine may be remote, where the published port
# reaches this machine's loopback a moment after the container starts, so the
# port is probed from here too.
SECONDS=0
until docker exec "$NAME" pg_isready -q -h 127.0.0.1 -U savetube &&
  (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; do
  if [ "$SECONDS" -ge "$READY_TIMEOUT_S" ]; then
    echo "container $NAME did not answer on 127.0.0.1:$PORT within ${READY_TIMEOUT_S}s (docker logs $NAME)" >&2
    exit 1
  fi
  sleep 1
done

[ $# -gt 0 ] || exit 0
export SAVETUBE_TEST_DATABASE_URL="postgres://savetube:savetube@127.0.0.1:$PORT/savetube?sslmode=disable"
exec "$@"
