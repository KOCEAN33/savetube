# 1. Build one Python app that embeds yt-dlp, instead of combining existing archivers

Status: accepted. Decided by the owner before this record; the pointer to that decision was not kept.

## Context

The requirements in README.md ask for whole-channel and playlist backups, members-only downloads, lives recorded from their first second, one web UI over all of it, and a `<channel>/<type>/<video>` tree. No existing application met them when surveyed:

| Tool | Fits | Disqualifier |
| --- | --- | --- |
| yt-dlp | engine for everything: live from start, waiting for a stream, cookies, output templates with directories | no UI, no scheduler |
| ytarchive | was the standard live recorder | broken in 2026: open issues on from-start and "No download URLs found" |
| hoshinova | channel watcher with a status page | wraps ytarchive, last release 2023 |
| LiveStreamDVR, Ganymede | live recorders with UIs | Twitch-centred |
| avtdl | YouTube watcher with web UI and member-stream monitoring | only runs commands, small and undated |
| Tube Archivist | mature archive UI | Elasticsearch and Redis, fixed flat layout, no live recording |
| Pinchflat | per-source rules, path templates, cookies | SQLite only, maintenance-only since 2025-09, no live recording |
| Pinchflat-NGX | Pinchflat fork with PostgreSQL, OIDC, cookie editor | one maintainer, live recording not described |
| TubeSync | PostgreSQL, active | fixed layout, no live recording |
| ytdl-sub | YAML presets express the layout well | the "UI" is a code-server editor |
| MeTube, Youtarr | active UIs with subscriptions | no live recording |

Live recording needs a custom watcher, recorder, database, and UI under every option.

## Decision

One custom Python application embeds yt-dlp as a library. Channels, sources, jobs, and metadata live in one Postgres database, and one UI covers archives, lives, and statistics. Since the custom recorder, database, and UI exist anyway, the archive downloader on top costs one queue and one more yt-dlp call.

## Considered options

- Pinchflat-NGX for archives beside a custom recorder: two UIs, two rule sets, deduplication between them, and a one-maintainer fork.
- Pinchflat-NGX with avtdl driving yt-dlp: three UIs, and recorded lives appear in no browse UI.
