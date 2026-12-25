# Architecture

## Bird's eye view

savetube archives chosen YouTube channels and playlists, records their lives from the first second, and serves the archive in one web UI. It is one Python package that embeds yt-dlp as a library, one Postgres database, and one React frontend, shipped as one image that runs in several roles on Kubernetes. The archive is a directory tree on the ZFS dataset `tank/youtube`, and savetube is its only writer.

## Roles

One image runs three long-running roles, plus one recorder Job per live. Every role is `savetube <role>` of one CLI.

- `web`: Deployment. The API, the login, and the built frontend as static files.
- `scheduler`: Deployment with one replica and the `Recreate` strategy, so its Service always reaches one pod. It polls sources, dispatches archive jobs, detects lives, creates recorder Jobs, runs the format watch, queues re-encodes and swaps their results, applies recorder outcomes, and serves an internal HTTP API that only the web calls. Its init container runs `savetube migrate`, so two migrations never race.
- `worker`: Deployment. Archive and replace downloads from the Postgres queue, each in its own child process, since a thread cannot be killed.
- recorder: one Kubernetes Job per live (ADR 2), copied from a suspended CronJob. It records one stream from its first segment, then post-processes it.

Each process reads its database URL from its own Secret.

## Codemap

`backend/savetube`:

- `cli`: the role entry points.
- `web`: the FastAPI app, `web.auth` (OIDC login), and `web.api` (the `/api` routers). `web.openapi` prints the schema the frontend's API types are generated from.
- `scheduler`, `scheduler_api`: the single-replica loop and its internal API.
- `sources`, `poll`, `words`, `scan`: source URLs, listing a tab or playlist, title-word filters, and the add-channel scan.
- `live`, `recorders`, `recorder_args`, `k8s`: live detection and recorder Jobs.
- `jobs`: one download job from its row to the tree. `jobs.dispatcher` puts waiting jobs on the queue within the download limits, `jobs.runners` runs the download child, `jobs.job` and `jobs.archive` run an archive or replace job, `jobs.recording` runs a recording without the database, `jobs.guards` and `jobs.reclaim` handle pauses, blocks, and dead workers.
- `ytdl`: the only module that calls yt-dlp. `formats` and `watch`: the format watch that replaces a stored live's streams with better ones YouTube adds later.
- `pipeline`, `layout`, `storage`, `staging`, `containment`, `integrity`, `audio`, `removal`: from a finished download to the tree, and out of it.
- `cookies`, `membership`: cookie profiles and the channel memberships they hold.
- `encode`: re-encoding through media-encoder's job files.
- `next_event`: what happens next to a failed, missed, or interrupted job, decided by the rules in `poll` and `watch`. The job lists and the Needs attention card read it.
- `attention`, `notify`, `logs`, `health`, `cleanup`, `limits`, `queue`, `db`: shared services.

`frontend/src`: a Vite app with React and shadcn/ui, started from the `dashboard-01` block. `pages` holds one module per route, and `lib/api` the generated API types.

`charts/savetube`: the Helm chart (ADR 7). `e2e`: a smoke run in Chrome against a seeded instance. `scripts`: the comment lint, the test-database wrapper, and the motion score.

## Archive tree

```
<channel name> [<channel id>]/{videos,shorts,lives,members}/<YYYY-MM-DD> <title> [<video id>]/
.incoming/       recorder outcomes, moves from staging, and work in progress without staging
.originals/      files a replace or a re-encode moved aside, until their keep ends
.encode/         media-encoder's job folders, also a Samba share
```

A video directory holds the media named `<video id>.<ext>`, its audio-only copy, `.info.json`, the thumbnail, subtitles, and the chat replay when YouTube offers one.

## Invariants

- savetube is the only writer of the archive tree. media-encoder writes only inside `.encode/`, and savetube checks each result and swaps it in.
- The `.info.json` beside each video is the source of truth: a rescan of the tree rebuilds the video rows without network calls.
- A playlist is a relation, not a directory. A video sits once, under its uploader's channel, and each playlist stays its own source so the video-to-source links keep playlist membership.
- A channel's directory name is fixed at its first add. A later rename on YouTube changes the display name only, never the path.
- Only directory names carry a title, so only they need the filename byte cap.
- A download or recording lands in `.incoming/` on the same dataset, or on the staging volume, and enters the tree by rename, so a half-written file never appears in the tree.
- A recording never waits on the database. A recorder writes only its progress to the database and its outcome to a file the scheduler applies, so a database outage costs no live. A recording of a stream with no VOD is the only copy and is never replaced away.
- A user action that asks the scheduler to act now goes over HTTP, never through a database flag the loop picks up.
- Detection latency costs nothing on a running stream with DVR, which records from its first second anyway. It costs footage on a DVR-off stream.
- Absent on purpose: a YouTube Data API key (a probe reads the scheduled start from the watch page), WebSub push (no public callback, ADR 8), Redis (ADR 3), an endpoint for stored thumbnails (the UI loads them from `i.ytimg.com`), and any OAuth token in the browser.

## Boundaries

- Login: the backend is the OpenID Connect client against Zitadel, authorization code with PKCE. The browser holds only a signed session cookie.
- Cookies: only the scheduler, worker, and recorder pods mount the cookie profiles. The internet-facing web pod never does.
- Profiles: polls, live probes, and every download that is not members-only take the one general profile. A member profile serves only members-only videos of its channels, so the user's real account sees as few requests as possible.
- Database roles: only the `savetube migrate` step logs in as the schema owner `savetube`. web, worker, scheduler and recorder log in as the DML-only `savetube_app`, whose rights every migrate grants again.
- Archive writes: the web pod mounts the archive read-only and has no staging volume, so a delete goes to the scheduler's internal API.
- PO tokens: the `bgutil-ytdlp-pot-provider` yt-dlp plugin is the client, and its provider server runs as a loopback-only sidecar in every pod that runs yt-dlp.
- media-encoder: the job-file contract in docs/contracts/media-encoder-jobs.md.
- Health and ownership: Kubernetes judges a worker's or the scheduler's health by a probe answered from its own event loop, so a hung loop fails it. Job ownership is the queue's heartbeat lease in Postgres.

## Cross-cutting concerns

- Logging: logfmt lines on stderr, one per state change at INFO. WARNING marks a failure savetube handles itself, and ERROR one that needs the operator. The operator reads them with `kubectl logs` or k9s, and Loki keeps them for 30 days. Logs say what runs now and why work waits; metrics and the UI hold history and totals.
- Notifications: Discord gets only what loses content unless the user acts before opening the dashboard. Everything else the user must act on or know was lost waits in the Needs attention card on Home, one entry per cause. A failure that a poll or a resume handles shows on Downloads only.
- Staging: with a staging volume set, downloads and recordings write to quiet disks and move into the tree in batches, because the archive's disks are loud while one writes for hours. A recording's retry works on the archive instead, since a full staging would fail it again and the live cannot be recorded twice.
- Stack: Python with FastAPI, SQLAlchemy async on psycopg 3, alembic, and procrastinate, managed by uv. The database is reached through PgBouncer in transaction mode (docs/traps.md).
