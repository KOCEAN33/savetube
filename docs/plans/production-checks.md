# Production checks

Status: doing

## Goal

Confirm in production two released paths that no production event has exercised yet. Done when both checks below pass on a real event.

## Start

Search Loki (docs/traps.md) for each trigger event over the last 30 days.

1. Format fallback: a worker `download.fallback` line, then `job.done` for the same job. A network interruption that resumes does not count.
2. Recorder give-up: a waiting room still upcoming 24 hours past its start. The recorder logs `record.not_started`, its row shows `missed`, and its Job ends `succeeded` with no retry pod.

## Stops

None: both checks are read-only.
