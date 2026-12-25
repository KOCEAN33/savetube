# Settings

The Settings page holds the global title words, the default subtitle language, the download limits, and the membership results. A user changes a value, sees a save bar with the number of unsaved changes, and saves or discards them. Leaving with unsaved changes asks first.

## Sub-features

- `settings-limits-read` shows the stored limits in the form.
- `settings-bar` shows the save bar only while a value differs from the stored one, and counts the changes.
- `settings-limits-save` stores a changed limit, and says so until the next edit.
- `settings-leave` asks before a link, back, a reload, or a closed tab drops unsaved changes.
- `settings-save-failed` keeps the values and shows the error at the bar.
- `settings-merge` applies only the user's changes to what is stored at the save, so a word added on another device stays.
- `settings-session` covers the page with the login wall when the session ends, and gives it back with the unsaved values after a login in another tab.

## How to get to it (user POV)

- Choose `Settings` in the sidebar.
- Open `/settings`.

## Driving it with pw

Preconditions:

- A fresh seed: downloads at once is 2.
- A browser session is open: `pw open "$base/" --browser=chrome`.

- **Sidebar entry.** Choose `Settings`. Run `pw click "role=link[name='Settings']"`. The page URL ends in `/settings`.
- **Baseline.** Run `pw snapshot "form:has(#dl-concurrent)" --filename=settings/1-before.yml`. `Downloads at once` reads `2`, `Speed per download` reads `5`, `Downloads per day` reads `20`, and the form has no `Save` button.
- **Change.** Type 3 into `Downloads at once`. Run `pw fill "#dl-concurrent" "3"` and `pw snapshot "[data-slot=save-bar]"`. The bar reads `1 unsaved change` and holds `Discard` and `Save`.
- **Change back.** Run `pw fill "#dl-concurrent" "2"`. The page holds no `[data-slot=save-bar]`. Type 3 again.
- **Leave.** Choose `Downloads` in the sidebar. Run `pw click "role=link[name='Downloads']"`. A dialog `Leave without saving?` opens. Run `pw click "role=button[name='Keep editing']"`. The page URL ends in `/settings`, and `Downloads at once` reads `3`.
- **Save.** Choose `Save`. Run `pw click "form:has(#dl-concurrent) >> button[type=submit]"`, then `pw requests --filter="/api/download-settings" > "$RUN/evidence/settings/2-put-request.txt"`. The file holds a `[PUT]` line with `[200]`, and the bar reads `Saved.`
- **Second view.** Load the page again. Run `pw reload` and `pw snapshot "form:has(#dl-concurrent)" --filename=settings/3-after.yml`. No dialog opens, and `Downloads at once` reads `3`.
- **Stored value.** Run `curl -fsS "$base/api/download-settings" > "$RUN/evidence/settings/4-stored.json"`. The file holds `"max_concurrent":3`.
- **Proof.** Run `pw screenshot --full-page --filename=settings/5-after.png`.

## Gotchas

- The title words and the limits are two forms, each with its own save bar. Scope a click to the form that holds `#dl-concurrent`.
- A reload or a closed tab with unsaved changes opens the browser's own dialog, which holds the next `pw` command until `pw dialog-accept` or `pw dialog-dismiss`.
- A word typed into `Include words` or `Exclude words` shows in the save bar only after `Add`, but leaving asks about it before that too.
- The subtitle language saves at once, in the browser, and has no save bar.
- `make e2e-smoke` checks `settings-leave` on each way out, `settings-save-failed` with a failing API, `settings-merge`, and `settings-session` with an API that answers 401. The instance skips the login, so a real session end has no recipe. Title words, the window, and the cookie profile have no recipe.
