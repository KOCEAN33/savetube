# savetube

Merging: a worktree branch lands on `develop` locally, without a PR or the user's approval. Rebase it on `develop` and merge with `--ff-only`. When the rebase conflicts, merge with a merge commit instead. Push `develop` directly; a push there only runs the checks. Move `main` only when the user orders a release: that push deploys to production (ADR 9). Title a revert `fix: revert <subject>` and a merge `chore: merge main into develop`: the commit check refuses git's own titles. Renovate lands non-major updates on `develop` by itself, except a new Python version and procrastinate, which get a PR. A Renovate PR is yours to merge with a merge commit titled `chore: merge <PR title>`, after reading its release notes and once its checks pass.

Architecture: `docs/architecture.md`. Decisions: `docs/adr/`. Contracts: `docs/contracts/`. Traps: `docs/traps.md`. Test and repro commands: `docs/guides/testing.md`. UI values and shared components: `DESIGN.md`, read before any UI work. Unscheduled work and open questions: `docs/candidates.md`. Unbuilt work: `docs/plans/`, each marked `Status: doing`, `queued`, or `draft` (resume from `rg -l '^Status: doing' docs/plans`).

Facts this project shares with the homelab repositories live in llm-wiki `projects/savetube.md`, the card that links the homelab pages it depends on.
