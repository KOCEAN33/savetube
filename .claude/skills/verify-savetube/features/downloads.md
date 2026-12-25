# Downloads

The Downloads page shows the download running now, the queue in start order, and the finished jobs. A failed or interrupted job says why and what happens next. A user filters the finished jobs through the State menu, opens a row for its log and times, and retries or dismisses a failure.

## Sub-features

- `dl-running` shows the running download with its progress line.
- `dl-queue` lists queued archive and replace jobs, next first.
- `dl-next` says in each failed or interrupted row why it stopped and what happens next.
- `dl-filter` holds the State menu: one state or all, and `Hide resolved`, on by default. The URL holds both.
- `dl-details` opens a row, by its button or a click, for the full log, its channel and its times.
- `dl-retry` queues a failed job again, only where a retry helps and none comes soon.
- `dl-dismiss` takes a failure off the list, from its opened row.
- `dl-rows` shows both lists as stacked rows in a window under 1280 px.

## How to get to it (user POV)

- Choose `Downloads` in the sidebar.
- Open `/downloads`, with `?resolved=show` and `&state=failed` holding the two filters.
- The channel page's Downloads tab, `/channels/<id>?tab=downloads`, shows the same rows for one channel, without the menu and the channel names.

## Driving it with pw

Preconditions:

- A fresh seed: "Broken upload" failed three times and has not been retried. The seed holds one job per `next` event of `GET /api/jobs`: "Waiting upload" `resumes`, "Flaky upload" `next_poll`, "Broken upload" `later` with a date, "Processing stream" `later` without one, "Members talk 12" and "Members talk 13" `needs_member`, "Unlisted upload" and the replace of "A short" `none`. Only `none` and `later` with a date offer `Retry now`.
- A browser session is open: `pw open "$base/" --browser=chrome`, then `pw resize 1280 900`.

- **Sidebar entry.** Choose `Downloads`. Run `pw click "role=link[name='Downloads']"`. The page URL ends in `/downloads`.
- **Baseline.** Run `pw snapshot "role=main" --filename=downloads/1-before.yml`. The file holds `Downloading upload` with `42.0%`, the heading `Queued (2), next first`, the text `replace 299`, a `button "Retry now"` in the rows "Broken upload", "A short", and "Unlisted upload" only, no `button "Dismiss"`, and no `Removed upload`. "Flaky upload" reads `Tries again at the next poll`, "Processing stream" `Tries again after the live ends`, and "Waiting upload" `Resumes by itself`.
- **Show resolved.** Open the State menu and clear `Hide resolved`. Run `pw click "role=button[name=/^State:/]"` and `pw click "role=menuitemcheckbox[name='Hide resolved']"`. The page URL holds `resolved=show`.
- **Filter by state.** Open the menu again and choose `failed`. Run `pw click "role=button[name=/^State:/]"` and `pw click "role=menuitemradio[name='failed']"`. The page URL ends in `/downloads?resolved=show&state=failed`.
- **Filtered state.** Run `pw snapshot "role=main" --filename=downloads/2-failed.yml`. The finished table holds failed rows only: three of "Broken upload", of which the newest has a `Retry now` button and the others read `Another job took over`, and one "Removed upload", which reads `Gone from YouTube` and has none.
- **Open by keyboard.** Focus the details button of the newest "Broken upload" and press Enter. Run `pw run-code "async page => { await page.getByRole('button', { name: 'Details of Broken upload' }).first().press('Enter') }"` and `pw snapshot "role=main" --filename=downloads/3-opened.yml`. The button is `[expanded]`, and the row under it holds the log, the link `E2E Main`, the queued, started and finished times, and `button "Dismiss"`.
- **Retry.** Choose `Retry now` in the "Broken upload" row. Run `pw click "role=row[name=/Broken upload.*Retry now/] >> role=button[name='Retry now']"`, then `pw requests --filter="/api/jobs/[0-9]+/retry" > "$RUN/evidence/downloads/4-retry-request.txt"`. The file holds one `[POST]` line with `[200]`.
- **After retry.** Run `pw snapshot "role=main" --filename=downloads/5-after-retry.yml`. Every "Broken upload" row reads `Another job took over`, none holds a `button "Retry now"`, and the heading reads `Queued (3), next first`.
- **Dismiss.** Load `/downloads`, open "Unlisted upload" and choose `Dismiss`. Run `pw goto "$base/downloads"`, `pw click "role=button[name='Details of Unlisted upload']"` and `pw click "role=button[name='Dismiss']"`. The row goes, the focus is on `Details of Flaky upload`, and `pw requests --filter="/api/attention/dismiss"` holds one `[POST]` line with `[204]`.
- **Second view.** Run `pw snapshot "role=main" --filename=downloads/6-queued.yml`. "Broken upload" is a row of the queued table, above the heading of the finished jobs.
- **Stored value.** Run `curl -fsS "$base/api/jobs?state=queued" > "$RUN/evidence/downloads/7-queued.json"`. One job has `"video_id": "e2eFail0001"`, `"kind": "archive"` and `"attempts": 0`.
- **Narrow window.** Run `pw resize 1279 720`, then `pw resize 375 720`. At both widths the page holds the lists `Queued` and `Finished` and no table.
- **Proof.** Run `pw screenshot --full-page --filename=downloads/8-queued.png` and `pw console error > "$RUN/evidence/downloads/9-console.txt"`. The console file reads `Errors: 0`.

## Gotchas

- The retried job stays queued, because no worker runs. Proof that a retried download finishes belongs to `backend/tests/test_e2e.py`.
- After the retry the failed job is no longer its video's newest, so its row loses the `Retry now` button. A second click needs a fresh instance.
- The State menu closes on each choice, so two filters take two openings.
- `Pause downloads` has no recipe.
