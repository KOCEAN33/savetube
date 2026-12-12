# Docs reduction

## Goal

savetube's docs follow llm-wiki `practices/agent-coding/repository-docs.md` (owner 370aafc7 2026-12-13): code, tests, and the FastAPI schema own behavior. The repo keeps `README.md` (purpose, direction, how to run), `ARCHITECTURE.md` at the root, ADRs in `docs/adr/`, the media-encoder job-file contract in `docs/contracts/`, `docs/traps.md`, `docs/plans/` for unbuilt work, and this handoff. `docs/plan/` (11 files, 178,587 bytes) is reduced, then deleted. Why, with the measurements: llm-wiki `reports/engineering-practice/docs-beside-code-in-agent-repos.md`.

## Start

Classify every bullet and table row of `docs/plan/*.md` into one class: architecture fact or invariant (`ARCHITECTURE.md`), decision that passes llm-wiki `practices/architecture-decision-records.md` (`docs/adr/`), media-encoder job-file contract (`docs/contracts/`, from `docs/plan/encode.md`), outside trap with no single code site (`docs/traps.md`) or with one (a comment at that site), unbuilt plan step (`docs/plans/`), measurement (llm-wiki `projects/savetube-encode-fps.md`), or behavior rule (the test that exercises it, or NONE). Work in a worktree of main: the main checkout holds another session's uncommitted `frontend/package.json` and `frontend/pnpm-lock.yaml`. Done when every plan file is classified and every NONE rule is listed.

Binding: the practice above is the standard (owner 370aafc7 2026-12-13). Release only when the owner asks.

## Next steps

1. Write a test named for each NONE behavior rule that the code still follows. Done when the suites in `docs/guides/testing.md` pass.
2. Write `ARCHITECTURE.md`, `README.md`, the ADRs, the contract, and the trap entries from the classification. `README.md` drops its false line that live detection and source polling are not built: `backend/savetube/live.py` and `poll.py` exist. Done when none of them restates a constant, log event name, endpoint, column, or migration.
3. `docs/plan/encode-frame-rate.md`: `docs/next/encode-frame-rate.md` records steps 1-5 as built and step 6 as running, so only step 6 moves to `docs/plans/encode-frame-rate.md`. Its motion table has 43 rows while its text says 41 streams: check that llm-wiki `projects/savetube-encode-fps.md` holds the measurements before deleting it.
4. Delete `docs/plan/`. Repoint every reference: `rg -n "docs/plan"` in this repo, and the Repo and Sources lines of llm-wiki `projects/savetube.md`. The `CLAUDE.md` doc map line names the new slots; if the instruction-file guard refuses that edit, report it to the owner as a proposed edit. Done when `rg -n "docs/plan"` returns nothing in both places.
5. Merge per `CLAUDE.md`. The finishing commit deletes this file and its `docs/NEXT.md` line.

## Pointers

- Architecture doc shape: llm-wiki `wiki/engineering-practice/software-architecture/architecture-md.md`.
