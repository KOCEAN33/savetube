# Next

- Production checks: format fallback and recorder give-up path, waiting on production events. Detail: `docs/next/production-checks.md`.
- Security rollout: in production, PodSecurity restricted included. Start: check the first recorder Job created under `job-guard`; the Postgres role split waits on the user's database approval. Detail: `docs/next/security-rollout.md`.
