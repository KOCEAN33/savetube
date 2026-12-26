# Faster test suites

Status: doing

## Goal

`make check` and `make e2e-smoke` stop being what a session waits for. Done when, on the user's Mac, `make check` passes three times in a row in about 40 s, `make e2e-smoke` passes in a fraction of its serial time, and both run as many tests as before (1093 backend tests, 56 smoke checks, plus any added since).

## Measured

One run each on the Mac, with other work beside it.

- Backend, serial: 384 s. No few tests hold the time: the slowest takes 20 s and the rest are many small ones. The CI step takes 164 s.
- With `uv run --with pytest-xdist pytest -n 4`: 66-101 s, all pass. With `-n 8`: 47 s, and 11 tests fail with `Can't assign requested address`. Each test opens and closes many connections, and the closed ones use up the Mac's 16384 ephemeral ports. The databases need no change, as each worker process names its own.
- The dev Postgres runs in Docker on another machine over SSH: 16 ms per connection, 1.8 ms per query.
- `test_ytdl.py::test_a_dropped_connection_resumes_inside_one_download` takes 20 s, which is the floor for any number of workers.
- The smoke run takes about 5 min. Its checks run one after another, each in its own Chrome, against one seeded instance. Some change the data, so parallel groups need an instance each.

## Steps

1. Backend in parallel: `pytest-xdist` as a dev dependency, used by `make check` and CI, and a test Postgres that runs on the Mac itself, reached over a Unix socket so no port is used, with `fsync`, `synchronous_commit` and `full_page_writes` off. Homebrew here has only `libpq`, whose `initdb` fails without the server. Another of the user's repositories solved this with a download pinned by SHA-512: vault `wiki/engineering-practice/slow-test-suite-causes.md#remote-test-postgres-round-trips`, which names the case and its commits. CI and Linux keep the container. Check: `make check` three times.
2. The 20 s test: find what it waits for and shorten that wait in the test alone. Check: it still fails when the download is made not to resume.
3. Smoke in parallel groups, each with its own seeded instance (`e2e/instance.sh` already gives each run directory one), over one frontend build. Check: `make e2e-smoke` reports every check.

`docs/guides/testing.md` and the `verify-savetube` skill name the commands these steps change.

## Rules

- A faster run keeps every test: vault `wiki/engineering-practice/slow-test-suite-causes.md#checks-that-keep-a-faster-test-suite-honest`.
- Other sessions run heavy checks on the same Mac, so the default worker count leaves cores free.

## Stops

A release to production.
