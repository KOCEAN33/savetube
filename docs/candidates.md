# Candidates

Work not scheduled yet. An item leaves when it is built or rejected.

## Open questions

- Do members-only uploads and lives appear in the RSS feed and `videos.list`? The `UUMO` playlist-id prefix for members-only uploads is third-party lore, not checked.

## Needs the user

- Format watch video pick: the codec rule ranks AV1 `399` above the premium VP9 `616`, which has a higher bitrate. A live stored as `616` would be replaced by `399`. Whether `616` wins needs the user's call.
- Log format: the user wants to review it. Logs are logfmt (`docs/architecture.md`, Cross-cutting concerns). A switch to JSON changes that line, `backend/savetube/logs.py`, and any Loki query that uses `| logfmt`.
- Quality tiers. The user wants 1080p as the default, AV1 first, and the highest resolution only for 3D lives and concert-style "LIVE" events, not for every past stream. This changes requirement 1 in `README.md`. Two code paths pick by resolution first: `FORMAT_SORT` in `ytdl.py` (a default tier would use `res:1080`) and `pick_video` in `formats.py`, which only counts formats at least as tall as the stored one, so the watch never swaps a 1440p file for a 1080p AV1. The default tier needs the watch to treat a stored file above 1080p as replaceable, which re-downloads the few WQHD singing streams. How a video joins the max tier is open: title words like the include words, a per-video switch, or both. The user wants to study real titles first. Recordings keep yt-dlp's order.

## UI follow-ups

Each starts when the user asks for it:

- Contrast and targets: red badge text and channel tab counts are under 4.5:1, control borders and the focus ring under 3:1, and several icon buttons under 24 px.
- Confirmation and undo: pausing downloads asks first although it is reversible, and `Dismiss` has no undo. Undo needs an API route that removes a dismissal.
- First use: Home shows zeros and empty cards, with no `Add channel` button.
- Motion: no reduced-motion variant exists, and dialogs and menus animate with keyframes.
- No `DESIGN.md` holds the type, radius, shadow, and spacing values, which vary between components.
- The Memberships table on Settings scrolls inside itself when channel or profile names are very long, so a profile's column can sit out of view. It shows full names on purpose.
- Adding a title word on a channel page clears the box before the save answers, so a failed save loses the typed word (`source-words.tsx`).
- With 22 or more 10-minute sources a dead connection stretches a poll round past an hour, and Home then leaves the failing sources out.
- A failed download that no source lists any more and whose retry was cancelled during its live says "Retry it on Downloads" on Home, where no Retry exists.
- The UI is checked in Chrome only, not in Safari, Firefox or on a touch screen.
- A channel pause that also holds queued and running downloads. `source.archiving` only stops polls from queuing.

## Bugs and gaps

- A failed audio extraction after a download is not retried. Only a rerun of `savetube extract-audio` through `kubectl exec` fills it, with `print` output invisible in Loki and tied to the caller's connection.
- A playlist listing can name the group channel for a member's video, which leaves an empty group channel row once the download stores the video under the member.
- The scheduler logs `live.check_failed reason=HTTPError` every minute for several channels, VESPERBELL and 猫汰つな among them. The cause is not investigated.
- Failure lines log the exception class only (`logs.error_text`), and no column keeps the text for `membership.check_failed`, `live.probe_failed`, `live.check_failed`, `scan.profile_failed`, `scan.failed`, `cookies.account_failed`, `staging.move_failed`, `audio.failed`, `audio.skipped`, `record.integrity_failed`, `record.duration_failed`, `job.progress_failed`, `job.pause_check_failed`, `job.control_refused`, `encode.swap_failed`, `watch.failed`, `watch.ffprobe_failed` and `notify.failed`. Diagnosing one of them needs a stored reason or a caller-safe message from savetube's own exception.
- No alert rule exists for failed recorder Jobs or an expired cookie. The rules live outside this repo. The scheduler's `/metrics` serves `savetube_jobs` by kind and state and `savetube_cookie_account_read_timestamp_seconds` per profile, but an account is read once per file content, so that timestamp does not age when a cookie expires.
- The recorder's own `record.start`, `record.failed` and `record.done` lack `channel` and `title`: the recorder runs without the database, and its arguments (`recorder_args.Recording`) carry neither.
- The "Audio only" player is too narrow to seek comfortably. The `<audio>` in `frontend/src/components/video-player.tsx` sets no width, so Chrome draws its default width. Low priority, because the video player is the main view.
