# Home

Home tells the user what needs an action or was lost, what downloads now, and what the archive holds. Each Needs attention line says what happened, names the action, and links to the place for it. The chart shows the bytes added per day, and the storage table splits the total by channel or by type.

## Sub-features

- `home-attention` lists one line per cause, with the count or the one title, the cause badge and the action. A recording has one line per reason, and a held replace, a source and a cookie profile have one each.
- `home-attention-dismiss` takes a line and every failure behind it off Home and Downloads. A notice at the bottom offers `Undo` until it is closed or the page changes.
- `home-first-channel` offers `Add channel` in place of the statistics while no source and no video is stored.
- `home-chart` draws one bar per day of the API's time zone on an axis in one unit, under a caption that names the chosen range. Tab reaches the chart, and the arrow keys then walk its days.
- `home-storage` sorts by a column header and shows the first 10 rows until `Show all` is chosen.
- `home-sources` lists the sources without a channel, with `Poll now` only on one whose poll failed.

## How to get to it (user POV)

- Open `/`, or choose `Home` or the logo in the sidebar.
- The chart's range is a row of buttons in a wide card and the menu `Chart range` in a narrow one.

## Driving it with pw

Preconditions:

- A fresh seed: Needs attention holds six lines, one of them for two members-only videos.
- A browser session is open at 1280 px: `pw open "$base/" --browser=chrome`, `pw resize 1280 900`.

- **Lines.** Run `pw snapshot "role=list[name='Needs attention']" --filename=home/1-before.yml`. Six list items show. `Cookie profile members-main is signed out` has no button, and every other item has one `Dismiss` button.
- **Dismiss.** Choose `Dismiss` on the members-only line. Run `pw click "role=button[name='Dismiss: 2 members-only videos have no member cookie']"`, then `pw requests --filter="/api/attention/dismiss" > "$RUN/evidence/home/2-dismiss.txt"`. The file holds a `[POST]` line with `[204]`, and the list holds five items.
- **Undo.** Choose `Undo` in the notice "2 failures dismissed". Run `pw click "role=button[name='Undo']"`. The list holds six items again and the notice is gone. Dismiss the members-only line once more for the next steps.
- **Stored value.** Run `curl -fsS "$base/api/attention" > "$RUN/evidence/home/3-stored.json"`. No entry has the cause `needs_member`.
- **Chart range.** Choose `Last 7 days`. Run `pw click "role=radio[name='Last 7 days']"`. The caption reads `Completed downloads, last 7 days`, and the axis labels end in one unit.
- **Sort.** Choose the header `Size`, which sorts the largest first until then. Run `pw click "role=columnheader[name='Size'] >> role=button"` and `pw snapshot "role=table" --filename=home/4-sorted.yml`. `E2E Other` comes before `E2E Main`. No `Show all` button shows, because the seed has two channels.
- **Proof.** Run `pw screenshot --full-page --filename=home/5-after.png`.
- **Place to act.** Choose the lost video's line. Run `pw click "role=link[name='Lost to YouTube: Removed upload']"`. Then run `pw snapshot "role=main" --filename=home/6-place.yml`. The URL ends in `/downloads?resolved=show&state=failed`, and the finished list holds `Removed upload`.
- **Second view.** Run `pw goto "$base/downloads"` and `pw snapshot "role=main" --filename=home/7-downloads.yml`. The file holds no `Members talk`, because Downloads hides a dismissed failure.

## Gotchas

- The seed has no source without a channel, no failed poll and at most four rows per storage table. `.claude/skills/verify-savetube/scripts/fixtures.js` in `worst` mode gives every cause and 40 channels. `make e2e-smoke` checks a waiting source with an answer of its own.
- An empty Needs attention list removes the whole card.
- The seed has sources and videos, so `home-first-channel` shows only with routed answers. `make e2e-smoke` checks it.
