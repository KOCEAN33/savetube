# Channel page

The channel page shows one channel: its header, a tab per kind of stored video, its playlists, its download jobs, and its settings. A user searches and sorts a tab, opens a video and comes back to the same list, and changes what the channel archives on the Settings tab. The URL holds the tab, search, sort, pages, and open playlists.

## Sub-features

- `channel-tabs` switches between the lists, `Downloads` and `Settings`. `Members` shows only while the channel has a members-only video.
- `channel-search` filters the open tab while typing. Another tab opens without the text, and back brings it back.
- `channel-restore` gives back tab, search, sort, page and open playlists after a video.
- `channel-downloads` shows the running, queued and finished jobs of the channel. [Downloads](./downloads.md) holds the recipe of their rows.
- `channel-pause` holds the channel's queued downloads and stops its running ones, until `Resume channel`. Polls and live recordings go on.
- `channel-queueing` stops and resumes the queueing of new videos. Queued videos still download.
- `channel-interval` stores one poll interval for every source.
- `channel-words` stores the channel's words on each change. A source's own words have a save bar.
- `channel-limits` stores the date cutoff and the quality from a save bar.
- `channel-leave` asks before another tab, another previewed source, or another page drops unsaved changes, a typed word included.
- `channel-picker` lists the channel's playlists to pick, and tries again by itself when they do not load.
- `channel-narrow` keeps every control in a 320 px window.

## How to get to it (user POV)

- Choose the channel in the sidebar.
- Choose a channel name in a job row, in the Videos list, on Live, or in the storage table on Home.
- Choose a Needs attention line about a source or a member cookie on Home, which opens `?tab=settings`.
- Open `/channels/<id>`, with any of `tab`, `q`, `order`, `page`, `open` and `source` in the query.

## Driving it with pw

Preconditions:

- A fresh seed: "E2E Main" queues new videos, has no date cutoff, and stores "Playable smoke video".
- A browser session is open: `pw open "$base/" --browser=chrome`, then `pw resize 1280 900`.

- **Sidebar entry.** Choose `E2E Main`. Run `pw click "role=link[name='E E2E Main']"`. The page URL holds `/channels/`, and the last two tabs are `Downloads` and `Settings`.
- **Search.** Type into `Search Videos`. Run `pw click "role=searchbox[name='Search Videos']"` and `pw type "playable"`. Without Enter the page URL ends in `q=playable` and the one row is "Playable smoke video".
- **Back from a video.** Open the row and go back. Run `pw click "main a[href='/videos/e2ePlay0001']"` and `pw go-back`. The box holds `playable` and the list still has one row.
- **Another tab.** Choose `Shorts`. Run `pw click "role=radio[name=/^Shorts/]"`. The page URL ends in `tab=shorts` and the box is empty.
- **Pause.** Run `pw click "role=button[name='Pause channel']"`. The header holds the badge `Channel paused` and the button `Resume channel`, and `pw requests --filter="/api/channels/"` a `[PATCH]` line with `[200]`. Run `pw click "role=button[name='Resume channel']"`, and the badge goes.
- **Settings tab.** Choose `Settings`. Run `pw click "role=radio[name='Settings']"` and `pw snapshot "role=main" --filename=channel/1-settings.yml`. The file holds the headings `What to archive`, `Title words` and `Download settings`, and the text `New videos are queued`.
- **Stop queueing.** Run `pw click "role=button[name='Stop queueing new videos']"`. The text reads `New videos are not queued` and `Polls still list the channel. Only Pause channel holds videos already queued.`, the button `Queue new videos`, and the header holds the badge `not queueing`.
- **Change.** Type a date into `Date cutoff`. Run `pw fill "#channel-date-after" "2020-02-03"`. The save bar reads `1 unsaved change`.
- **Leave.** Choose `Videos`. Run `pw click "role=radio[name=/^Videos/]"`. A dialog `Leave without saving?` opens. Run `pw click "role=button[name='Keep editing']"`. The page URL ends in `tab=settings`, and `Date cutoff` holds the date.
- **Save.** Run `pw click "[data-slot=save-bar] >> role=button[name='Save']"` and `pw requests --filter="/api/channels/" > "$RUN/evidence/channel/2-patch-request.txt"`. The file holds a `[PATCH]` line with `[200]`, and the bar reads `Saved.`
- **Second view.** Run `pw reload` and `pw snapshot "role=main" --filename=channel/3-after.yml`. `Date cutoff` holds the date.
- **Stored value.** Run `curl -fsS "$base/api/channels" > "$RUN/evidence/channel/4-stored.json"`. "E2E Main" has `"date_after":"2020-02-03"`.
- **Proof.** Run `pw screenshot --full-page --filename=channel/5-after.png` and `pw console error > "$RUN/evidence/channel/6-console.txt"`. Only thumbnail errors stand in the file.

## Gotchas

- `Pick playlists` lists the channel through yt-dlp, so the fake channel of the seed always fails there. `make e2e-smoke` checks `channel-picker` with a patched API.
- `make e2e-smoke` also checks `channel-restore` with full pages, `channel-interval`, `channel-leave` on each way out, and `channel-narrow` with the longest names. The channel's own words and the two source buttons have no recipe.
- The interval, a source's own words, and the download settings are three forms, each with its own save bar. Scope a click when more than one has a change.
