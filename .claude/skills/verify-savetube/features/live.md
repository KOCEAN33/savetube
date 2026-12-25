# Live

The Live page shows which channels are watched, what records now, the scheduled streams, and every record job. The next 5 scheduled streams show first, so the failed recordings below stay in reach.

## Sub-features

- `live-scheduled` lists the next 5 scheduled streams by start, then one control that shows the rest.
- `live-streams` lists the record jobs with their state, reason, next event, start, length and recorder.
- `live-details` opens a row, by its button or a click, for its log, its times and `Dismiss`.
- `live-state` filters the record jobs by state. The URL holds it.
- `live-rows` shows the lists as stacked rows in a window under 1280 px.

## How to get to it (user POV)

- Choose `Live` in the sidebar.
- Open `/live`, with `?state=missed` holding the filter.

## Driving it with pw

Preconditions:

- A fresh seed: "Upcoming stream" is scheduled, "Past stream" succeeded, and "Missed stream" ended before detection.
- A browser session is open: `pw open "$base/" --browser=chrome`, then `pw resize 1280 900`.
- The seed holds one scheduled stream. `.claude/skills/verify-savetube/scripts/fixtures.js` swaps in 50 with its `worst` mode, through `pw run-code --filename=<script>`.

- **Sidebar entry.** Choose `Live`. Run `pw click "role=link[name='Live']"`. The page URL ends in `/live`.
- **Baseline.** Run `pw snapshot "role=main" --filename=live/1-before.yml`. The list `Scheduled` holds "Upcoming stream" and no `Show all` button follows it. The table `Streams` holds "Missed stream" with `ended before detection`, and no `button "Dismiss"`.
- **Open by keyboard.** Run `pw run-code "async page => { await page.getByRole('button', { name: 'Details of Missed stream' }).press('Enter') }"`. The button is `[expanded]`, and the row under it holds `button "Dismiss"`.
- **Dismiss.** Run `pw click "role=button[name='Dismiss']"`, then `pw requests --filter="/api/attention/dismiss"`. It holds one `[POST]` line with `[204]`, the row reads `dismissed`, and the focus is on the group `Streams jobs`.
- **Filter by state.** Run `pw click "role=combobox[name='State']"` and `pw click "role=option[name='missed']"`. The page URL holds `state=missed`, and the table holds "Missed stream" only.
- **Long schedule.** Install `worst` and open `/live` in one script. The list `Scheduled` holds 5 rows and the button reads `Show all 50`. Choose it: the list holds 50 rows, and the button `Show the next 5` folds them again.
- **Narrow window.** Run `pw resize 1279 720`, then `pw resize 375 720`. At both widths the page holds the lists `Scheduled` and `Streams` and no table.
- **Proof.** Run `pw screenshot --full-page --filename=live/2-end.png` and `pw console error > "$RUN/evidence/live/3-console.txt"`. The console file reads `Errors: 0`.

## Gotchas

- No recorder runs, so the Recorder column holds `-` for every row of the seed.
- A dismissed recording stays in the list: `Hide resolved` belongs to Downloads.
