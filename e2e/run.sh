#!/usr/bin/env bash
# Frontend smoke: run the checks of `smoke.py` in Chrome, split into groups that
# run at once, each against a seeded instance of its own (`instance.sh`), over one
# frontend build. Then stop the instances. Exits non-zero on any failure.
# Needs SAVETUBE_TEST_DATABASE_URL, an admin URL whose role has CREATEDB.
# Usage: run.sh   (or: make e2e-smoke)
# SAVETUBE_E2E_GROUPS sets the number of groups. 1 runs the checks one by one.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
groups="${SAVETUBE_E2E_GROUPS:-6}"
[[ "$groups" =~ ^[1-9][0-9]*$ ]] || { echo "SAVETUBE_E2E_GROUPS must be a positive number" >&2; exit 2; }

dir="$(mktemp -d "${TMPDIR:-/tmp}/savetube-e2e.XXXXXX")"
pids=()
cleanup() {
  status=$?
  # A group that still runs here was interrupted. "up" removes what it made.
  for pid in $(jobs -pr); do kill "$pid" 2>/dev/null || true; done
  wait
  for ((i = 1; i <= groups; i++)); do "$root/e2e/instance.sh" down "$dir/$i" & pids[i]=$!; done
  for ((i = 1; i <= groups; i++)); do wait "${pids[i]}" || status=1; done
  rm -rf "$dir"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

"$root/e2e/instance.sh" build "$dir"

echo "== start $groups instances"
for ((i = 1; i <= groups; i++)); do
  mkdir "$dir/$i"
  SAVETUBE_E2E_DIST="$dir/dist" "$root/e2e/instance.sh" up "$dir/$i" >"$dir/$i/up.log" 2>&1 &
  pids[i]=$!
done
for ((i = 1; i <= groups; i++)); do
  wait "${pids[i]}" || { cat "$dir/$i/up.log" >&2; exit 1; }
done

echo "== smoke"
for ((i = 1; i <= groups; i++)); do
  # shellcheck disable=SC1090 # instance.env exists only after "up" wrote it
  . "$dir/$i/instance.env"
  # shellcheck disable=SC2154 # base comes from instance.env
  uvx --with playwright python -I "$root/e2e/smoke.py" "$base" "$dir/$i/work/seed.json" "$i/$groups" \
    ${SAVETUBE_E2E_SHOTS:+"$SAVETUBE_E2E_SHOTS"} >"$dir/$i/smoke.log" 2>&1 &
  pids[i]=$!
done
failed=0
for ((i = 1; i <= groups; i++)); do
  if ! wait "${pids[i]}"; then
    failed=1
    echo "-- server log of group $i" >&2
    cat "$dir/$i/work/server.log" >&2
  fi
  cat "$dir/$i/smoke.log"
done
echo "$(cat "$dir"/*/smoke.log | grep -c '^PASS ')/$(cat "$dir"/*/smoke.log | grep -cE '^(PASS|FAIL) ') checks passed"
exit "$failed"
