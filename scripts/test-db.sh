#!/usr/bin/env bash
# test-db.sh [command...]: run the command from the repo root with
# SAVETUBE_TEST_DATABASE_URL pointing at a running Postgres. On an Apple silicon
# Mac that is a server process of the Mac's own, elsewhere the dev Postgres
# container. Without a command it only brings the dev container up, which holds
# the database of `make web`. Both servers keep running and are reused.
#
# The container listens on loopback only and holds no secret, so its password
# is fixed. Its data is a named volume on the docker engine and is disposable:
# `docker rm -f savetube-dev-pg && docker volume rm savetube-dev-pg` wipes it.
set -euo pipefail
cd "$(dirname "$0")/.."

# The docker engine may be on another machine, where every query waits for the
# network, and each connection to a published port uses up one of the Mac's
# ephemeral ports for a while. So the Mac's server answers on a Unix socket only.
# The version is the one the postgres:18 image holds.
MAC_PG_VERSION=18.7
MAC_PG_URL=https://registry.npmjs.org/@embedded-postgres/darwin-arm64/-/darwin-arm64-18.7.0-beta.19.tgz
MAC_PG_SHA512=7147a10143f3c31c1e0d82ebcd80ef010495ec87bdfb5f516d3ee6fa384e090a329238d61489cfbb4141fb9f24fe797243cc48923133160fce4cc420e3081177
MAC_PG_DIR="$HOME/.cache/savetube-test-pg/$MAC_PG_VERSION"

# Downloads, initializes and starts the server, each only when still needed.
# `rm -rf` of MAC_PG_DIR after `bin/pg_ctl stop` wipes it.
start_mac_pg() {
  local native="$MAC_PG_DIR/native" data="$MAC_PG_DIR/data"
  if [ ! -d "$native" ]; then
    echo "downloading Postgres $MAC_PG_VERSION" >&2
    local work="$MAC_PG_DIR/download"
    rm -rf "$work" && mkdir "$work"
    curl -fsSL -o "$work/postgres.tgz" "$MAC_PG_URL"
    echo "$MAC_PG_SHA512  $work/postgres.tgz" | shasum -a 512 -c - >/dev/null
    tar -xzf "$work/postgres.tgz" -C "$work"
    # An npm package holds no symlinks. This one lists them for its install script.
    jq -r '.[] | [.source, .target] | @tsv' "$work/package/native/pg-symlinks.json" |
      while IFS=$'\t' read -r source target; do
        [ -e "$work/package/$target" ] || ln -s "$(basename "$source")" "$work/package/$target"
      done
    mv "$work/package/native" "$native"
    rm -rf "$work"
  fi
  # After a crash or a reboot the pid file can name another process, which
  # pg_ctl would take for the server.
  local pid
  if pid="$(head -1 "$data/postmaster.pid" 2>/dev/null)" &&
    ! ps -o command= -p "$pid" 2>/dev/null | grep -F "$data" >/dev/null; then
    rm "$data/postmaster.pid"
  fi
  "$native/bin/pg_ctl" -D "$data" status >/dev/null 2>&1 && return
  if [ ! -d "$data" ]; then
    rm -rf "$data.new"
    "$native/bin/initdb" -D "$data.new" -U savetube -A trust -E UTF8 --no-sync \
      --locale=C --locale-provider=builtin --builtin-locale=C.UTF-8 >/dev/null
    mv "$data.new" "$data"
  fi
  # The data is worth nothing after a crash, so nothing waits for the disk.
  "$native/bin/pg_ctl" -D "$data" -l "$MAC_PG_DIR/log" -w start -o "-c listen_addresses= \
    -c unix_socket_directories='$MAC_PG_DIR' -c max_connections=300 -c timezone=UTC \
    -c fsync=off -c synchronous_commit=off -c full_page_writes=off" >/dev/null || {
    tail -20 "$MAC_PG_DIR/log" >&2
    return 1
  }
}

if [ "${1:-}" = --start-mac-pg ]; then
  start_mac_pg
  exit
fi
if [ $# -gt 0 ] && [ "$(uname -sm)" = "Darwin arm64" ]; then
  mkdir -p "$MAC_PG_DIR"
  # Two sessions may start at once.
  lockf -k "$MAC_PG_DIR/lock" scripts/test-db.sh --start-mac-pg
  export SAVETUBE_TEST_DATABASE_URL="postgres://savetube@/postgres?host=$MAC_PG_DIR"
  exec "$@"
fi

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
