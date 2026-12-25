# UI overhaul

Status: doing

## Goal

Every screen tells the user what happens next, keeps what the user typed or chose, and shows its state and actions at every width from 320 to 2560 px. Done when each item below holds in a seeded instance, checked by hand through the `verify-savetube` skill at 375, 1280, 1440 and 1920 px with the demo and the worst-case data, and lint, typecheck, the backend suite, and `e2e/run.sh` pass on main.

## Inputs

- Approved mockups, current against proposed, on this Mac: `~/.cache/savetube-ui-proposal/index.html` (items A-D and 1-6) and `pc.html` (items P1-P13). They fix content and order. Font, spacing, and components come from the existing UI. Where a mockup and this plan differ, this plan wins.
- `docs/plans/ui-overhaul/fixtures.js`: worst-case, empty, error, and loading API answers for a `pw run-code` script.
- The browser session of `pw` can close by itself between or during commands. Open it again and repeat the step. The cause is not known.

## Why failures look noisy

Polls queue a failed archive again by themselves, first at each poll and then after a long wait (`savetube/poll.py`, `_given_up`). That covers only a video that an enabled, archiving source still lists and whose title passes the words. A members-only video without a member cookie profile fails again on any retry. An interrupted run resumes by itself. Nothing repeats a failed replace the user picked, or a failed encode. The UI shows none of this and puts `Retry` and `Dismiss` on every failed row.

## Items

### API

- A job carries what happens next: it resumes, the next poll retries it, a later date retries it, it needs a member cookie profile, or nothing retries it. The backend decides, and the UI only words it.
- `GET /api/videos` sorts by size and by duration, next to upload date.

### Buttons (A-D)

- Failed row: the reason and the next event as text. `Retry now` shows only where a retry can help and none comes soon: the automatic retry waits for a later date, or nothing retries the job. `Requeue` on a failed encode stays.
- Downloads: no `Retry all failed`. `Dismiss` sits in the opened row. `Hide resolved` becomes a choice in the State menu, hidden by default.
- Home, Needs attention: only what the user must act on or know was lost, one line per cause with the action to take. A failure that a poll or a resume handles shows on Downloads only.
- Home, storage table: sorting by header stays. The Columns menu, rows per page, and pager go: the first 10 rows, then one control that shows all.
- Lists carry no YouTube icon links. The video page and the channel page keep theirs.
- Settings: no second `Pause downloads` and no Re-encoding section.
- `Probe now` shows in the opened Formats card. `Poll now` on a waiting source shows after an error.

### Shell and shared parts

- 1: the block notices leave the header row for a line of their own under it. The title and the pause control stay in the viewport at 320 px, and no page scrolls sideways, with a long channel name too.
- 2: the mobile sidebar closes when a destination is chosen.
- 5: a failed load says once per page what could not load, tries again by itself, and has no `Retry` button. An unknown count is not shown as 0, and no text says "Loading" after an error.
- P9: a page change in a list starts at the top of that list, and the column header stays visible while the list scrolls.
- P10: the document title names the video, channel, or page before `savetube`.
- P11: the collapsed sidebar stays collapsed after a reload.

### Lists on a phone (3)

Downloads, Videos, Encode, and Live show stacked rows instead of a table at phone width: title, then state with reason or time, then the action. One shared pattern for all four.

### Screens

- 4a: the channel's pause control says that it stops queuing new videos and that queued ones still download. Its behavior stays.
- 6: Home's chart uses daily bars and a value axis with units, and its caption follows the chosen range at every width.
- P1, Videos: State sits beside the title and is blank for a complete video. State filter, sorting by upload date, size, and duration. Codec, resolution, bitrate, and format become one Quality column, and their filters move into one Quality control. State stays visible at 1280 px, and a long channel name is cut with its full text on hover.
- P2, video page: a wide and a narrow player, switched by a control on the player's edge as on YouTube. Narrow puts the title, verification, quality, size, and upgrade beside the player. Wide gives the player the full content width and puts them under it. The choice holds for every video until the user changes it, across reloads and browser restarts, and nothing resets it: store it in `localStorage`, as `lib/subtitles.ts` does, because a cookie expires. Without a stored choice the page opens narrow. Below the width that fits two columns the control is absent and the stored choice stays.
- P3, Settings: a save bar shows only while a value differs from the stored one, with Discard and Save. Leaving with unsaved changes asks first, by link, back, or tab close. The saved note goes at the next edit. Forms keep a readable width.
- P4, channel page: the three settings sections move from the Downloads tab to a Settings tab.
- P5, Encode: summary, then queue, then finished. The settings fold into one line that shows the switch and the values.
- P6, P7: search on Videos and on a channel page filters while typing and lives in the URL, so back restores it (vault `practices/frontend/state-placement.md#url-state`).
- P8: the video page's back link returns to the list the user came from with its filters, and to Videos when there is none.
- P12: a keyboard can open a failed row, through a button that announces whether it is open.
- P13, Live: the next 5 scheduled streams, then one control that shows the rest.

## Order

Work runs through the `orchestrate` skill. Steps 1 and 2 can run side by side. Steps 3-6 start after both have merged, and can run side by side.

1. API: the API section above, the regenerated types (`make api-types`), and backend tests, including Needs attention.
2. Shell and shared parts, plus the stacked-row pattern that Downloads, Videos, Encode, and Live use.
3. Jobs: Downloads, the channel's job list, and Live, with A, P12, P13, and their part of 3.
4. Home: B, C, 6, and the waiting-sources card.
5. Videos and the video page: P1, P2, P6, P8, and `Probe now`.
6. Channel page, Settings, and Encode: 4a, P3, P4, P5, P7, and the rest of the button items.
7. Check the whole on main against the goal, and hand the user the result.

`e2e/smoke.py` is shared: it asserts buttons that steps 3, 5, and 6 change. The `verify-savetube` feature file of a screen changes in the step that changes the screen.

## Stops

- A release. It deploys to production and waits for the user's request.
- A layout that departs from the approved mockups in what a screen shows or in which order.
