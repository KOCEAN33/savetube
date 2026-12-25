# Shell

The header, the sidebar and the parts every page shares. A user sees what holds downloads back, moves between pages, and reads what could not load. In a window under 1280 px the job lists show stacked rows instead of tables.

## Sub-features

- `shell-blocks` shows a YouTube block, a refused cookie profile and, on a phone, the pause on a line under the header.
- `shell-sidebar-phone` closes the phone's sidebar when a destination is chosen.
- `shell-sidebar-state` keeps the desktop sidebar collapsed over a reload.
- `shell-title` names the video, the channel or the page in the browser tab.
- `shell-load-notice` names a failed load once per page, keeps the data on screen, and goes when the API answers again.
- `shell-paging` starts a new page at the top of its list, under a column header that stays.
- `shell-rows` shows the Encode lists as rows in a window under 1280 px, opens a failed row through a button, and keeps it open when the width swaps the layout.

## How to get to it (user POV)

- Every page shows the header and the sidebar. `Toggle Sidebar` opens the sidebar on a phone and collapses it on a desktop.
- The rows show on `/encode` in a viewport under 1280 px.

## Driving it with pw

Preconditions:

- A browser session is open: `pw open "$base/" --browser=chrome`.
- The seed holds no block, no failing API and no encode job. `.claude/skills/verify-savetube/scripts/fixtures.js` swaps them in through `pw run-code --filename=<script>`: `worst` for blocks, long names and encode jobs, `error` for the failing API, `demo` to bring the real API back.

- **Collapse.** Choose `Toggle Sidebar` at 1280 px and load the page again. Run `pw resize 1280 900`, `pw click "role=button[name='Toggle Sidebar']"` and `pw reload`. The snapshot holds no link `Downloads`. Choose it again to bring the sidebar back.
- **Phone sidebar.** Choose `Downloads` at 375 px. Run `pw resize 375 720`, `pw click "role=button[name='Toggle Sidebar']"` and `pw click "role=link[name='Downloads']"`. The snapshot holds the heading `Downloads` and no dialog.
- **Title.** Open the seeded video. Run `pw goto "$base/videos/e2ePlay0001"`. The page title is `Playable smoke video - savetube`.
- **Failed load.** Install `error` and open Home in one script, and wait for `[data-slot=load-notice]` to hold text. It names the missing data once, the sidebar label reads `Channels` without a count, and the page holds no `Loading`.
- **Recovery.** Install `demo` in the same session, without a reload. The notice goes and the cards show within 20 s.
- **Rows.** Install `worst`, open `/encode` at 320 px, and choose `Failure details of` a failed row. The button's `aria-expanded` turns `true` and the log shows under the row. It stays open after `pw resize 1280 900`, where the lists are tables.
- **Proof.** Run `pw screenshot --filename=shell/<n>-<name>.png` after each step.

## Gotchas

- A failed load shows only after its quick retries, about 3 s after the page opens.
- `make e2e-smoke` checks each sub-feature with API answers of its own.
