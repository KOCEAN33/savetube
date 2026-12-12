"""Frontend behavior rules, one Playwright check per rule, against a running
savetube with a seeded database. run.sh runs it after smoke.py on the same
instance, so the smoke's writes (a retried failure, a saved setting) are in place.

Run: uvx --with playwright python -I ui_rules.py <base url> <manifest path>
The manifest comes from seed.py. Exits 1 when any check fails.

Each check is named for the rule it holds and opens its pages in a fresh browser
context. It fails on a console error, an uncaught page error, an /api response
of 400 or more the check does not expect, or an external request other than an
image, which gets a 1x1 PNG. The scheduler does not run, so a check that needs
its answer fulfils that request in the browser instead.

A refetch rule runs on Playwright's fake clock: the check pauses the clock once
the page has loaded, then counts the requests a span of fake time fires.
"""

import base64
import json
import re
import sys
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from playwright.sync_api import Locator, Page, Request, Route, expect, sync_playwright

BASE = sys.argv[1].rstrip("/")
MANIFEST = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
MAIN = MANIFEST["channel_id"]
OTHER = MANIFEST["other_channel_id"]
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)
TIMEOUT_MS = 15_000
# The browser's zone, so the expected short times come out the same.
ZONE = "Asia/Seoul"
TZ = ZoneInfo(ZONE)
RUNNING_MS = 3_000
IDLE_MS = 15_000
# The API refuses a write without it, as a CSRF guard.
API_HEADERS = {"X-Requested-With": "savetube"}
OTHER_CHANNELS_HINT = (
    "A video downloads once. It is stored under its uploader's channel folder and shows "
    "on this channel's page."
)
expect.set_options(timeout=TIMEOUT_MS)


def path_of(url: str) -> str:
    return urlsplit(url).path


def query_of(url: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(url).query)


def is_api(url: str) -> bool:
    return url.startswith(BASE + "/api/")


def settle(page: Page) -> None:
    page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)


def short_time(iso: str) -> str:
    """The time form frontend.md:17 names: HH:mm today, MM/DD HH:mm this year,
    YYYY/MM/DD HH:mm before."""
    d = datetime.fromisoformat(iso).astimezone(TZ)
    now = datetime.now(TZ)
    if d.date() == now.date():
        return d.strftime("%H:%M")
    if d.year == now.year:
        return d.strftime("%m/%d %H:%M")
    return d.strftime("%Y/%m/%d %H:%M")


def section(page: Page, title: str) -> Locator:
    return page.locator("section").filter(has=page.get_by_role("heading", name=title, exact=True))


def folded(page: Page, title: str) -> Locator:
    """A channel page section that folds under its title button."""
    return page.locator("section").filter(has=page.get_by_role("button", name=title, exact=True))


def card(page: Page, title: str) -> Locator:
    return page.locator("[data-slot=card]").filter(
        has=page.locator("[data-slot=card-title]", has_text=re.compile(f"^{re.escape(title)}$"))
    )


def jobs_request(*, kind: list[str], state: list[str], **extra: str) -> Callable[[str], bool]:
    """Matches a GET /api/jobs URL with exactly these kinds and states."""

    def match(url: str) -> bool:
        if path_of(url) != "/api/jobs":
            return False
        q = query_of(url)
        if sorted(q.get("kind", [])) != sorted(kind) or sorted(q.get("state", [])) != sorted(state):
            return False
        return all(q.get(k) == [v] for k, v in extra.items())

    return match


def empty_list(route: Route) -> None:
    route.fulfill(status=200, content_type="application/json", body="[]")


def pause_clock(page: Page) -> None:
    page.clock.pause_at(page.evaluate("Date.now()") + 100)


def hits(page: Page, match: Callable[[str], bool], ms: int) -> int:
    """Requests matching `match` while the paused fake clock runs `ms`."""
    seen: list[str] = []

    def count(r: Request) -> None:
        if match(r.url):
            seen.append(r.url)

    page.on("request", count)
    # One second at a time with real time between, so each due refetch starts
    # once the one before has answered instead of joining it.
    for _ in range(ms // 1_000):
        page.clock.run_for(1_000)
        page.wait_for_timeout(150)
    page.wait_for_timeout(400)
    page.remove_listener("request", count)
    return len(seen)


def assert_refetch(page: Page, path: str, match: Callable[[str], bool], *, idle_mock: bool) -> str:
    """Loads `path` and holds the refetch rule: every RUNNING_MS while a download
    or recording runs, every IDLE_MS otherwise. With `idle_mock` the running
    list answers empty, which is the idle case."""
    if idle_mock:
        page.route(lambda url: match(url), empty_list)
    page.clock.install()
    with page.expect_response(lambda r: match(r.url)):
        page.goto(BASE + path)
    pause_clock(page)
    settle(page)
    early = hits(page, match, 9_000)
    if not idle_mock:
        assert early >= 3, f"{early} refetches in 9 s while running, expected one per 3 s"
        return f"{early} refetches in 9 s while running"
    assert early == 0, f"{early} refetches in 9 s while idle, expected none before 15 s"
    late = hits(page, match, 7_000)
    assert late >= 1, "no refetch by 16 s while idle"
    return f"idle: none in 9 s, {late} by 16 s"


def youtube_link_rules(scope: Locator) -> int:
    """Every watch or channel link to YouTube in `scope` opens a new tab with
    rel="noopener noreferrer". Returns how many it read."""
    links = scope.locator(
        "a[href^='https://www.youtube.com/watch'], a[href^='https://www.youtube.com/channel/']"
    )
    n = links.count()
    for i in range(n):
        a = links.nth(i)
        assert a.get_attribute("target") == "_blank", a.get_attribute("href")
        rel = set((a.get_attribute("rel") or "").split())
        assert {"noopener", "noreferrer"} <= rel, f"{a.get_attribute('href')} rel={rel}"
    return n


# frontend.md:8
def sidebar_lists_pages_then_tracked_channels_by_name(page: Page) -> str:
    page.goto(BASE + "/channels")
    expect(page).to_have_url(BASE + "/")
    groups = page.locator("[data-slot=sidebar-content] [data-slot=sidebar-group]")
    expect(groups.nth(0).get_by_role("link")).to_have_text(
        ["Home", "Live", "Videos", "Downloads", "Encode", "Settings"]
    )
    channels = groups.nth(1)
    expect(channels.locator("[data-slot=sidebar-group-label]")).to_have_text("Channels (3)")
    items = channels.locator("[data-slot=sidebar-menu-item]")
    # Sorted by name, though Alpha E2E was stored last.
    expect(items.get_by_role("link")).to_have_text(
        [re.compile(r"Alpha E2E$"), re.compile(r"E2E Main$"), re.compile(r"E2E Other$")]
    )
    settle(page)
    for i in range(items.count()):
        item = items.nth(i)
        href = item.get_by_role("link").get_attribute("href") or ""
        channel_id = href.removeprefix("/channels/")
        assert href.startswith("/channels/UC"), href
        expect(item.locator("[data-slot=avatar]")).to_have_count(1)
        stored = page.request.get(
            f"{BASE}/api/videos",
            params={"listed_by": channel_id, "state": "complete", "limit": 1},
        ).json()["total"]
        expect(item.locator("[data-slot=sidebar-menu-badge]")).to_have_text(f"{stored:,}")
    search = page.get_by_role("searchbox", name="Filter channels")
    search.fill("@e2eoth")
    expect(items.get_by_role("link")).to_have_text([re.compile(r"E2E Other$")])
    search.fill("main")
    expect(items.get_by_role("link")).to_have_text([re.compile(r"E2E Main$")])
    search.fill("")
    channels.get_by_role("button", name="Add channel").click()
    expect(page.get_by_role("dialog", name=re.compile("^Add channel"))).to_be_visible()
    return "6 pages, 3 channels by name with counts, filter by name and handle, + opens the modal"


# frontend.md:14
def live_recording_now_shows_progress_without_percent(page: Page) -> str:
    recorders = {"available": True, "recorders": []}

    def pods(route: Route) -> None:
        route.fulfill(status=200, content_type="application/json", body=json.dumps(recorders))

    page.route(f"{BASE}/api/pods", pods)
    page.goto(BASE + "/live")
    row = section(page, "Recording now").locator("li")
    expect(row).to_have_count(1)
    vid = MANIFEST["recording_video_id"]
    expect(row.get_by_role("link", name="Live right now")).to_have_attribute(
        "href", f"/videos/{vid}"
    )
    expect(row.locator(f"a[href='https://www.youtube.com/watch?v={vid}']")).to_have_count(1)
    expect(row.get_by_role("link", name="E2E Main", exact=True)).to_have_attribute(
        "href", f"/channels/{MAIN}"
    )
    text = row.inner_text()
    for part in (r"\d+ MiB so far", r"[\d.]+ MiB/s", r"started \d", r"scheduled \d", r"elapsed \d"):
        assert re.search(part, text), f"{part!r} missing from {text!r}"
    assert "%" not in text, text
    # No recorder Job: the recording can lose a stretch.
    expect(row.locator("[data-slot=badge]")).to_have_text(["no recorder Job"])
    settle(page)
    job_id = page.request.get(
        f"{BASE}/api/jobs", params={"kind": "record", "state": "running"}
    ).json()[0]["id"]
    recorders["recorders"] = [
        {
            "job_id": job_id,
            "video_id": vid,
            "name": f"savetube-recorder-{job_id}",
            "status": "running",
            "pod_phase": "Running",
            "restarts": 0,
            "started_at": None,
        }
    ]
    page.reload()
    expect(row).to_have_count(1)
    settle(page)
    expect(row.locator("[data-slot=badge]")).to_have_count(0)
    recorders["recorders"][0]["restarts"] = 1
    page.reload()
    expect(row.locator("[data-slot=badge]")).to_have_text(["pod Running, 1 retry"])
    settle(page)
    return "bytes, speed, times, no percent; badge only without a Job or on a retry"


# frontend.md:14
def live_recording_now_refetches_every_3_s_while_recording(page: Page) -> str:
    match = jobs_request(kind=["record"], state=["running"])
    return assert_refetch(page, "/live", match, idle_mock=False)


# frontend.md:14
def live_recording_now_refetches_every_15_s_while_idle(page: Page) -> str:
    match = jobs_request(kind=["record"], state=["running"])
    return assert_refetch(page, "/live", match, idle_mock=True)


# frontend.md:15
def live_scheduled_lists_live_now_first_then_by_start(page: Page) -> str:
    page.goto(BASE + "/live")
    rows = section(page, "Scheduled").locator("li")
    expect(rows).to_have_count(3)
    expect(rows.nth(0)).to_contain_text("live now")
    expect(rows.nth(0)).to_contain_text("Found live stream")
    expect(rows.nth(1)).to_contain_text("Sooner stream")
    expect(rows.nth(2)).to_contain_text("Upcoming stream")
    for i in range(3):
        row = rows.nth(i)
        expect(row.locator("a[href^='/videos/']")).to_have_count(1)
        expect(row.locator("a[href^='https://www.youtube.com/watch']")).to_have_count(1)
        expect(row.locator(f"a[href='/channels/{MAIN}']")).to_have_count(1)
    expect(rows.nth(1)).to_contain_text(re.compile(r"^\d\d:\d\d|^\d\d/\d\d \d\d:\d\d"))
    settle(page)
    return "live now, +2 h, +5 h, each with video, YouTube and channel links"


# frontend.md:17
def every_time_is_local_short_with_seconds_on_hover(page: Page) -> str:
    def finished(r) -> bool:
        return path_of(r.url) == "/api/jobs" and "succeeded" in query_of(r.url).get("state", [])

    shown: list[str] = []
    for fpage in (1, 2):
        with page.expect_response(finished) as resp:
            page.goto(f"{BASE}/downloads?resolved=show&fpage={fpage}")
        items = resp.value.json()
        table = section(page, "Finished").get_by_role("table")
        rows = table.locator("tbody tr")
        expect(rows).to_have_count(len(items))
        for i, job in enumerate(items):
            if not job["finished_at"]:
                continue
            cell = rows.nth(i).locator("td").last.locator("span[title]")
            shown.append(short_time(job["finished_at"]))
            expect(cell).to_have_text(shown[-1])
            assert re.search(r"\d:\d\d:\d\d", cell.get_attribute("title") or ""), (
                cell.get_attribute("title")
            )
        settle(page)
    forms = {len(s.split()) + s.count("/") for s in shown}
    # HH:mm is 1, MM/DD HH:mm 3, YYYY/MM/DD HH:mm 4.
    assert {3, 4} <= forms, f"the seed should show this year's and last year's forms: {shown}"
    return f"{len(shown)} finish times in {sorted(forms)} forms"


# frontend.md:18
def job_state_shows_attempt_count_past_one(page: Page) -> str:
    page.goto(BASE + "/downloads?resolved=show&state=failed")
    rows = section(page, "Finished").locator("tbody tr")
    expect(rows.filter(has_text="Broken upload").locator("td").nth(2)).to_contain_text("×3")
    expect(rows.filter(has_text="Removed upload").locator("td").nth(2)).not_to_contain_text("×")
    settle(page)
    return "×3 on the third attempt, nothing on the first"


# frontend.md:20
def every_profile_shows_its_account(page: Page) -> str:
    main = "main / vivi kikirara (@vivikikirara)"
    spare = "spare / account unknown"
    page.goto(BASE + "/settings")
    page.locator("#dl-cookie-profile").click()
    expect(page.get_by_role("listbox").get_by_role("option")).to_have_text(
        ["None (cookie-free)", main, spare]
    )
    page.keyboard.press("Escape")
    head = section(page, "Memberships").locator("thead th")
    expect(head).to_have_text(["Channel", main, spare])
    settle(page)
    page.goto(f"{BASE}/channels/{MAIN}?tab=downloads")
    folded(page, "Download settings").get_by_role("button", name="Download settings").click()
    expect(folded(page, "Download settings").get_by_text(main, exact=True)).to_be_visible()
    settle(page)
    return "profile select, Memberships columns and the channel list"


# frontend.md:22
def settings_links_re_encoding_after_download_limits(page: Page) -> str:
    page.goto(BASE + "/settings")
    expect(page.get_by_role("heading", name="Memberships")).to_be_visible()
    titles = page.locator("section h2").all_inner_texts()
    at = titles.index("Download limits")
    assert titles[at + 1] == "Re-encoding", titles
    section(page, "Re-encoding").get_by_role("link", name="Encode").click()
    expect(page).to_have_url(BASE + "/encode")
    settle(page)
    return "Re-encoding follows Download limits and opens /encode"


# frontend.md:23
def settings_memberships_table_per_channel_and_profile(page: Page) -> str:
    page.goto(BASE + "/settings")
    table = section(page, "Memberships").get_by_role("table")
    rows = table.locator("tbody tr")
    expect(rows).to_have_count(2)
    main_row = rows.filter(has_text="E2E Main")
    other_row = rows.filter(has_text="E2E Other")
    expect(main_row.locator("td")).to_have_text(
        ["E2E Main", re.compile(r"^member\s*\d"), "not checked"]
    )
    expect(other_row.locator("td")).to_have_text(
        ["E2E Other", "not checked", re.compile(r"^not a member\s*\d")]
    )
    expect(main_row.get_by_role("link", name="E2E Main")).to_have_attribute(
        "href", f"/channels/{MAIN}"
    )
    expect(rows.filter(has_text="Alpha E2E")).to_have_count(0)
    settle(page)
    return "a row per checked channel, a column per profile"


# frontend.md:24
def header_pause_switch_confirms_pause_and_resumes_at_once(page: Page) -> str:
    def put(r) -> bool:
        return path_of(r.url) == "/api/download-settings/paused" and r.method == "PUT"

    header = page.locator("header").first
    for path in (
        "/",
        "/live",
        "/videos",
        "/downloads",
        "/encode",
        "/settings",
        f"/channels/{MAIN}",
        f"/videos/{MANIFEST['video_id']}",
    ):
        page.goto(BASE + path)
        expect(header.get_by_role("button", name="Pause downloads")).to_be_visible()
    settle(page)
    page.goto(BASE + "/settings")
    limits = section(page, "Download limits")
    pause_box = limits.get_by_role("button", name="Pause downloads").bounding_box()
    first_field = limits.locator("#dl-concurrent").bounding_box()
    assert pause_box and first_field and pause_box["y"] < first_field["y"], (
        "pause not above the limits"
    )
    sent: list[str] = []
    page.on("request", lambda r: put(r) and sent.append(r.post_data or ""))
    header.get_by_role("button", name="Pause downloads").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    assert sent == [], "pause sent before the confirmation"
    with page.expect_response(lambda r: put(r.request)):
        dialog.get_by_role("button", name="Pause downloads").click()
    expect(header.get_by_text("Downloads paused")).to_be_visible()
    with page.expect_response(lambda r: put(r.request)):
        header.get_by_role("button", name="Resume").click()
    expect(header.get_by_role("button", name="Pause downloads")).to_be_visible()
    assert [json.loads(b)["paused"] for b in sent] == [True, False], sent

    # A pause from another tab shows within the 15 s refetch.
    page.clock.install()
    page.reload()
    expect(header.get_by_role("button", name="Pause downloads")).to_be_visible()
    pause_clock(page)
    settle(page)
    assert page.request.put(
        f"{BASE}/api/download-settings/paused", data={"paused": True}, headers=API_HEADERS
    ).ok
    page.clock.run_for(IDLE_MS + 500)
    # The query library notifies on a timer, so the clock runs on for the render.
    page.clock.resume()
    expect(header.get_by_text("Downloads paused")).to_be_visible()
    assert page.request.put(
        f"{BASE}/api/download-settings/paused", data={"paused": False}, headers=API_HEADERS
    ).ok
    return "on 8 pages, confirm before pause, resume at once, another tab's pause shows"


# frontend.md:25
def header_shows_youtube_and_profile_blocks(page: Page) -> str:
    def settings(r) -> bool:
        return path_of(r.url) == "/api/download-settings"

    with page.expect_response(settings) as resp:
        page.goto(BASE + "/")
    until = resp.value.json()["blocked_until"]
    header = page.locator("header").first
    block = header.locator("[data-slot=badge]").filter(has_text="YouTube block until")
    expect(block).to_have_text(f"YouTube block until {short_time(until)}")
    expect(block).to_have_attribute("title", re.compile("Archive downloads wait until"))
    refused = header.locator("[data-slot=badge]").filter(has_text="refused until")
    expect(refused).to_have_text(re.compile(r"^spare refused until \d"))
    expect(refused).to_have_attribute("title", re.compile(r"wait until .*cookie file changes"))
    settle(page)

    page.clock.install()
    page.reload()
    expect(block).to_be_visible()
    pause_clock(page)
    settle(page)
    n = hits(page, lambda url: path_of(url) == "/api/cookie-profiles", IDLE_MS + 500)
    assert n >= 1, "cookie profiles not refetched within 15 s"
    return "YouTube block and spare's refusal, with what waits on hover"


# frontend.md:26
def user_menu_holds_only_log_out(page: Page) -> str:
    page.goto(BASE + "/")
    page.locator("[data-slot=sidebar-footer]").get_by_role("button").click()
    menu = page.get_by_role("menu")
    expect(menu).to_be_visible()
    expect(menu.get_by_role("menuitem")).to_have_text(["Log out"])
    expect(menu).not_to_contain_text("E2E")
    settle(page)
    return "one item, no name or email"


# frontend.md:27
def create_form_opens_in_a_large_centred_modal(page: Page) -> str:
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(BASE + "/")
    page.get_by_role("button", name="Add channel").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    settle(page)
    box = dialog.bounding_box()
    assert box, "no dialog box"
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    assert abs(cx - 720) <= 2 and abs(cy - 450) <= 2, f"dialog centred at {cx},{cy}"
    assert box["width"] >= 900 and box["height"] >= 600, f"dialog {box['width']}x{box['height']}"
    expect(page.locator("[data-slot=sheet-content]")).to_have_count(0)
    return f"{box['width']:.0f}x{box['height']:.0f} in the middle"


# frontend.md:28
def youtube_links_open_a_new_tab_without_opener(page: Page) -> str:
    counted = 0
    page.goto(BASE + "/downloads?resolved=show")
    expect(section(page, "Finished").locator("tbody tr").first).to_be_visible()
    settle(page)
    for name in ("Queued", "Finished"):
        rows = (
            page.locator("section")
            .filter(has=page.get_by_role("heading", name=re.compile(f"^{name}")))
            .locator("tbody tr")
        )
        for i in range(rows.count()):
            row = rows.nth(i)
            if row.locator("a[href^='/videos/']").count() == 0:
                continue
            # Icon links in a table carry a screen-reader label.
            watch = row.locator("a[href^='https://www.youtube.com/watch']")
            expect(watch).to_have_attribute("aria-label", re.compile("^Open .+ on YouTube$"))
            expect(row.locator("a[href^='https://www.youtube.com/channel/']")).to_have_count(1)
    counted += youtube_link_rules(page.locator("main"))
    for path in ("/live", "/videos", f"/videos/{MANIFEST['video_id']}", "/"):
        page.goto(BASE + path)
        expect(page.locator("a[href^='https://www.youtube.com/watch']").first).to_be_attached()
        settle(page)
        counted += youtube_link_rules(page.locator("main"))
    for tab in ("videos", "shorts"):
        page.goto(f"{BASE}/channels/{MAIN}?tab={tab}")
        tiles = page.locator("main li, main .grid > div").filter(has=page.locator("img"))
        expect(tiles.first).to_be_visible()
        settle(page)
        for i in range(tiles.count()):
            tile = tiles.nth(i)
            # The tile is one link, so the YouTube link sits beside it, never inside.
            expect(tile.locator("a a")).to_have_count(0)
            expect(tile.locator("a[href^='https://www.youtube.com/watch']")).to_have_attribute(
                "aria-label", re.compile("^Open .+ on YouTube$")
            )
        counted += youtube_link_rules(page.locator("main ul, main .grid"))
    return f"{counted} YouTube links"


# frontend.md:32
def home_sources_waiting_lists_sources_without_a_channel(page: Page) -> str:
    page.clock.install()
    with page.expect_response(lambda r: path_of(r.url) == "/api/sources") as resp:
        page.goto(BASE + "/")
    waiting = card(page, "Sources waiting")
    expect(waiting).to_be_visible()
    pause_clock(page)
    settle(page)
    first = page.locator("main [data-slot=card]").first
    expect(first.locator("[data-slot=card-title]")).to_have_text("Sources waiting")
    rows = waiting.locator("li")
    expect(rows).to_have_count(3)
    failed = rows.filter(has_text="PLe2eWaitFailed")
    summary = failed.locator("summary")
    expect(summary).to_have_text(re.compile(r"\.\.\.$"))
    assert len(summary.inner_text()) <= 120, summary.inner_text()
    expect(failed.get_by_role("button", name="Poll now")).to_be_visible()
    off = rows.filter(has_text="PLe2eWaitOff")
    expect(off).to_contain_text("Disabled, not polled")
    expect(off.get_by_role("button")).to_have_count(0)
    fresh = rows.filter(has_text="PLe2eWaitFirst")
    expect(fresh.get_by_role("button", name="Poll now")).to_be_visible()

    # A source that leaves the card refreshes the sidebar's channels.
    source_id = next(
        s["id"] for s in resp.value.json() if s["url"] == MANIFEST["waiting_source_url"]
    )
    assert page.request.delete(f"{BASE}/api/sources/{source_id}", headers=API_HEADERS).ok
    n = hits(page, lambda url: path_of(url) == "/api/channels", IDLE_MS + 5_000)
    page.clock.resume()
    expect(rows).to_have_count(2)
    assert n >= 1, "the sidebar channels were not refetched"
    return "first card; error cut to 120; disabled has no button; leaving refetches channels"


# frontend.md:41
def home_attention_lines_link_to_their_pages(page: Page) -> str:
    with page.expect_response(lambda r: path_of(r.url) == "/api/attention") as resp:
        page.goto(BASE + "/")
    items = resp.value.json()
    attention = card(page, "Needs attention")
    more = attention.get_by_role("button", name=re.compile(r"^Show \d+ more$"))
    if more.count():
        more.click()
    lines = attention.locator("li")
    expect(lines).to_have_count(len(items))
    settle(page)

    def line(kind_label: str, title: str) -> Locator:
        found = lines.filter(has=page.locator("[data-slot=badge]", has_text=kind_label)).filter(
            has=page.get_by_role("link", name=title, exact=True)
        )
        expect(found).to_have_count(1)
        return found

    enc = line("encode failed", "Past stream")
    expect(enc.get_by_role("link", name="Past stream")).to_have_attribute(
        "href", "/videos/e2eLive0001"
    )
    expect(enc).to_contain_text("E2E Main")
    detail = enc.get_by_text("result larger than its source", exact=True)
    expect(detail).to_have_attribute("title", "check: result 61000000 bytes over source 50000000")

    held = line("replace held", "Held stream")
    expect(held.get_by_role("link")).to_have_attribute(
        "href", f"/videos/{MANIFEST['held_video_id']}"
    )
    expect(held.get_by_text("-2.5 s, AV1 (398) + Opus (251)", exact=True)).to_be_visible()

    shorts = f"https://www.youtube.com/channel/{MAIN}/shorts"
    failing = line("poll failing", shorts)
    expect(failing.get_by_role("link")).to_have_attribute("href", f"/channels/{MAIN}")
    expect(failing).to_contain_text("HTTP Error 503")

    cookie = line("cookie signed out", "spare")
    expect(cookie.get_by_role("link")).to_have_attribute("href", "/settings")

    missed = line("recording failed", "Missed stream 0")
    expect(missed).to_contain_text("dvr off")
    return f"{len(items)} lines: video, channel and Settings targets with their details"


# frontend.md:43
def home_attention_shows_ten_then_more_and_hides_when_empty(page: Page) -> str:
    with page.expect_response(lambda r: path_of(r.url) == "/api/attention") as resp:
        page.goto(BASE + "/")
    total = len(resp.value.json())
    assert total > 10, f"the seed lists {total} items, the rule needs more than 10"
    attention = card(page, "Needs attention")
    lines = attention.locator("li")
    expect(lines).to_have_count(10)
    attention.get_by_role("button", name=f"Show {total - 10} more").click()
    expect(lines).to_have_count(total)
    # A block or a refused profile shows in the header, never as a line here.
    expect(
        attention.locator("[data-slot=badge]", has_text=re.compile("block|refused"))
    ).to_have_count(0)
    settle(page)

    page.clock.install()
    page.reload()
    expect(attention).to_be_visible()
    pause_clock(page)
    settle(page)
    n = hits(page, lambda url: path_of(url) == "/api/attention", IDLE_MS + 500)
    assert n >= 1, "attention not refetched within 15 s"

    page.route(f"{BASE}/api/attention", empty_list)
    page.clock.run_for(IDLE_MS + 500)
    page.clock.resume()
    expect(attention).to_have_count(0)
    return f"10 of {total}, Show {total - 10} more, refetched, gone when empty"


# frontend.md:44
def home_recording_line_shows_while_a_live_records(page: Page) -> str:
    page.goto(BASE + "/")
    open_live = page.get_by_role("link", name="Open Live")
    expect(open_live).to_have_attribute("href", "/live")
    line = page.locator("main div").filter(has=open_live).last
    expect(line).to_contain_text("1 live recording now:")
    expect(line).to_contain_text("Live right now")
    settle(page)
    open_live.click()
    expect(page).to_have_url(BASE + "/live")

    page.route(lambda url: jobs_request(kind=["record"], state=["running"])(url), empty_list)
    page.goto(BASE + "/")
    expect(card(page, "Downloads")).to_be_visible()
    settle(page)
    expect(page.get_by_role("link", name="Open Live")).to_have_count(0)
    return "count, titles and Open Live; hidden with nothing recording"


# frontend.md:47
def home_downloads_view_all_opens_downloads(page: Page) -> str:
    page.goto(BASE + "/")
    card(page, "Downloads").get_by_role("link", name="View all").click()
    expect(page).to_have_url(BASE + "/downloads")
    settle(page)
    return "View all -> /downloads"


# frontend.md:48
def home_downloads_refetch_every_3_s_while_running(page: Page) -> str:
    match = jobs_request(kind=["archive", "replace"], state=["running"])
    return assert_refetch(page, "/", match, idle_mock=False)


# frontend.md:48
def home_downloads_refetch_every_15_s_while_idle(page: Page) -> str:
    match = jobs_request(kind=["archive", "replace"], state=["running"])
    return assert_refetch(page, "/", match, idle_mock=True)


# frontend.md:51
def home_breakdown_rows_open_channel_and_type(page: Page) -> str:
    page.goto(BASE + "/")
    panel = page.get_by_role("tabpanel")
    row = panel.locator("tbody tr").filter(
        has=page.get_by_role("link", name="E2E Main", exact=True)
    )
    row.locator("td").nth(1).click()
    expect(page).to_have_url(f"{BASE}/channels/{MAIN}")
    settle(page)
    page.go_back()
    page.get_by_role("tab", name=re.compile("^By type")).click()
    typed = (
        page.get_by_role("tabpanel")
        .locator("tbody tr")
        .filter(has=page.get_by_role("link", name="shorts", exact=True))
    )
    typed.locator("td").nth(1).click()
    expect(page).to_have_url(f"{BASE}/videos?type=shorts")
    settle(page)
    return "a channel row opens its page, a type row the filtered Videos page"


def downloads_section(page: Page, prefix: str) -> Locator:
    return page.locator("section").filter(
        has=page.get_by_role("heading", name=re.compile(f"^{prefix}"))
    )


# frontend.md:57
def downloads_lists_page_ten_jobs_with_channel_column(page: Page) -> str:
    def queued(r) -> bool:
        return path_of(r.url) == "/api/jobs" and query_of(r.url).get("state") == ["queued"]

    with page.expect_response(queued) as resp:
        page.goto(BASE + "/downloads?resolved=show")
    total = int(resp.value.headers["x-total-count"])
    expect(page.get_by_role("heading", name=f"Queued ({total}), next first")).to_be_visible()
    finished = downloads_section(page, "Finished")
    rows = finished.locator("tbody tr")
    expect(rows).to_have_count(10)
    for name in ("Queued", "Finished"):
        expect(downloads_section(page, name).locator("thead th").nth(1)).to_have_text("Channel")
    settle(page)
    finished.get_by_role("navigation", name="Finished pages").get_by_role(
        "button", name="Page 2"
    ).click()
    expect(page).to_have_url(re.compile(r"[?&]fpage=2"))
    expect(rows.first).to_be_visible()
    assert rows.count() <= 10
    settle(page)
    page.reload()
    expect(finished.get_by_role("button", name="Page 2")).to_have_attribute("aria-current", "page")
    return f"queued title counts {total}, finished pages of 10 under fpage"


# frontend.md:58
def downloads_tables_line_up_and_channel_truncates(page: Page) -> str:
    page.goto(BASE + "/downloads?resolved=show")
    queued = downloads_section(page, "Queued").locator("thead th")
    finished = downloads_section(page, "Finished").locator("thead th")
    expect(finished.first).to_be_visible()
    expect(queued.first).to_be_visible()
    settle(page)
    for i in range(1, finished.count()):
        a, b = queued.nth(i).bounding_box(), finished.nth(i).bounding_box()
        assert a and b and abs(a["x"] - b["x"]) <= 1 and abs(a["width"] - b["width"]) <= 1, (
            f"column {i}: queued {a}, finished {b}"
        )
    link = (
        downloads_section(page, "Finished").locator(f"tbody td a[href='/channels/{OTHER}']").first
    )
    expect(link).to_have_attribute("title", "E2E Other")
    assert link.evaluate("e => getComputedStyle(e).textOverflow") == "ellipsis"
    page.goto(BASE + "/live")
    table = section(page, "Streams").get_by_role("table")
    expect(table).to_be_visible()
    assert table.evaluate("e => getComputedStyle(e).tableLayout") == "auto"
    settle(page)
    return "queued and finished columns line up, channel truncates, live table sizes to content"


# frontend.md:63
def downloads_page_refetches_every_3_s_while_running(page: Page) -> str:
    match = jobs_request(kind=["archive", "replace"], state=["running"])
    return assert_refetch(page, "/downloads", match, idle_mock=False)


# frontend.md:63
def downloads_page_refetches_every_15_s_while_idle(page: Page) -> str:
    match = jobs_request(kind=["archive", "replace"], state=["running"])
    return assert_refetch(page, "/downloads", match, idle_mock=True)


# frontend.md:71
def encode_rows_carry_their_actions_and_open_a_failure(page: Page) -> str:
    page.goto(BASE + "/encode")
    waiting = downloads_section(page, "Waiting")
    queued = waiting.locator("tbody tr").filter(has_text="Other channel upload")
    expect(queued.get_by_role("button")).to_have_text(["Cancel"])
    expect(queued.get_by_role("link", name="Other channel upload")).to_have_attribute(
        "href", "/videos/e2eOther001"
    )
    failed = waiting.locator("tbody tr").filter(has_text="Past stream")
    expect(failed.get_by_role("button")).to_have_text(["Requeue", "Dismiss"])
    expect(failed.locator("td").nth(2)).to_have_text("47.7 MiB → 58.2 MiB")
    expect(failed.locator("td").nth(3).locator("span[title]")).to_have_count(1)
    expect(failed.locator("td").nth(4).locator("span[title]")).to_have_count(1)
    settle(page)
    failed.locator("td").nth(2).click()
    log = waiting.get_by_text("check: result 61000000 bytes over source 50000000")
    expect(log).to_be_visible()
    expect(waiting.get_by_text("result larger than its source", exact=True)).to_be_visible()
    failed.locator("td").nth(2).click()
    expect(log).to_have_count(0)

    with page.expect_response(lambda r: path_of(r.url) == "/api/attention/dismiss"):
        failed.get_by_role("button", name="Dismiss").click()
    done = downloads_section(page, "Finished").locator("tbody tr").filter(has_text="Past stream")
    expect(done).to_contain_text("dismissed")
    expect(done.get_by_role("button")).to_have_text(["Requeue"])
    expect(waiting.locator("tbody tr").filter(has_text="Past stream")).to_have_count(0)
    settle(page)
    return (
        "Cancel on queued, Requeue and Dismiss on failed, reason opens, dismissed moves to Finished"
    )


SCAN = {
    "url": "https://www.youtube.com/@scanned",
    "channel_id": "UCe2eScannedChannel00004",
    "handle": "@scanned",
    "name": "Scanned Channel",
    "avatar_url": "https://yt3.ggpht.com/e2e-scanned-avatar",
    "tabs": {
        "videos": [
            {"video_id": "scanVid0001", "title": "Utawaku night"},
            {"video_id": "scanVid0002", "title": "Game stream"},
            {"video_id": "scanVid0003", "title": "Utawaku morning"},
        ],
        "shorts": None,
        "streams": [{"video_id": "scanLiv0001", "title": "Chatting live"}],
    },
    "playlists": [
        {
            "id": "PLe2eScanA",
            "title": "Songs",
            "url": "https://www.youtube.com/playlist?list=PLe2eScanA",
        },
    ],
    "memberships": [],
    "suggestions": [{"word": "Utawaku", "count": 2}],
}


def scanned_dialog(page: Page) -> Locator:
    """The add-channel modal after a scan the browser answers with SCAN."""
    page.route(
        f"{BASE}/api/channel-scan",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(SCAN)
        ),
    )
    page.goto(BASE + "/")
    page.get_by_role("button", name="Add channel").click()
    dialog = page.get_by_role("dialog")
    dialog.locator("#channel-url").fill(SCAN["url"])
    dialog.get_by_role("button", name="Scan").click()
    expect(dialog.get_by_text(SCAN["channel_id"])).to_be_visible()
    return dialog


def checkbox(scope: Locator, label: str) -> Locator:
    return scope.locator("label").filter(has_text=label).get_by_role("checkbox")


# frontend.md:79
def add_channel_choose_step_offers_other_channels_and_keep_all(page: Page) -> str:
    dialog = scanned_dialog(page)
    dialog.get_by_role("button", name="Next").click()
    keep_all = checkbox(dialog, "Download every video, ignoring title words")
    expect(keep_all).not_to_be_checked()
    tabs_box = dialog.get_by_text("Tabs", exact=True).bounding_box()
    keep_box = keep_all.bounding_box()
    assert tabs_box and keep_box and keep_box["y"] > tabs_box["y"], "keep_all is not below the tabs"
    other = checkbox(dialog, "Also download videos other channels uploaded to these playlists")
    expect(other).to_have_count(0)
    dialog.get_by_role("radio", name="All, including later ones").click()
    expect(other).to_be_checked()
    keep_all.click()
    steps = dialog.locator("ol li")
    expect(steps.nth(2)).to_have_text(re.compile(r"Title words \(skipped\)"))
    dialog.get_by_role("button", name="Next").click()
    expect(dialog.locator("#new-date-after")).to_be_visible()
    dialog.get_by_role("button", name="Back").click()
    expect(keep_all).to_be_checked()
    keep_all.click()
    expect(steps.nth(2)).not_to_contain_text("skipped")
    dialog.get_by_role("button", name="Next").click()
    expect(dialog.locator("#new-include")).to_be_visible()
    settle(page)
    return "other_channels starts checked with playlists; keep_all skips step 3 both ways"


# frontend.md:80
def add_channel_words_step_previews_titles_and_flags(page: Page) -> str:
    dialog = scanned_dialog(page)
    dialog.get_by_role("button", name="Next").click()
    dialog.get_by_role("radio", name="All, including later ones").click()
    dialog.get_by_role("button", name="Next").click()
    expect(checkbox(dialog, "Download every members-only video")).not_to_be_checked()
    expect(checkbox(dialog, "Ignore include words in this channel's playlists")).not_to_be_checked()
    expect(dialog.get_by_role("button", name="Include Utawaku")).to_be_visible()
    expect(dialog.get_by_text("Kept (4)")).to_be_visible()
    dialog.locator("#new-include").fill("Utawaku")
    dialog.locator("#new-include").press("Enter")
    expect(dialog.get_by_text("Kept (2)")).to_be_visible()
    expect(dialog.get_by_text("Filtered out (2)")).to_be_visible()
    settle(page)
    dialog.get_by_role("button", name="Back").click()
    dialog.get_by_role("radio", name="None").click()
    dialog.get_by_role("button", name="Next").click()
    expect(checkbox(dialog, "Download every members-only video")).to_be_visible()
    expect(checkbox(dialog, "Ignore include words in this channel's playlists")).to_have_count(0)
    return "flags start off, playlists_pass only with playlists, preview follows the words"


# frontend.md:88
def channel_header_shows_identity_stats_and_badges(page: Page) -> str:
    page.goto(f"{BASE}/channels/{MAIN}")
    head = page.locator("main h2", has_text="E2E Main").locator("xpath=ancestor::div[2]")
    expect(page.locator("header h1")).to_have_text("E2E Main")
    expect(head.locator("img")).to_have_attribute("src", "https://yt3.ggpht.com/e2e-main-avatar")
    handle = head.get_by_role("link", name="@e2emain")
    expect(handle).to_have_attribute("href", re.compile(f"^https://www.youtube.com/channel/{MAIN}"))
    expect(handle).to_have_attribute("target", "_blank")
    stats = head.locator("xpath=..").locator("dl dt")
    expect(stats).to_have_text(["Stored", "Size", "Sources", "Last poll"])
    badges = head.locator("xpath=..").locator("[data-slot=badge]")
    expect(badges).to_have_text(["recording lives", "1 failing"])
    settle(page)
    return "avatar, name, handle link, four stats, live and failing badges"


def channel_list(page: Page) -> Locator:
    return page.locator("main .rounded-lg.border").last


# frontend.md:90
def channel_tabs_page_thirty_and_reset_on_change(page: Page) -> str:
    page.goto(f"{BASE}/channels/{MAIN}")
    rows = channel_list(page).locator("ul > li")
    expect(rows).to_have_count(30)
    row = rows.filter(has_text="Playable smoke video")
    expect(row.locator("img")).to_have_attribute("src", re.compile(r"^https://i\.ytimg\.com/"))
    expect(row.get_by_role("link").first).to_have_attribute(
        "href", f"/videos/{MANIFEST['video_id']}"
    )
    expect(row).to_contain_text("2026-10-01")
    expect(row).to_contain_text("0:02")
    settle(page)
    listing = channel_list(page)
    listing.get_by_role("button", name="Page 2").click()
    expect(page).to_have_url(re.compile(r"[?&]page=2"))
    # The list renders the page before the next input, as a user sees it.
    expect(listing.get_by_text(re.compile(r"^31-\d+ of \d+$"))).to_be_visible()
    # A search change returns every list to page 1.
    page.get_by_role("searchbox", name="Search Videos").fill("Bulk")
    expect(page).not_to_have_url(re.compile(r"[?&]page="))
    expect(listing.get_by_text("Title (31)")).to_be_visible()
    listing.get_by_role("button", name="Page 2").click()
    expect(listing.get_by_text("31-31 of 31")).to_be_visible()
    expect(rows).to_have_count(1)
    page.get_by_role("button", name="Newest first").click()
    expect(page.get_by_role("button", name="Oldest first")).to_be_visible()
    expect(page).not_to_have_url(re.compile(r"[?&]page="))
    expect(rows).to_have_count(30)
    listing.get_by_role("button", name="Page 2").click()
    expect(listing.get_by_text("31-31 of 31")).to_be_visible()
    group = page.get_by_role("radiogroup", name="Channel section")
    group.get_by_role("radio", name=re.compile("^Shorts")).click()
    expect(page).not_to_have_url(re.compile(r"[?&]page="))
    # Each tab keeps its own search, and one sort serves every tab.
    expect(page.get_by_role("searchbox", name="Search Shorts")).to_have_value("")
    expect(page.get_by_role("button", name="Oldest first")).to_be_visible()
    tile = channel_list(page).locator("img").first
    expect(tile).to_be_visible()
    box = tile.bounding_box()
    assert box and abs(box["height"] / box["width"] - 16 / 9) < 0.05, f"short tile {box}"
    group.get_by_role("radio", name=re.compile("^Videos")).click()
    expect(page.get_by_role("searchbox", name="Search Videos")).to_have_value("Bulk")
    settle(page)
    return "30 rows a page, 9:16 shorts, per-tab search, one sort, page resets"


# frontend.md:92
def channel_downloads_tab_holds_settings_and_jobs(page: Page) -> str:
    page.goto(f"{BASE}/channels/{MAIN}?tab=downloads")
    for title in ("What to archive", "Title words", "Download settings"):
        expect(page.get_by_role("button", name=title, exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="Downloads", exact=True)).to_be_visible()
    folded(page, "Download settings").get_by_role("button", name="Download settings").click()
    expect(folded(page, "Download settings").get_by_text("Members-only access")).to_be_visible()
    settle(page)
    return "What to archive, Title words, Download settings with memberships, Downloads"


# frontend.md:93
def channel_avatar_loads_from_youtube_else_first_letter(page: Page) -> str:
    page.goto(f"{BASE}/channels/{MAIN}")
    items = page.locator("[data-slot=sidebar-content] [data-slot=sidebar-menu-item]")
    main = items.filter(has_text="E2E Main").locator("[data-slot=avatar]")
    expect(main.locator("img")).to_have_attribute("src", re.compile(r"^https://yt3\.ggpht\.com/"))
    other = items.filter(has_text="E2E Other").locator("[data-slot=avatar]")
    expect(other).to_have_text("E")
    expect(other.locator("img")).to_have_count(0)
    expect(page.locator("main [data-slot=avatar] img").first).to_have_attribute(
        "src", re.compile(r"^https://yt3\.ggpht\.com/")
    )
    settle(page)
    dialog = scanned_dialog(page)
    expect(dialog.locator("[data-slot=avatar] img")).to_have_attribute("src", SCAN["avatar_url"])
    # An image that never loads leaves the letter.
    page.route("https://yt3.ggpht.com/**", lambda route: None)
    page.goto(f"{BASE}/channels/{MAIN}")
    expect(page.locator("main [data-slot=avatar]").first).to_have_text("E")
    return "sidebar, header and scan load from yt3.ggpht.com; the letter stands in otherwise"


def open_section(page: Page, channel_id: str, title: str) -> Locator:
    page.goto(f"{BASE}/channels/{channel_id}?tab=downloads")
    sec = folded(page, title)
    toggle = sec.get_by_role("button", name=title, exact=True)
    # The open state is shared by every channel page, so it may be open already.
    expect(toggle).to_be_visible()
    if toggle.get_attribute("aria-expanded") == "false":
        toggle.click()
    return sec


def channel_patch(r) -> bool:
    return r.request.method == "PATCH" and path_of(r.url) == f"/api/channels/{MAIN}"


# frontend.md:94
def channel_word_flags_save_on_change(page: Page) -> str:
    sec = open_section(page, MAIN, "Title words")
    sent = {}
    for key, label in (
        ("members_all", "Download every members-only video"),
        ("playlists_pass", "Ignore include words in this channel's playlists"),
        ("keep_all", "Download every video, ignoring title words"),
    ):
        box = checkbox(sec, label)
        expect(box).to_be_enabled()
        expect(box).not_to_be_checked()
        with page.expect_response(channel_patch) as resp:
            box.click()
        assert resp.value.ok
        body = json.loads(resp.value.request.post_data or "{}")
        assert body[key] is True, body
        expect(box).to_be_checked()
        sent[key] = body[key]
        with page.expect_response(channel_patch):
            box.click()
        expect(box).not_to_be_checked()
    settle(page)
    return "each flag PATCHes at once: " + ", ".join(sent)


# frontend.md:95
def channel_download_settings_save_with_the_button(page: Page) -> str:
    sec = open_section(page, MAIN, "Download settings")
    sent: list[str] = []
    page.on("request", lambda r: r.method == "PATCH" and sent.append(r.url))
    sec.locator("#channel-format").click()
    page.get_by_role("option", name="Up to 720p").click()
    sec.locator("#channel-date-after").fill("2025-06-01")
    assert sent == [], "saved before Save"
    with page.expect_response(channel_patch) as resp:
        sec.get_by_role("button", name="Save").click()
    assert resp.value.ok
    body = json.loads(resp.value.request.post_data or "{}")
    assert body["format"] == "bv*[height<=720]+ba/b[height<=720]", body
    assert body["date_after"] == "2025-06-01", body
    settle(page)
    return "date cutoff and quality sent by Save only"


# frontend.md:96
def channel_membership_list_is_read_only(page: Page) -> str:
    sec = open_section(page, MAIN, "Download settings")
    item = sec.locator("li").filter(has_text="main / vivi kikirara (@vivikikirara)")
    expect(item).to_contain_text("member")
    expect(item).to_contain_text(re.compile(r"checked \d"))
    expect(
        item.locator("input, button, [role=checkbox], [role=switch], [role=combobox]")
    ).to_have_count(0)
    settle(page)
    return "profile, result and check time, no control"


# frontend.md:97
def channel_sections_start_folded_and_share_open_state(page: Page) -> str:
    page.goto(f"{BASE}/channels/{MAIN}?tab=downloads")
    titles = ("What to archive", "Title words", "Download settings")
    for title in titles:
        expect(page.get_by_role("button", name=title, exact=True)).to_have_attribute(
            "aria-expanded", "false"
        )
    page.get_by_role("button", name="Title words", exact=True).click()
    settle(page)
    page.goto(f"{BASE}/channels/{OTHER}?tab=downloads")
    expect(page.get_by_role("button", name="Title words", exact=True)).to_have_attribute(
        "aria-expanded", "true"
    )
    expect(page.get_by_role("button", name="What to archive", exact=True)).to_have_attribute(
        "aria-expanded", "false"
    )
    page.reload()
    expect(page.get_by_role("button", name="Title words", exact=True)).to_have_attribute(
        "aria-expanded", "true"
    )
    settle(page)
    return "folded at first; an opened section stays open on another channel and after reload"


OTHER_LABEL = "Also download videos other channels uploaded to these playlists"


# frontend.md:98
def channel_other_channels_checkbox_mixed_sets_every_source(page: Page) -> str:
    sec = open_section(page, MAIN, "What to archive")
    box = checkbox(sec, OTHER_LABEL)
    expect(box).to_have_attribute("aria-checked", "mixed")
    expect(sec.get_by_text(re.compile(r"Mixed: 1 of 2 playlist sources"))).to_be_visible()
    settle(page)
    patched: list[dict] = []
    page.on(
        "request",
        lambda r: (
            r.method == "PATCH"
            and path_of(r.url).startswith("/api/sources/")
            and patched.append(json.loads(r.post_data or "{}"))
        ),
    )
    box.click()
    expect(box).to_have_attribute("aria-checked", "true")
    expect(sec.get_by_text(re.compile(r"^Mixed:"))).to_have_count(0)
    settle(page)
    assert patched == [{"other_channels": True}] * 2, patched
    return "mixed with a count; a change PATCHes both playlist sources"


# frontend.md:99
def channel_other_channels_holds_the_first_playlist_choice(page: Page) -> str:
    sec = open_section(page, OTHER, "What to archive")
    box = checkbox(sec, OTHER_LABEL)
    expect(box).to_be_checked()
    box.click()
    expect(box).not_to_be_checked()
    settle(page)
    page.reload()
    expect(box).to_be_checked()
    box.click()
    with page.expect_request(
        lambda r: r.method == "POST" and path_of(r.url) == "/api/sources"
    ) as req:
        sec.get_by_role("button", name="Track all playlists").click()
    body = json.loads(req.value.post_data or "{}")
    assert body["other_channels"] is False and body["tabs"] == ["playlists"], body
    settle(page)
    return "starts checked, reload resets it, Track all playlists sends it"


# frontend.md:100
def channel_other_channels_hint_sits_under_the_checkbox(page: Page) -> str:
    for channel_id in (MAIN, OTHER):
        sec = open_section(page, channel_id, "What to archive")
        box = checkbox(sec, OTHER_LABEL).bounding_box()
        hint = sec.get_by_text(OTHER_CHANNELS_HINT, exact=True)
        expect(hint).to_be_visible()
        line = hint.bounding_box()
        assert box and line and line["y"] > box["y"], f"hint above the checkbox on {channel_id}"
        settle(page)
    return "the hint follows the checkbox with and without playlist sources"


# frontend.md:101
def channel_downloads_lists_running_queued_and_finished(page: Page) -> str:
    def dispatch(r) -> bool:
        q = query_of(r.url)
        return (
            path_of(r.url) == "/api/jobs"
            and q.get("state") == ["queued"]
            and q.get("channel_id") == [MAIN]
        )

    with page.expect_response(dispatch) as resp:
        page.goto(f"{BASE}/channels/{MAIN}?tab=downloads")
    assert query_of(resp.value.url).get("order") == ["dispatch"], resp.value.url
    jobs = section(page, "Downloads")
    running = jobs.locator("li").filter(has_text="Downloading upload")
    expect(running.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "42")
    for part in (r"42\.0%", r"4\.0 MiB of 9\.5 MiB", r"\d KiB/s", r"ETA 0:06"):
        expect(running).to_contain_text(re.compile(part))
    texts = jobs.locator("h3").all_inner_texts()
    assert (
        texts[0] == "Downloading now"
        and texts[1].startswith("Queued")
        and texts[2] == "Recently finished"
    ), texts
    broken = jobs.locator("table").last.locator("tbody tr").filter(has_text="Broken upload")
    broken.locator("td").nth(1).click()
    expect(jobs.locator("pre", has_text="Video unavailable")).to_be_visible()
    settle(page)

    page.set_viewport_size({"width": 720, "height": 900})
    page.goto(f"{BASE}/channels/{OTHER}?tab=downloads")
    finished = section(page, "Downloads").locator("table").last
    expect(finished.locator("tbody tr")).to_have_count(10)
    title = finished.locator("tbody tr").first.locator("td").first
    assert (title.bounding_box() or {"width": 0})["width"] >= 192, title.bounding_box()
    scroller = finished.locator("xpath=..")
    assert scroller.evaluate("e => e.scrollWidth > e.clientWidth"), (
        "the table does not scroll sideways"
    )
    section(page, "Downloads").get_by_role("navigation", name="Finished pages").get_by_role(
        "button", name="Page 2"
    ).click()
    expect(page).to_have_url(re.compile(r"[?&]fpage=2"))
    settle(page)
    return "progress line, dispatch order, failure opens, pages of 10, 12rem title scrolls"


# frontend.md:102
def channel_downloads_refetch_every_3_s_while_running(page: Page) -> str:
    match = jobs_request(kind=["archive", "replace"], state=["running"], channel_id=MAIN)
    return assert_refetch(page, f"/channels/{MAIN}?tab=downloads", match, idle_mock=False)


# frontend.md:102
def channel_downloads_refetch_every_15_s_while_idle(page: Page) -> str:
    match = jobs_request(kind=["archive", "replace"], state=["running"], channel_id=MAIN)
    return assert_refetch(page, f"/channels/{MAIN}?tab=downloads", match, idle_mock=True)


# frontend.md:103
def download_without_progress_shows_no_percent(page: Page) -> str:
    for path in ("/downloads", f"/channels/{MAIN}?tab=downloads"):
        page.goto(BASE + path)
        row = page.locator("main li").filter(has_text="Preparing upload")
        expect(row).to_contain_text("Preparing.")
        expect(row.get_by_role("progressbar")).to_have_count(0)
        expect(row).not_to_contain_text("%")
        settle(page)
    return "no bar and no percent before the media bytes"


SUBTITLE_KEY = "savetube.subtitle-lang"


def showing_tracks(page: Page) -> list[str]:
    return page.locator("main video").evaluate(
        "v => Array.from(v.textTracks).filter(t => t.mode === 'showing').map(t => t.language)"
    )


def pick_subtitle_default(page: Page, option: str) -> None:
    page.goto(BASE + "/settings")
    page.locator("#subtitle-lang").click()
    page.get_by_role("option", name=option, exact=True).click()


# frontend.md:135
def video_subtitles_follow_the_browser_default(page: Page) -> str:
    if not MANIFEST["media"]:
        return "SKIPPED: no ffmpeg made the media"
    video_path = f"{BASE}/videos/{MANIFEST['video_id']}"
    page.goto(video_path)
    tracks = page.locator("main video track")
    expect(tracks).to_have_count(1)
    expect(tracks).to_have_attribute("kind", "subtitles")
    expect(tracks).to_have_attribute("srclang", "en")
    settle(page)
    assert showing_tracks(page) == [], "a track shows with no default"

    pick_subtitle_default(page, "English (en)")
    page.goto(video_path)
    expect(tracks).to_have_count(1)
    page.wait_for_function(
        "() => document.querySelector('main video')?.textTracks[0]?.mode === 'showing'"
    )
    settle(page)

    pick_subtitle_default(page, "Japanese (ja)")
    page.goto(video_path)
    expect(tracks).to_have_count(1)
    settle(page)
    assert showing_tracks(page) == [], "a track shows for another default"

    # The captions menu sets a track's mode, which becomes the default.
    page.locator("main video").evaluate("v => { v.textTracks[0].mode = 'showing' }")
    page.wait_for_function(f"() => localStorage.getItem('{SUBTITLE_KEY}') === 'en'")
    page.locator("main video").evaluate("v => { v.textTracks[0].mode = 'disabled' }")
    page.wait_for_function(f"() => localStorage.getItem('{SUBTITLE_KEY}') === null")
    page.goto(BASE + "/settings")
    expect(page.locator("#subtitle-lang")).to_have_text("Off")
    settle(page)
    return "en shows for an en default, none for ja or off; the menu sets the default"


def answer_failure_as_retryable(route: Route) -> None:
    """The smoke retried this failure, so its row is no longer retryable. The
    note's buttons follow the row's flags, so the browser sees them set."""
    response = route.fetch()
    jobs = response.json()
    for job in jobs:
        job["retryable"] = True
        job["dismissable"] = True
    route.fulfill(response=response, body=json.dumps(jobs))


# frontend.md:138
def unplayable_video_shows_why_in_the_player_place(page: Page) -> str:
    failed_id = MANIFEST["gone_video_id"]
    page.route(
        lambda url: path_of(url) == "/api/jobs" and query_of(url).get("video_id") == [failed_id],
        answer_failure_as_retryable,
    )
    page.route(
        re.compile(r".*/api/jobs/\d+/retry$"),
        lambda route: route.fulfill(
            status=200, content_type="application/json", body='{"job_id": 9999}'
        ),
    )
    page.goto(f"{BASE}/videos/{failed_id}")
    note = page.locator("main div.rounded-lg.border").filter(
        has_text="YouTube no longer serves this video."
    )
    expect(note).to_be_visible()
    expect(note.locator("pre")).to_contain_text("removed by the uploader")
    expect(note.locator("span[title]")).to_have_count(1)
    expect(page.locator("main video")).to_have_count(0)
    settle(page)
    with page.expect_request(re.compile(r".*/api/jobs/\d+/retry$")):
        note.get_by_role("button", name="Retry").click()
    expect(note.get_by_role("button", name="Dismiss")).to_be_visible()

    staged_id = MANIFEST["staged_video_id"]
    moved = {"done": False}

    def staged(route: Route) -> None:
        response = route.fetch()
        video = response.json()
        if moved["done"]:
            video["state"] = "complete"
        route.fulfill(response=response, body=json.dumps(video))

    def move(route: Route) -> None:
        moved["done"] = True
        route.fulfill(
            status=200, content_type="application/json", body='{"count": 1, "bytes": 70000000}'
        )

    page.route(f"{BASE}/api/videos/{staged_id}", staged)
    page.route(f"{BASE}/api/staging/move", move)
    # The served file of the fake complete state does not exist.
    page.route(
        re.compile(rf".*/api/videos/{staged_id}/(media|audio|subtitles|formats).*"),
        lambda route: route.fulfill(status=200, content_type="application/json", body="null"),
    )
    page.clock.install()
    page.goto(f"{BASE}/videos/{staged_id}")
    staged_note = page.get_by_text("Downloaded, waiting to move into the archive.")
    expect(staged_note).to_be_visible()
    pause_clock(page)
    settle(page)
    with page.expect_request(f"{BASE}/api/staging/move"):
        page.get_by_role("button", name="Move now").click()
    page.clock.run_for(IDLE_MS + 500)
    page.clock.resume()
    expect(staged_note).to_have_count(0)
    # The player stands in, whether or not the fake file plays.
    expect(
        page.get_by_text("Audio only").or_(page.get_by_text("No audio copy stored."))
    ).to_be_visible()
    return "failed: reason, time, log, Retry, Dismiss; staged: Move now, then the player"


# frontend.md:139
def video_delete_confirms_and_goes_back(page: Page) -> str:
    for vid, has in (
        ("e2eVideo002", 1),
        (MANIFEST["staged_video_id"], 1),
        (MANIFEST["failed_video_id"], 0),
    ):
        page.goto(f"{BASE}/videos/{vid}")
        expect(page.locator("main [data-slot=card-title]").first).to_be_visible()
        settle(page)
        expect(page.get_by_role("button", name="Delete", exact=True)).to_have_count(has)

    page.goto(f"{BASE}/videos/e2eVideo002")
    page.get_by_role("button", name="Delete", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("Second upload")
    expect(dialog).to_contain_text("47.7 MiB")
    expect(dialog).to_contain_text("cannot be undone")
    expect(dialog).to_contain_text("No poll downloads it again")
    # No scheduler runs, so the API refuses with its reason.
    with page.expect_response(lambda r: r.request.method == "DELETE") as refused:
        dialog.get_by_role("button", name="Delete video").click()
    assert refused.value.status == 502, refused.value.status
    reason = refused.value.json()["detail"]
    expect(dialog).to_contain_text(reason)
    settle(page)

    page.route(
        lambda url: path_of(url) == "/api/videos/e2eVideo002",
        lambda route: (
            route.fulfill(status=204) if route.request.method == "DELETE" else route.fallback()
        ),
    )
    page.goto(f"{BASE}/channels/{MAIN}")
    page.get_by_role("link", name="Second upload").first.click()
    expect(page).to_have_url(f"{BASE}/videos/e2eVideo002")
    page.get_by_role("button", name="Delete", exact=True).click()
    with page.expect_request(lambda r: path_of(r.url) == "/api/videos"):
        page.get_by_role("dialog").get_by_role("button", name="Delete video").click()
    expect(page).to_have_url(f"{BASE}/channels/{MAIN}")
    settle(page)
    return "Delete on complete and staged; title and size; refusal shown; back after delete"


# e2eVideo002 has no stored files, so its player's requests answer 404.
video_delete_confirms_and_goes_back.expected_api_errors = {
    *(("GET", f"/api/videos/e2eVideo002/{f}", 404) for f in ("media", "audio", "subtitles")),
    ("DELETE", "/api/videos/e2eVideo002", 502)
}


# frontend.md:140
def chrome_plays_the_mkv_and_seeks(page: Page) -> str:
    if not MANIFEST["media"]:
        return "SKIPPED: no ffmpeg made the media"
    page.goto(f"{BASE}/videos/{MANIFEST['video_id']}")
    player = page.locator("main video")
    expect(player).to_be_visible()
    page.wait_for_function("() => document.querySelector('main video').readyState >= 1")
    at = player.evaluate(
        """v => new Promise(done => {
            v.addEventListener('seeked', () => done(v.currentTime), { once: true });
            v.currentTime = 1;
        })"""
    )
    assert abs(at - 1) < 0.2, f"seeked to {at}"
    settle(page)
    page.add_init_script("HTMLMediaElement.prototype.canPlayType = function () { return '' }")
    page.reload()
    expect(page.get_by_text("This browser cannot play the stored mkv file.")).to_be_visible()
    expect(page.locator("main video")).to_have_count(0)
    settle(page)
    return f"seeked to {at:.2f} s; a browser without mkv gets the note"


CHECKS: list[tuple[str, Callable[[Page], str]]] = [
    ("frontend.md:8", sidebar_lists_pages_then_tracked_channels_by_name),
    ("frontend.md:14", live_recording_now_shows_progress_without_percent),
    ("frontend.md:14", live_recording_now_refetches_every_3_s_while_recording),
    ("frontend.md:14", live_recording_now_refetches_every_15_s_while_idle),
    ("frontend.md:15", live_scheduled_lists_live_now_first_then_by_start),
    ("frontend.md:17", every_time_is_local_short_with_seconds_on_hover),
    ("frontend.md:18", job_state_shows_attempt_count_past_one),
    ("frontend.md:20", every_profile_shows_its_account),
    ("frontend.md:22", settings_links_re_encoding_after_download_limits),
    ("frontend.md:23", settings_memberships_table_per_channel_and_profile),
    ("frontend.md:24", header_pause_switch_confirms_pause_and_resumes_at_once),
    ("frontend.md:25", header_shows_youtube_and_profile_blocks),
    ("frontend.md:26", user_menu_holds_only_log_out),
    ("frontend.md:27", create_form_opens_in_a_large_centred_modal),
    ("frontend.md:28", youtube_links_open_a_new_tab_without_opener),
    # Before the encode check, which dismisses one of the attention items.
    ("frontend.md:41", home_attention_lines_link_to_their_pages),
    ("frontend.md:43", home_attention_shows_ten_then_more_and_hides_when_empty),
    ("frontend.md:32", home_sources_waiting_lists_sources_without_a_channel),
    ("frontend.md:44", home_recording_line_shows_while_a_live_records),
    ("frontend.md:47", home_downloads_view_all_opens_downloads),
    ("frontend.md:48", home_downloads_refetch_every_3_s_while_running),
    ("frontend.md:48", home_downloads_refetch_every_15_s_while_idle),
    ("frontend.md:51", home_breakdown_rows_open_channel_and_type),
    ("frontend.md:57", downloads_lists_page_ten_jobs_with_channel_column),
    ("frontend.md:58", downloads_tables_line_up_and_channel_truncates),
    ("frontend.md:63", downloads_page_refetches_every_3_s_while_running),
    ("frontend.md:63", downloads_page_refetches_every_15_s_while_idle),
    ("frontend.md:71", encode_rows_carry_their_actions_and_open_a_failure),
    ("frontend.md:79", add_channel_choose_step_offers_other_channels_and_keep_all),
    ("frontend.md:80", add_channel_words_step_previews_titles_and_flags),
    ("frontend.md:88", channel_header_shows_identity_stats_and_badges),
    ("frontend.md:90", channel_tabs_page_thirty_and_reset_on_change),
    ("frontend.md:92", channel_downloads_tab_holds_settings_and_jobs),
    ("frontend.md:93", channel_avatar_loads_from_youtube_else_first_letter),
    ("frontend.md:94", channel_word_flags_save_on_change),
    ("frontend.md:95", channel_download_settings_save_with_the_button),
    ("frontend.md:96", channel_membership_list_is_read_only),
    ("frontend.md:97", channel_sections_start_folded_and_share_open_state),
    ("frontend.md:98", channel_other_channels_checkbox_mixed_sets_every_source),
    ("frontend.md:99", channel_other_channels_holds_the_first_playlist_choice),
    ("frontend.md:100", channel_other_channels_hint_sits_under_the_checkbox),
    ("frontend.md:101", channel_downloads_lists_running_queued_and_finished),
    ("frontend.md:102", channel_downloads_refetch_every_3_s_while_running),
    ("frontend.md:102", channel_downloads_refetch_every_15_s_while_idle),
    ("frontend.md:103", download_without_progress_shows_no_percent),
    ("frontend.md:135", video_subtitles_follow_the_browser_default),
    ("frontend.md:138", unplayable_video_shows_why_in_the_player_place),
    ("frontend.md:139", video_delete_confirms_and_goes_back),
    ("frontend.md:140", chrome_plays_the_mkv_and_seeks),
]


def run(browser, rule: str, check: Callable[[Page], str]) -> bool:
    problems: list[str] = []
    expected = getattr(check, "expected_api_errors", set())
    context = browser.new_context(base_url=BASE, timezone_id=ZONE)

    def outside(route: Route) -> None:
        req = route.request
        if req.resource_type == "image":
            route.fulfill(status=200, content_type="image/png", body=PIXEL)
        else:
            problems.append(f"external request: {req.method} {req.url}")
            route.abort()

    def api_error(r) -> None:
        if not is_api(r.url) or r.status < 400:
            return
        if (r.request.method, path_of(r.url), r.status) in expected:
            return
        problems.append(f"api {r.request.method} {r.url} -> {r.status}")

    def console(m) -> None:
        # The browser logs every expected error response as a failed resource.
        if m.type != "error":
            return
        if expected and "the server responded with a status of" in m.text:
            return
        problems.append(f"console error: {m.text} at {m.location}")

    context.route(lambda url: not url.startswith(BASE + "/"), outside)
    page = context.new_page()
    page.on("console", console)
    page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
    page.on("response", api_error)
    page.on(
        "requestfailed",
        lambda r: (
            is_api(r.url)
            and "ERR_ABORTED" not in (r.failure or "")
            and problems.append(f"api {r.method} {r.url} failed: {r.failure}")
        ),
    )
    detail = ""
    try:
        detail = check(page)
    except Exception as e:  # noqa: BLE001 -- a failing rule check must not skip the rules after it
        problems.append(f"assertion: {type(e).__name__}: {e}")
        traceback.print_exc(file=sys.stderr)
    finally:
        context.close()
    status = "FAIL" if problems else "PASS"
    print(f"{status} {rule} {check.__name__}: {detail}", flush=True)
    for p in problems:
        print(f"    {p}", flush=True)
    return not problems


def main() -> int:
    only = set(sys.argv[3:])
    checks = [(r, c) for r, c in CHECKS if not only or c.__name__ in only]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        results = [run(browser, rule, check) for rule, check in checks]
        browser.close()
    print(f"{sum(results)}/{len(results)} rule checks passed", flush=True)
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
