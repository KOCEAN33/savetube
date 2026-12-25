# Video page

The video page plays a stored video in a narrow or a wide player, says beside it whether the file is verified and what quality it has, and leads back to the list the user came from. Its format watch card shows the stored streams, the formats YouTube offers, and a pick that queues a replace of the stored audio or video stream.

## Sub-features

- `video-play` loads the stored file in the player.
- `video-width` switches the player between narrow and wide, and keeps the choice in the browser.
- `video-back` leads back to the list the video was opened from, with its filters and page.
- `video-failure` says why a video has no file and what happens next, with `Retry now` only where it helps.
- `video-formats` lists stored and offered formats, collapsed until opened.
- `video-replace` queues a replace job for a picked format.

## How to get to it (user POV)

- Choose a video title, or a cell of its row, on the Videos page.
- Choose a video title on Home, a channel page, Live, Downloads or Encode.
- Open `/videos/<video id>`.

## Driving it with pw

Preconditions:

- A fresh seed: `e2ePlay0001` has no queued replace.
- A browser session is open: `pw open "$base/" --browser=chrome`.

- **Open.** Open the video from a filtered list at 1440 px. Run `pw resize 1440 900`, `pw goto "$base/videos?type=videos"` and `pw click "role=link[name='Playable smoke video']"`. The page URL ends in `/videos/e2ePlay0001`, and the link `Back to Videos` leads to `/videos?type=videos`.
- **Overview.** Run `pw snapshot "role=main" --filename=video/0-overview.yml`. Beside the player stand the title, `Verified` with a time, `1080p30 H.264 + AAC` with the size, and `Better audio available` with `Opus (251)`.
- **Wide player.** Choose `Wide view` on the player and load the page again. Run `pw click "role=button[name='Wide view']"` and `pw reload`. The title stands under the player, and the button reads `Narrow view`.
- **Small window.** Run `pw resize 800 900`. The page holds neither `Wide view` nor `Narrow view`. Run `pw resize 1440 900`: `Narrow view` is back. Choose it.
- **Playback.** Run `pw eval "() => { const v = document.querySelector('main video'); return {src: v.currentSrc, ready: v.readyState, duration: v.duration}; }" > "$RUN/evidence/video/1-player.txt"`. `src` ends in `/api/videos/e2ePlay0001/media`, `ready` is `4` and `duration` is about `2`.
- **Media request.** Run `pw requests --static --filter="/api/videos/e2ePlay0001/media" > "$RUN/evidence/video/2-media-request.txt"`. The file holds a `[GET]` line with `[206]` or `[200]`.
- **Failure.** Open a failed video. Run `pw goto "$base/videos/e2eFail0001"`. The note reads `Next automatic try` with a date and holds `Retry now`. On `/videos/e2eMembr002` it reads `Add a member cookie profile` and holds no `Retry now`. Run `pw goto "$base/videos/e2ePlay0001"` before the next step.
- **Open formats.** Choose `Choose format` beside the player. The closed card holds no `Probe now`. Run `pw click "role=button[name='Choose format']"`, then `pw snapshot "#format-watch" --filename=video/3-formats.yml`. The file holds the tables `Video formats` and `Audio formats`, the checked radios `Keep stored video` and `Keep stored audio`, a disabled `Replace` button, and `Probe now`.
- **Pick a format.** Choose format 251 in the audio table. Run `pw click "role=radio[name='Select format 251']"`. The card shows an enabled button `Replace with 251`.
- **Replace.** Choose `Replace with 251`. Run `pw click "role=button[name='Replace with 251']"`, then `pw requests --filter="/api/videos/e2ePlay0001/formats/pick" > "$RUN/evidence/video/4-pick-request.txt"`. The file holds one `[POST]` line with `[200]`.
- **After replace.** Run `pw snapshot "#format-watch" --filename=video/5-after-pick.yml`. The card summary reads `replace queued`, the `Replace` button is disabled, and `Choose format` is gone from beside the player.
- **Second view.** Open the Downloads page. Run `pw click "role=link[name='Downloads']"` and `pw snapshot "role=main" --filename=video/6-downloads.yml`. The queued table holds `replace 251` in the "Playable smoke video" row.
- **Stored value.** Run `curl -fsS "$base/api/jobs?state=queued" > "$RUN/evidence/video/7-queued.json"`. One job has `"video_id": "e2ePlay0001"`, `"kind": "replace"` and `"format_id": "251"`.
- **Proof.** Run `pw screenshot --full-page --filename=video/8-downloads.png`.

## Gotchas

- Create `$RUN/evidence/video` before the first `>` redirect. `pw --filename` creates it, a shell redirect does not.
- The page logs one console error for the `i.ytimg.com` thumbnail of a seeded id.
- Without ffmpeg at seed time the video has no file: `seed.json` in `$RUN/work` reads `"media": false` and `video-play` cannot pass.
- The replace job stays queued, because no worker runs. The file on disk never changes in this instance.
- `Probe now` has no recipe.
