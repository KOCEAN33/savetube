# Videos

The Videos page lists every known video but the deleted ones: a table from 1280 px, stacked rows below. A user searches it while typing, narrows it by type, channel, state or quality, sorts it by upload date, duration or size, and opens a video from its row. All of that lives in the URL.

## Sub-features

- `videos-list` shows one row per video with its state beside the title, blank for a complete video.
- `videos-search` filters by title while typing, and the back button brings the text back.
- `videos-channel` filters by channel.
- `videos-state` filters by state.
- `videos-quality` filters by codec, resolution, Premium and audio codec from one menu.
- `videos-sort` sorts by a column header, or by `Sort` beside the stacked rows.
- `videos-open` opens the video page from a cell outside the title link.
- `videos-rows` shows stacked rows below 1280 px.

## How to get to it (user POV)

- Choose `Videos` in the sidebar.
- Choose a type in the storage table on Home.
- Open `/videos`, with any of `q`, `type`, `channel_name`, `state`, `vcodec`, `height`, `premium`, `acodec`, `order` and `page` in the query.

## Driving it with pw

Preconditions:

- A browser session is open: `pw open "$base/" --browser=chrome`.

- **Sidebar entry.** Choose `Videos` at 1280 px. Run `pw resize 1280 900` and `pw click "role=link[name='Videos']"`. The page URL ends in `/videos`.
- **Baseline.** Run `pw snapshot "role=table" --filename=videos/1-all.yml`. The table holds links to `/videos/e2ePlay0001` and `/videos/e2eOther001`. "Downloading upload" reads `downloading 42%`, "Broken upload" reads `failed`, and the State cell of "Playable smoke video" is empty.
- **Search.** Type into `Search titles`. Run `pw click "role=textbox[name='Search titles']"` and `pw type "other channel"`. Without Enter the page URL ends in `q=other+channel` and the one row is "Other channel upload".
- **Search kept.** Open the row and go back. Run `pw click "role=link[name='Other channel upload']"` and `pw go-back`. The box holds `other channel` and the table still has one row.
- **Channel filter.** Load the unfiltered list, open `Channel` and choose `E2E Other`. Run `pw goto "$base/videos"`, `pw click "role=combobox[name='Channel']"` and `pw click "role=option[name='E2E Other']"`. The page URL holds `channel_name=E2E+Other`, and the first column header reads `Title (1)`.
- **State filter.** Load the unfiltered list, open `State` and choose `failed`. Run `pw goto "$base/videos"`, `pw click "role=combobox[name='State']"` and `pw click "role=option[name='failed']"`. The page URL holds `state=failed` and every row reads `failed`.
- **Quality filter.** Load the unfiltered list, open `Quality` and choose `H.264`. Run `pw goto "$base/videos"`, `pw click "role=button[name='Quality']"`, `pw click "role=menuitemradio[name='H.264']"` and `pw press Escape`. The page URL holds `vcodec=h264`, the button reads `Quality: H.264`, and the one row is "Playable smoke video" with the cell `1080p30 H.264`.
- **Open from the row.** Choose the quality cell. Run `pw click "role=cell[name='1080p30 H.264']"`. The page URL ends in `/videos/e2ePlay0001`.
- **Sort.** Load the unfiltered list and choose the header `Size` twice. Run `pw goto "$base/videos"` and `pw click "role=button[name='Size']"` two times. The page URL holds `order=largest`, then `order=smallest`, and the header's `aria-sort` turns from `descending` to `ascending`.
- **Rows.** Run `pw resize 375 720` and `pw snapshot "role=list[name='Videos']" --filename=videos/2-rows.yml`. The page holds no table, and `Sort` stands beside the filters.
- **Proof.** Run `pw screenshot --full-page --filename=videos/3-rows.png`.

## Gotchas

- Only `e2ePlay0001` has stored stream facts, so any quality filter but `Other codecs` and `Not Premium` lists that video or none. The Quality cell of every other row is empty.
- The Quality menu stays open after a choice and covers the page. Press Escape before the next click.
- This recipe only reads, so it runs again on the same instance.
