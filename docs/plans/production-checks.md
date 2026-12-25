# Production checks

Status: doing

## Goal

Confirm in production the archive format fallback, which no production event has exercised yet. Done when the check below passes on a real event.

## Start

Search Loki (docs/traps.md) for the trigger event over the last 30 days.

1. Format fallback: a worker `download.fallback` line, then `job.done` for the same job. A network interruption that resumes does not count.

## Stops

None: the check is read-only.
