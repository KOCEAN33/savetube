# savetube

Self-hosted YouTube archiver. It backs up chosen channels and playlists, records lives from their first second, and shows the archive and its statistics in one web UI. Built on yt-dlp.

How the parts fit: `docs/architecture.md`. Decisions: `docs/adr/`.

## Requirements

1. Back up chosen playlists and whole channels: videos, Shorts, and past lives, at the best quality YouTube serves. That is the best stream YouTube offers: YouTube never serves the uploader's source file.
2. Download members-only content with the cookies of an account that is a member of the channel.
3. Watch chosen channels and record a live the moment it starts. An unarchived live is gone once it ends.
4. One web UI to add channels and playlists, choose per channel what to keep, browse stored videos and their metadata, and see storage statistics.
5. A structured tree on `tank`: `<channel>/<type>/<video>`, never a flat directory.
6. Runs in Kubernetes. Download work uses published libraries, not hand-written extractors.

## Develop

1. `cp .env.sample .env` and fill it in. The database is a Postgres container on the docker engine, published on loopback. `make db` starts it, and `make web` starts it on demand. Its data is a named volume and disposable.
2. `uv sync --project backend`, then `make check` and `make lint`. `make check` needs the `helm` binary. It downloads a Postgres of its own on an Apple silicon Mac, and uses the container elsewhere.
3. `make web` migrates the dev database and serves the API on `127.0.0.1:8000`. `cd frontend && pnpm dev` serves the UI on `127.0.0.1:5173` and proxies `/api` and `/auth` to it.
4. `git config core.hooksPath .githooks`. Work lands on develop directly. The pre-push hook runs the lint, the commit header check and the tests that need no database before a push to develop.

`docker compose up --build` runs the image with every role against a throwaway Postgres of its own, on whatever engine the docker context names, remote included. It reads the rest of its settings from `.env`.

## Deploy

`charts/savetube/` is the Helm chart. It expects existing Secrets for the database URL, the session key and the cookie file, and an existing PVC for the archive. See `charts/savetube/values.yaml`.

A push to develop runs only the `checks` workflow. A release moves main to a develop commit whose checks passed (`git push origin <sha>:main`), and that push builds, scans, tags and deploys the next version (ADR 9). `gh workflow run image.yml --ref main` starts a release that did not run again, and its `major` input is the one way to raise the major version. To roll back a release, revert its commit on develop under the title `fix: revert <subject>` and release again: git's own `Revert "..."` raises no version, so the checks refuse it.
