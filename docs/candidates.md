# Candidates

Work not scheduled yet. An item leaves when it is built or rejected.

## Open questions

- Do members-only uploads and lives appear in the RSS feed and `videos.list`? The `UUMO` playlist-id prefix for members-only uploads is third-party lore, not checked.

## Needs the user

- Format watch video pick: the codec rule ranks AV1 `399` above the premium VP9 `616`, which has a higher bitrate. A live stored as `616` would be replaced by `399`. Whether `616` wins needs the user's call.
- Log format: the user wants to review it. Logs are logfmt (ARCHITECTURE.md, Cross-cutting concerns). A switch to JSON changes that line, `backend/savetube/logs.py`, and any Loki query that uses `| logfmt`.
- Quality tiers. The user wants 1080p as the default, AV1 first, and the highest resolution only for 3D lives and concert-style "LIVE" events, not for every past stream. This changes requirement 1 in `README.md`. Two code paths pick by resolution first: `FORMAT_SORT` in `ytdl.py` (a default tier would use `res:1080`) and `pick_video` in `formats.py`, which only counts formats at least as tall as the stored one, so the watch never swaps a 1440p file for a 1080p AV1. The default tier needs the watch to treat a stored file above 1080p as replaceable, which re-downloads the few WQHD singing streams. How a video joins the max tier is open: title words like the include words, a per-video switch, or both. The user wants to study real titles first. Recordings keep yt-dlp's order.

## Bugs and gaps

- A failed audio extraction after a download is not retried. Only a rerun of `savetube extract-audio` through `kubectl exec` fills it, with `print` output invisible in Loki and tied to the caller's connection.
- A playlist listing can name the group channel for a member's video, which leaves an empty group channel row once the download stores the video under the member.
- The scheduler logs `live.check_failed reason=HTTPError` every minute for several channels, VESPERBELL and 猫汰つな among them. The cause is not investigated.
- Failure lines log the exception class only (`logs.error_text`), and no column keeps the text for `membership.check_failed`, `live.probe_failed`, `live.check_failed`, `scan.profile_failed`, `scan.failed`, `cookies.account_failed`, `staging.move_failed`, `audio.failed`, `audio.skipped`, `record.integrity_failed`, `record.duration_failed`, `job.progress_failed`, `job.pause_check_failed`, `job.control_refused`, `encode.swap_failed`, `watch.failed`, `watch.ffprobe_failed` and `notify.failed`. Diagnosing one of them needs a stored reason or a caller-safe message from savetube's own exception.
- `/metrics` serves only `prometheus_client`'s default process metrics: no job counts by state, no last successful cookie check, and no alert rule for failed recorder Jobs or an expired cookie exists.
- `poll.done` carries `source` but not `url` (`poll.py`). `test_db_sources.py::test_poll_done_counts_each_skip_reason` asserts its exact fields and changes with the fix.
- `recorder.created` and `recorder.stored` (`recorders.py`) lack `channel` and `title`, as do the recorder's own `record.start`, `record.failed` and `record.done`, which run without the database.
- The "Audio only" player is too narrow to seek comfortably. The `<audio>` in `frontend/src/components/video-player.tsx` sets no width, so Chrome draws its default width. Low priority, because the video player is the main view.
