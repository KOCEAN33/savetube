# savetube

Merging: a worktree branch lands on main locally, without a PR or the user's approval. Rebase it on main and merge with `--ff-only`. When the rebase conflicts, merge with a merge commit instead. Push main directly; a push to main runs lint and tests only. Release only when the user asks: `gh workflow run image.yml --ref main` tags, builds, and deploys to production. Renovate lands non-major updates on main by itself, except a new Python version, which gets a PR. A Renovate PR is yours to merge with a merge commit, after reading its release notes and once its checks pass.

Architecture: `docs/architecture.md`. Decisions: `docs/adr/`. Contracts: `docs/contracts/`. Traps: `docs/traps.md`. Test and repro commands: `docs/guides/testing.md`. UI values and shared components: `DESIGN.md`, read before any UI work. Unscheduled work and open questions: `docs/candidates.md`. Unbuilt work: `docs/plans/`, each marked `Status: doing`, `queued`, or `draft` (resume from `rg -l '^Status: doing' docs/plans`).

Facts this project shares with the homelab repositories live in llm-wiki `projects/savetube.md`, the card that links the homelab pages it depends on.
