# Encode

The Encode page shows the re-encoding switch and its values on one line, the savings, the jobs that wait, and the finished ones. A user turns re-encoding on, edits the values behind `Edit settings`, and opens, requeues, or dismisses a failed job.

## Sub-features

- `encode-switch` turns re-encoding on or off, and saves at once.
- `encode-settings` opens the values, and saves them through the save bar of the Settings page.
- `encode-lists` shows the waiting jobs, then the finished ones, as stacked rows in a window under 1280 px.
- `encode-details` opens a failed row through a button that says whether it is open.
- `encode-requeue` queues a failed job again.

## How to get to it (user POV)

- Choose `Encode` in the sidebar.
- Open `/encode`, with `?qpage=` and `?fpage=` holding the pages of the two lists.

## Driving it with pw

Preconditions:

- A fresh seed: re-encoding is off, CQ is 46, and no encode job exists. `.claude/skills/verify-savetube/scripts/fixtures.js` swaps jobs in through `pw run-code --filename=<script>` with `worst`.
- A browser session is open: `pw open "$base/" --browser=chrome`.

- **Sidebar entry.** Choose `Encode`. Run `pw click "role=link[name='Encode']"`. The page URL ends in `/encode`.
- **Baseline.** Run `pw snapshot "role=main" --filename=encode/1-before.yml`. The file holds `Re-encoding is off`, `uhq, CQ 46, 30 fps`, then `Space saved`, then `Waiting (0), oldest first`, then `Finished`.
- **Open the settings.** Choose `Edit settings`. Run `pw click "role=button[name='Edit settings']"`. The button's `aria-expanded` reads `true`, and `CQ` shows.
- **Change.** Run `pw fill "#encode-cq" "40"`. The save bar reads `1 unsaved change`.
- **Switch.** Run `pw click "#encode-enabled"`. The line reads `Re-encoding is on` and `uhq, CQ 46, 30 fps`, and `CQ` still reads `40`.
- **Save.** Run `pw click "role=button[name='Save']"`, then `pw requests --filter="/api/encode" > "$RUN/evidence/encode/2-put-requests.txt"`. The file holds two `[PUT]` lines with `[200]`, and the line reads `uhq, CQ 40, 30 fps`.
- **Stored value.** Run `curl -fsS "$base/api/encode" > "$RUN/evidence/encode/3-stored.json"`. The file holds `"enabled":true` and `"cq":40`.
- **Failed row.** Install `worst` and open `/encode` at 1280 px in one script. Focus the button `Failure details of` a failed row and press Enter. Its `aria-expanded` turns `true`, and the reason and the log show under the row, which also holds `Requeue`.
- **Proof.** Run `pw screenshot --full-page --filename=encode/4-after.png`.

## Gotchas

- No encoder runs, so a queued job stays queued. A requeue needs a real failed job, which the seed lacks, so it has no recipe.
- Folding the settings keeps unsaved values, and their save bar stays under the line.
- `make e2e-smoke` checks each sub-feature but `encode-requeue`, with API answers of its own.
