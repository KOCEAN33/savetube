"""Frontend smoke checks against a running savetube with a seeded database.

Run: uvx --with playwright python -I smoke.py <base url> <manifest path> <group>/<groups>
The manifest comes from `seed.py`. Some checks change the seeded data, so each group
needs an instance of its own: `2/4` runs every fourth check from the second on, and
`1/1` runs them all. Exits 1 when any check fails.

Every check opens its page in a fresh browser context and fails on a console
error, an uncaught page error, an /api response of 400 or more, or an /api
request that fails for another reason than an abort. A check in `FAILING_API`
makes the API or the network fail itself, so its console errors and /api answers
do not count. A cross-origin image gets a 1x1 PNG, so YouTube thumbnails need no
network. Any other cross-origin request is aborted and fails the check, because
the pages must render offline.

The checks target roles, element types, ids, aria-labels, data-slot attributes
and URL parameters, not copy text, except on the attention lines and the chart,
whose words are what the user acts on. Few checks measure layout.
"""

import base64
import json
import re
import sys
import traceback
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from playwright.sync_api import Page, expect, sync_playwright

BASE = sys.argv[1].rstrip("/")
MANIFEST = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
GROUP, GROUPS = map(int, sys.argv[3].split("/"))
# An optional directory for screenshots of the checked pages.
SHOTS = sys.argv[4] if len(sys.argv) > 4 else None
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)
TIMEOUT_MS = 15_000
expect.set_options(timeout=TIMEOUT_MS)


def path_of(url: str) -> str:
    return urlsplit(url).path


def query_of(url: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(url).query)


def is_api(url: str) -> bool:
    return url.startswith(BASE + "/api/")


def settle(page: Page) -> None:
    page.wait_for_load_state("networkidle", timeout=TIMEOUT_MS)


def patch_api(page: Page, path: str, change) -> None:
    """Pass the JSON answer of every GET of `path` through `change(body, query)`."""

    def handle(route):
        if route.request.method != "GET":
            route.continue_()
            return
        response = route.fetch()
        body = change(response.json(), query_of(route.request.url))
        route.fulfill(response=response, json=body)

    page.route(lambda url: path_of(url) == path, handle)


def hold_puts(page: Page, path: str) -> list:
    """The PUTs of `path` wait in the returned list until the check continues them."""
    held = []
    page.route(
        lambda url: path_of(url) == path,
        lambda route: held.append(route) if route.request.method == "PUT" else route.fallback(),
    )
    return held


def held_put(page: Page, held: list, act):
    """The PUT that `act` sends, still unanswered."""
    with page.expect_request(lambda r: r.method == "PUT"):
        act()
    # The request event can come before the route handler has run.
    while not held:
        page.wait_for_timeout(20)
    return held.pop()


def stored(page: Page, path: str):
    return page.request.get(BASE + path).json()


def save_elsewhere(page: Page, path: str, change: dict) -> None:
    """Another device changes the settings under `path`, past the page's routes."""
    answer = page.request.put(
        BASE + path, data=change, headers={"X-Requested-With": "savetube"}
    )
    assert answer.ok, f"PUT {path} answered {answer.status}"


def come_back(page: Page) -> None:
    """The browser says that the user came back to the tab."""
    page.evaluate("window.dispatchEvent(new Event('visibilitychange'))")


def end_session(page: Page) -> dict[str, bool]:
    """Every /api request answers 401 while the returned `session["over"]` holds."""
    session = {"over": False}
    page.context.route(
        lambda url: is_api(url),
        lambda route: (
            route.fulfill(status=401, json={"detail": "Not signed in"})
            if session["over"]
            else route.fallback()
        ),
    )
    return session


def in_viewport(page: Page, locator) -> bool:
    box, size = locator.bounding_box(), page.viewport_size
    return bool(
        box
        and box["x"] >= 0
        and box["y"] >= 0
        and box["x"] + box["width"] <= size["width"]
        and box["y"] + box["height"] <= size["height"]
    )


def check_home(page: Page) -> str:
    with page.expect_response(
        lambda r: path_of(r.url) == "/api/stats/summary"
    ) as summary:
        page.goto(BASE + "/")
    assert summary.value.ok, f"/api/stats/summary answered {summary.value.status}"
    expect(page.locator("main")).to_be_visible()
    cards = page.locator("main [data-slot=card]")
    # Downloads plus the statistics cards: two or fewer means the statistics did not render.
    expect(cards.nth(2)).to_be_visible()
    settle(page)
    return f"{cards.count()} cards"


def attention_item(kind: str, key: str, title: str = "A", **fields) -> dict:
    return {
        "kind": kind,
        "key": key,
        "video_id": f"video-{key}",
        "channel_id": MANIFEST["channel_id"],
        "title": title,
        "channel_name": "E2E Main",
        "at": "2026-12-20T10:00:00Z",
        "job_state": "failed",
        # As the API answers: only a failed archive or replace run takes a retry.
        "retryable": kind in ("archive_failed", "replace_failed")
        and fields.get("job_state", "failed") == "failed",
        **fields,
    }


def attention_entry(cause: str, *items: dict, **fields) -> dict:
    return {
        "cause": cause,
        "detail": None,
        "log_tail": None,
        "at": items[0]["at"],
        "dismissable": True,
        "items": list(items),
        **fields,
    }


def serve_attention(page: Page, entries: list[dict]) -> list[dict]:
    """Answer with `entries` as they stand at each request. Returns the dismissals sent."""
    sent = []

    def dismiss(route):
        sent.append(route.request.post_data_json)
        route.fulfill(status=204)

    page.route(
        lambda url: path_of(url) == "/api/attention", lambda r: r.fulfill(json=entries)
    )
    page.route(lambda url: path_of(url) == "/api/attention/dismiss", dismiss)
    return sent


def expect_lines(page: Page, expected: list[tuple[str, str, str]]):
    """The card lists exactly these lines: the sentence, the badge and status, the link."""
    lines = page.get_by_role("list", name="Needs attention").get_by_role("listitem")
    expect(lines).to_have_count(len(expected))
    for i, (sentence, status, href) in enumerate(expected):
        link = lines.nth(i).get_by_role("link")
        expect(link).to_have_text(sentence)
        expect(link).to_have_attribute("href", href)
        expect(lines.nth(i)).to_contain_text(status)
    return lines


DISMISS = re.compile("^Dismiss")


def check_attention(page: Page) -> str:
    """One line per cause: what happened, what to do, and where."""
    raw = "ERROR: [youtube] e2eFail0001: Postprocessing failed"
    own = {"video_id": None, "job_state": None}
    entries = [
        attention_entry(
            "cookie_signed_out",
            attention_item(
                "cookie_signed_out", "members", "members", **own, channel_id=None, channel_name=None
            ),
            detail="the account read failed, such as a logged-out cookie file",
            dismissable=False,
        ),
        attention_entry("needs_member", attention_item("archive_failed", "1")),
        attention_entry(
            "source_failing",
            attention_item("source_failing", "2", "Uploads", **own),
            detail=raw,
            log_tail=raw,
            dismissable=False,
        ),
        attention_entry(
            "archive_failed", attention_item("archive_failed", "3"), detail=raw, log_tail=raw
        ),
        attention_entry(
            "record_failed",
            attention_item("record_failed", "4", LONG_NAME, job_state="missed"),
            detail="ended before detection",
        ),
        attention_entry("replace_failed", attention_item("replace_failed", "5"), detail=raw),
        attention_entry(
            "encode_failed", attention_item("encode_failed", "6", job_state=None), detail=raw
        ),
        attention_entry(
            "held", attention_item("held", "video-7", video_id="video-7", job_state=None)
        ),
        attention_entry("gone", attention_item("archive_failed", "8")),
    ]
    serve_attention(page, entries)
    page.set_viewport_size({"width": 320, "height": 640})
    page.goto(BASE + "/")
    channel = f"/channels/{MANIFEST['channel_id']}?tab=settings"
    lines = expect_lines(
        page,
        [
            (
                "Cookie profile members is signed out",
                "cookieExport its cookie file again",
                "/settings",
            ),
            (
                "1 members-only video has no member cookie",
                "downloadAdd a member cookie profile",
                channel,
            ),
            ("Poll failing: Uploads", "sourceCheck the source on E2E Main", channel),
            ("Download failed: A", "downloadRetry it on Downloads", "/downloads?state=failed"),
            (
                f"Live recording missed: {LONG_NAME}",
                "recordingEnded before detection, ",
                "/live",
            ),
            ("Format replace failed: A", "replacePick a format again", "/videos/video-5"),
            ("Re-encode failed: A", "encodeRequeue it on Encode", "/encode"),
            (
                "Format replace held: A",
                "replacePick a format on the video page",
                "/videos/video-7",
            ),
            (
                "Lost to YouTube: A",
                "goneSee it on Downloads",
                "/downloads?resolved=show&state=failed",
            ),
        ],
    )
    settle(page)
    assert "ERROR" not in page.locator("main").inner_text(), "raw error text in a line"
    # A cookie profile and a source leave the card once fixed.
    for i in (0, 2):
        expect(lines.nth(i).get_by_role("button")).to_have_count(0)
    expect(lines.get_by_role("button", name=DISMISS)).to_have_count(7)
    cut = lines.evaluate_all(
        """rows => rows.flatMap(row => [row, ...row.querySelectorAll("*")]).filter(e =>
            getComputedStyle(e).display !== "inline" &&
            // A badge's padding rounds to 1 px more than its box.
            (e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight + 1)
        ).map(e => e.innerText)"""
    )
    assert not cut, f"cut at 320 px: {cut}"
    return "9 causes"


def check_attention_groups(page: Page) -> str:
    """Entries that would read the same share a line, which counts videos where it says videos."""
    never = "the stream did not start within 24 hours of its scheduled start"

    def group(cause: str, detail: str | None, *keys: str, **fields) -> dict:
        items = [attention_item(cause, key, f"Title {key}", **fields) for key in keys]
        return attention_entry(cause, *items, detail=detail)

    # Two failures of one video, and one of another.
    twice = [
        attention_item("archive_failed", "1", video_id="a"),
        attention_item("record_failed", "2", video_id="a"),
        attention_item("archive_failed", "3", video_id="b"),
    ]
    cut_short = [
        attention_item("archive_failed", "4", video_id="c", job_state="interrupted"),
        attention_item("archive_failed", "5", video_id="c", job_state="interrupted"),
        attention_item("archive_failed", "6", video_id="d"),
    ]
    entries = [
        attention_entry("needs_member", *twice),
        attention_entry("gone", *cut_short),
        group("archive_failed", "HTTP Error 403", "10", "11"),
        group("replace_failed", "HTTP Error 403", "20"),
        group("encode_failed", "too short", "30", job_state=None),
        group("record_failed", never, "40", job_state="missed"),
        group("record_failed", "dvr off", "50", "51", job_state="missed"),
        group("record_failed", "HTTP Error 403", "60", at=None),
        group("archive_failed", "integrity check failed", "12"),
        group("replace_failed", "integrity check failed", "21"),
        group("encode_failed", "too long", "31", job_state=None),
    ]
    sent = serve_attention(page, entries)
    page.goto(BASE + "/")
    channel = f"/channels/{MANIFEST['channel_id']}?tab=settings"
    failed = "/downloads?state=failed"
    lines = expect_lines(
        page,
        [
            (
                "2 members-only videos have no member cookie",
                "downloadAdd a member cookie profile",
                channel,
            ),
            ("2 videos lost to YouTube", "goneSee them on Downloads", "/downloads?resolved=show"),
            ("3 downloads failed", "downloadRetry them on Downloads", failed),
            ("2 format replaces failed", "replaceRetry them on Downloads", failed),
            ("2 re-encodes failed", "encodeRequeue them on Encode", "/encode"),
            ("Live stream never started: Title 40", "recordingNothing to record, ", "/live"),
            ("2 live recordings missed", "recordingDVR was off, last ", "/live"),
            # Without a time the status ends at the reason, and the button follows.
            ("Live recording failed: Title 60", "recordingNot recordedDismiss", "/live"),
        ],
    )
    settle(page)
    lines.nth(2).get_by_role("button", name=DISMISS).click()
    settle(page)
    merged = [{"kind": "archive_failed", "key": key} for key in ("10", "11", "12")]
    assert sent == [{"items": merged}], sent

    # A newer failure arrives while the keyboard focus is on its line. The click is a
    # script's, so that it refetches the list and leaves the focus alone.
    focused = lines.nth(2).get_by_role("link")
    focused.focus()
    entries[2:3] = [group("archive_failed", "HTTP Error 403", "13", "10", "11")]
    lines.nth(0).get_by_role("button", name=DISMISS).evaluate("button => button.click()")
    expect(focused).to_have_text("4 downloads failed")
    expect(focused).to_be_focused()
    settle(page)

    # One video that failed twice, in no known channel, and runs cut short, which
    # Downloads lists without a Retry.
    nowhere = [{**item, "channel_id": None, "channel_name": None} for item in twice[:2]]
    entries[:] = [
        attention_entry("needs_member", *nowhere),
        group("archive_failed", "worker shut down", "70", job_state="interrupted"),
        group("replace_failed", "worker shut down", "80", "81", job_state="interrupted"),
    ]
    page.reload()
    expect_lines(
        page,
        [
            (
                "1 members-only video has no member cookie",
                "downloadAdd a member cookie profile",
                "/settings",
            ),
            ("Download failed: Title 70", "downloadSee it on Downloads", "/downloads"),
            ("2 format replaces failed", "replaceSee them on Downloads", "/downloads"),
        ],
    )
    settle(page)
    return "11 entries on 8 lines, focus kept"


def check_dismiss_undo(page: Page) -> str:
    """Undo brings back every failure of the dismissed line, and the notice stays on its page."""
    before = page.request.get(BASE + "/api/attention").json()
    entry = next(e for e in before if e["cause"] == "needs_member")
    assert len(entry["items"]) == 2, entry
    page.goto(BASE + "/")
    lines = page.get_by_role("list", name="Needs attention").get_by_role("listitem")
    expect(lines).to_have_count(len(before))
    member = lines.filter(has=page.get_by_text("member cookie", exact=False))
    undo = page.get_by_role("button", name="Undo")
    expect(undo).to_have_count(0)
    member.get_by_role("button", name=DISMISS).click()
    expect(lines).to_have_count(len(before) - 1)
    undo.click()
    expect(lines).to_have_count(len(before))
    expect(undo).to_have_count(0)
    assert page.request.get(BASE + "/api/attention").json() == before

    serve_attention(page, before)
    member.get_by_role("button", name=DISMISS).click()
    expect(undo).to_be_visible()
    page.locator("[data-slot=sidebar]").get_by_role("link", name="Live").click()
    expect(page).to_have_url(BASE + "/live")
    expect(undo).to_have_count(0)
    settle(page)
    return "2 failures restored"


def check_first_channel(page: Page) -> str:
    """Without a source or a video, Home offers the first channel in place of zeros."""
    empty = {"sources": True}
    patch_api(page, "/api/sources", lambda rows, _: [] if empty["sources"] else rows)
    patch_api(page, "/api/stats/summary", lambda body, _: {**body, "video_count": 0})
    page.goto(BASE + "/")
    main = page.locator("main")
    add = main.get_by_role("button", name="Add channel")
    expect(add).to_be_visible()
    settle(page)
    expect(main.get_by_text("Total stored")).to_have_count(0)
    add.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    empty["sources"] = False
    page.goto(BASE + "/")
    expect(main.get_by_text("Total stored")).to_be_visible()
    expect(add).to_have_count(0)
    settle(page)
    return "the button opens the dialog"


def check_pause(page: Page) -> str:
    """One click pauses, one resumes, and a refused pause says so."""
    page.goto(BASE + "/")
    header = page.locator("header")
    pause = header.get_by_role("button", name="Pause")
    resume = header.get_by_role("button", name="Resume")
    down = {"now": True}

    def answer(route):
        if down["now"] and route.request.method != "GET":
            route.fulfill(status=500, json={"detail": "down"})
        else:
            route.continue_()

    page.route(lambda url: path_of(url) == "/api/download-settings/paused", answer)
    pause.click()
    expect(header.get_by_role("alert")).to_be_visible()
    expect(pause).to_be_enabled()
    down["now"] = False
    pause.click()
    expect(resume).to_be_visible()
    expect(header.get_by_role("alert")).to_have_count(0)
    resume.click()
    expect(pause).to_be_visible()
    settle(page)
    return "no question asked"


def check_channel_pause(page: Page) -> str:
    """One click pauses one channel, a refused pause says so, and a reload keeps it."""
    page.goto(f"{BASE}/channels/{MANIFEST['channel_id']}")
    main = page.locator("main")
    pause = main.get_by_role("button", name="Pause channel")
    resume = main.get_by_role("button", name="Resume channel")
    badge = main.get_by_text("Channel paused", exact=True)
    down = {"now": True}

    def answer(route):
        if down["now"] and route.request.method == "PATCH":
            route.fulfill(status=500, json={"detail": "down"})
        else:
            route.continue_()

    page.route(lambda url: path_of(url).startswith("/api/channels/"), answer)
    pause.click()
    expect(main.get_by_role("alert")).to_have_text("Could not pause")
    expect(badge).to_have_count(0)
    down["now"] = False
    at = pause.bounding_box()["y"]
    pause.click()
    expect(badge).to_be_visible()
    assert resume.bounding_box()["y"] == at, "the button moved from under the pointer"
    page.reload()
    expect(badge).to_be_visible()
    # The pause of every download is another switch.
    expect(page.locator("header").get_by_role("button", name="Pause")).to_be_visible()
    resume.click()
    expect(pause).to_be_visible()
    expect(badge).to_have_count(0)
    settle(page)
    return "one channel, kept over a reload"


def check_failed_word(page: Page) -> str:
    """A title word whose save fails stays in its box, and a stored one leaves it."""
    channel = f"/api/channels/{MANIFEST['channel_id']}"
    down = {"now": True}

    def answer(route):
        if down["now"] and route.request.method != "GET":
            route.fulfill(status=500, json={"detail": "down"})
        else:
            route.continue_()

    page.route(lambda url: path_of(url) == channel, answer)
    page.goto(f"{BASE}/channels/{MANIFEST['channel_id']}?tab=settings")
    word = uuid4().hex
    box = page.locator("#channel-exclude")
    remove = page.get_by_role("button", name=f"Remove {word}")
    box.fill(word)
    box.press("Enter")
    expect(page.locator("main").get_by_text("down", exact=False).first).to_be_visible()
    expect(box).to_have_value(word)
    down["now"] = False
    page.get_by_role("button", name="Add", exact=True).nth(1).click()
    expect(remove).to_be_visible()
    expect(box).to_have_value("")
    down["now"] = True
    remove.click()
    expect(page.locator("main").get_by_text("down", exact=False).first).to_be_visible()
    expect(remove).to_be_enabled()
    down["now"] = False
    remove.click()
    expect(remove).to_have_count(0)
    settle(page)
    return "kept until stored"


def check_reduced_motion(page: Page) -> str:
    """No dialog, menu or control animates for a user who asked for less motion."""
    page.emulate_media(reduced_motion="reduce")
    page.goto(BASE + "/")
    page.locator("[data-slot=sidebar]").get_by_role("button", name="Add channel").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    moving = page.evaluate(
        """() => [...document.querySelectorAll('*')].filter((e) => {
          const s = getComputedStyle(e)
          return s.animationName !== 'none'
            || s.transitionDuration.split(', ').some((d) => parseFloat(d) > 0)
        }).map((e) => e.outerHTML.slice(0, 120))"""
    )
    assert not moving, moving[:3]
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    settle(page)
    return "dialog opens and closes at once"


def check_storage(page: Page) -> str:
    """The storage table opens with 10 rows and sorts every row, shown or not."""
    total = {"channels": 11}

    def channels(summary, _):
        rows = [
            {
                "channel_id": f"UCfake{i}",
                "name": f"{'Fake' if i % 2 else 'fake'} {i:02}",
                "bytes": 1000 - i,
                "count": i,
            }
            for i in range(total["channels"])
        ]
        return {**summary, "by_channel": rows}

    patch_api(page, "/api/stats/summary", channels)
    page.goto(BASE + "/")
    rows = page.get_by_role("table").locator("tbody tr")
    expect(rows).to_have_count(10)
    expect(rows.first).to_contain_text("fake 00")
    panel = page.get_by_role("tabpanel")
    # The four headers sort. The only other control shows the rest.
    expect(panel.get_by_role("button")).to_have_count(5)
    expect(page.get_by_role("combobox", name="Rows per page")).to_have_count(0)
    page.get_by_role("columnheader", name="Videos").get_by_role("button").click()
    expect(rows.first).to_contain_text("fake 10")
    page.get_by_role("columnheader", name="Name").get_by_role("button").click()
    expect(rows.nth(1)).to_contain_text("Fake 01")
    expect(rows.nth(2)).to_contain_text("fake 02")
    panel.get_by_role("button", name=re.compile(r"\b11$")).click()
    expect(rows).to_have_count(11)
    page.get_by_role("tab", name="By type").click()
    expect(panel.get_by_role("button")).to_have_count(4)
    settle(page)
    total["channels"] = 10
    page.reload()
    expect(rows).to_have_count(10)
    expect(panel.get_by_role("button")).to_have_count(4)
    settle(page)
    return "10 of 11 rows, then all"


def check_chart(page: Page) -> str:
    """One bar per day with a download, a value axis in units, and the chosen range named."""
    gib = 1024**3
    # The API counts days in Seoul, where it is the 21st. The browser is still on the 20th.
    zone = page.context.new_cdp_session(page)
    zone.send("Emulation.setTimezoneOverride", {"timezoneId": "America/Los_Angeles"})
    page.clock.set_fixed_time("2026-12-20T18:00:00Z")
    today = date(2026, 12, 21)
    daily = [
        {"day": str(today - timedelta(days=back)), "bytes": size, "count": 1}
        for back, size in [(20, gib), (7, gib), (3, 3 * 1024 * gib), (0, gib)]
    ]
    patch_api(page, "/api/stats/daily", lambda _rows, _query: daily)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(BASE + "/")
    # The last 7 days are the 15th to the 21st.
    expect(page.get_by_text("2 completed in the last 7 days")).to_be_visible()
    card = page.locator("[data-slot=card]").filter(has=page.locator("[data-slot=chart]"))
    bars = card.locator(".recharts-bar-rectangle path")
    expect(bars).to_have_count(4)
    ticks = card.locator(".recharts-yAxis-tick-labels text")
    expect(ticks).to_have_text(["0 TiB", "1 TiB", "2 TiB", "3 TiB"])
    # The axis names more days than the last one.
    expect(card.locator(".recharts-xAxis-tick-labels text").nth(5)).to_be_visible()
    caption = card.locator("[data-slot=card-description]")
    expect(caption).to_contain_text("last 3 months")
    card.get_by_role("radio", name="Last 30 days").click()
    expect(caption).to_contain_text("last 30 days")
    expect(bars).to_have_count(4)
    # The bars grow in, so poll: 1 GiB beside 3 TiB stays visible.
    page.wait_for_function(
        """() => [...document.querySelectorAll(".recharts-bar-rectangle path")].every(
            (bar) => bar.getBoundingClientRect().height > 1.9)""",
        timeout=TIMEOUT_MS,
    )
    page.keyboard.press("Tab")
    chart = card.get_by_role("application", name="Added per day, last 30 days")
    expect(chart).to_be_focused()
    expect(chart).not_to_have_css("box-shadow", "none")
    page.set_viewport_size({"width": 320, "height": 640})
    for days, shown in [(7, 2), (30, 4)]:
        card.get_by_role("combobox").click()
        page.get_by_role("option", name=f"Last {days} days").click()
        expect(caption).to_contain_text(f"last {days} days")
        expect(caption).to_be_visible()
        expect(bars).to_have_count(shown)
    settle(page)
    return "bars, units, caption and name follow the range"


def check_sources_waiting(page: Page) -> str:
    """A source without a channel offers Poll now only once its poll failed."""
    errors = {"Untouched": None, "Broken": "HTTP Error 404: Not Found"}

    def waiting(rows, _):
        return [
            *rows,
            *(
                {**rows[0], "id": 9000 + i, "channel_id": None, "title": t, "last_error": error}
                for i, (t, error) in enumerate(errors.items())
            ),
        ]

    patch_api(page, "/api/sources", waiting)
    page.goto(BASE + "/")
    poll = page.get_by_role("button", name="Poll now")
    broken = page.get_by_role("listitem").filter(has_text="Broken")
    expect(broken.get_by_role("button", name="Poll now")).to_be_visible()
    expect(page.get_by_text("Untouched")).to_be_visible()
    expect(poll).to_have_count(1)
    settle(page)
    return "one button for one error"


def check_videos(page: Page) -> str:
    with page.expect_response(lambda r: path_of(r.url) == "/api/videos") as first:
        page.goto(BASE + "/videos")
    assert first.value.ok
    table = page.get_by_role("table")
    expect(table).to_be_visible()
    expect(table.locator("tbody a[href^='/videos/']").first).to_be_visible()
    settle(page)

    page.get_by_role("combobox", name="Channel", exact=True).click()
    options = page.get_by_role("listbox").get_by_role("option")
    expect(options.nth(1)).to_be_visible()
    # The first option is "all channels". The last is a channel name.
    with page.expect_response(
        lambda r: path_of(r.url) == "/api/videos" and "channel_name" in query_of(r.url)
    ) as filtered:
        options.last.click()
    assert filtered.value.ok, f"filtered /api/videos answered {filtered.value.status}"
    expect(page).to_have_url(re.compile(r"[?&]channel_name="))
    expect(table.locator("tbody a[href^='/videos/']").first).to_be_visible()
    settle(page)
    name = query_of(filtered.value.url)["channel_name"][0]

    # The playable seed video is the one stored as H.264.
    page.goto(BASE + "/videos")
    expect(table).to_be_visible()
    page.get_by_role("button", name="Quality").click()
    menu = page.get_by_role("menu")
    # Its opening animation moves it.
    menu.evaluate("e => Promise.all(e.getAnimations().map((a) => a.finished))")
    place = menu.bounding_box()
    with page.expect_response(
        lambda r: path_of(r.url) == "/api/videos" and "vcodec" in query_of(r.url)
    ) as by_codec:
        page.get_by_role("menuitemradio", name="H.264", exact=True).click()
    assert by_codec.value.ok, f"codec-filtered /api/videos answered {by_codec.value.status}"
    assert query_of(by_codec.value.url)["vcodec"] == ["h264"]
    expect(page).to_have_url(re.compile(r"[?&]vcodec=h264"))
    # One choice leaves the menu at the window's edge even under a label that grows.
    for name in ["1080p", "Not Premium"]:
        choice = page.get_by_role("menuitemradio", name=name, exact=True)
        choice.click()
        expect(choice).to_be_checked()
    settle(page)
    assert menu.bounding_box() == place, "the open Quality menu moved after a choice"
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Quality: H.264, 1080p, Not Premium")).to_be_visible()
    rows = table.locator("tbody tr")
    expect(rows).to_have_count(1)
    expect(rows.first.locator(f"a[href='/videos/{MANIFEST['video_id']}']")).to_be_visible()
    settle(page)
    # A cell outside the links opens the video too, for a video with no title.
    rows.first.get_by_role("cell", name="1080p30 H.264", exact=True).click()
    expect(page).to_have_url(BASE + f"/videos/{MANIFEST['video_id']}")
    return f"filter sent channel_name={name!r}, vcodec=h264 listed 1 video, row click opened it"


def check_video_list(page: Page) -> str:
    """State beside the title, its filter, the three sorts, and what a list leaves out."""
    page.set_viewport_size({"width": 1280, "height": 720})
    patch_api(
        page, "/api/channels", lambda rows, _: [{**c, "name": LONG_NAME} for c in rows]
    )
    page.goto(BASE + "/videos")
    table = page.get_by_role("table")
    row = table.get_by_role("row")
    expect(table.get_by_role("columnheader").nth(1)).to_have_text("State")
    failed = row.filter(has_text="Broken upload").get_by_text("failed", exact=True)
    expect(failed).to_be_visible()
    assert in_viewport(page, failed), "State is outside a 1280 px window"
    expect(row.filter(has_text="Downloading upload")).to_contain_text("downloading 42%")
    complete = row.filter(has_text="Playable smoke video")
    expect(complete.locator("[data-slot=badge]")).to_have_count(0)
    channel = complete.get_by_role("link", name=LONG_NAME.strip())
    expect(channel).to_have_attribute("title", LONG_NAME)
    assert channel.evaluate("e => e.scrollWidth > e.clientWidth"), "the long name is not cut"
    expect(table.locator("a[target=_blank]")).to_have_count(0)
    settle(page)

    def listed(action, **query) -> list[str]:
        with page.expect_response(
            lambda r: (
                path_of(r.url) == "/api/videos"
                and all(query_of(r.url).get(k) == [v] for k, v in query.items())
            )
        ) as answer:
            action()
        return [v["title"] for v in answer.value.json()["items"]]

    # The first click on a header puts the most first, the second the least.
    for column, orders in {
        "Size": ("largest", "smallest"),
        "Duration": ("longest", "shortest"),
        "Uploaded": ("newest", "oldest"),
    }.items():
        head = table.get_by_role("columnheader", name=column)
        for order, direction in zip(orders, ("descending", "ascending"), strict=True):
            titles = listed(head.get_by_role("button").click, order=order)
            expect(head).to_have_attribute("aria-sort", direction)
            expect(row.nth(1)).to_contain_text(titles[0])
    expect(page).to_have_url(re.compile(r"[?&]order=oldest"))

    def choose_failed():
        page.get_by_role("combobox", name="State", exact=True).click()
        page.get_by_role("option", name="failed", exact=True).click()

    titles = listed(choose_failed, state="failed")
    assert "Broken upload" in titles and "Playable smoke video" not in titles, titles
    expect(row).to_have_count(len(titles) + 1)
    expect(page).to_have_url(re.compile(r"[?&]state=failed"))
    settle(page)

    # A value the API does not take falls back to no filter.
    page.goto(BASE + "/videos?state=nope&vcodec=hevc&order=up&height=1&type=x")
    expect(row.nth(1)).to_be_visible()
    settle(page)

    videos = page.get_by_role("list", name="Videos").get_by_role("listitem")
    for width in (375, 1279):
        page.set_viewport_size({"width": width, "height": 720})
        expect(videos.filter(has_text="Broken upload")).to_contain_text("failed")
        expect(page.get_by_role("table")).to_have_count(0)
        expect(page.get_by_role("combobox", name="Sort", exact=True)).to_be_visible()
    page.set_viewport_size({"width": 1280, "height": 720})
    expect(table).to_be_visible()
    return f"3 columns sort both ways, {len(titles)} failed videos, rows below 1280 px"


def check_search(page: Page) -> str:
    """The search filters while typing, lives in the URL, and returns with the back button."""
    page.goto(BASE + "/videos?page=2")
    settle(page)
    box = page.get_by_role("textbox", name="Search titles")
    links = page.locator("main tbody a[href^='/videos/']")
    before = page.evaluate("history.length")
    asked = []
    page.on("request", lambda r: path_of(r.url) == "/api/videos" and asked.append(query_of(r.url)))
    box.press_sequentially("playable smoke", delay=30)
    expect(links).to_have_count(1)
    terms = [q["q"] for q in asked if "q" in q]
    assert terms == [["playable smoke"]], f"typing asked for {terms}"
    # The page of the longer list goes with its text.
    expect(page).to_have_url(BASE + "/videos?q=playable+smoke")
    expect(box).to_have_value("playable smoke")
    assert page.evaluate("history.length") == before, "typing added history entries"
    links.click()
    expect(page).to_have_url(BASE + f"/videos/{MANIFEST['video_id']}")
    page.go_back()
    expect(box).to_have_value("playable smoke")
    expect(links).to_have_count(1)
    # The sidebar link opens the list without a filter, on the page that is already open.
    page.get_by_role("link", name="Videos", exact=True).click()
    expect(box).to_have_value("")
    expect(links.nth(1)).to_be_visible()
    page.go_back()
    expect(box).to_have_value("playable smoke")
    expect(links).to_have_count(1)
    settle(page)
    return "filtered while typing, restored by back"


def check_failure_note(page: Page) -> str:
    """A failed video's page says what happens next, and offers a retry only where it helps."""
    # The seed's failures: one waits a week, one is retried soon, one needs a member cookie.
    failures = {
        "e2eFail0001": ("Next automatic try", 1),
        "e2eNext0001": ("Tries again at the next poll.", 0),
        "e2eMembr002": ("Add a member cookie profile.", 0),
    }
    for video_id, (text, retries) in failures.items():
        page.goto(f"{BASE}/videos/{video_id}")
        expect(page.locator("main").get_by_text(text)).to_be_visible()
        expect(page.get_by_role("button", name="Retry now", exact=True)).to_have_count(retries)
        settle(page)
    return ", ".join(text for text, _ in failures.values())


def check_back_link(page: Page) -> str:
    """The video page links back to the list it was opened from, with its filters."""
    video = f"/videos/{MANIFEST['video_id']}"
    channel = f"/channels/{MANIFEST['channel_id']}"
    back = page.get_by_role("link", name=re.compile("^Back to "))
    lists = {
        "/videos?type=videos&order=oldest": "Videos",
        f"{channel}?tab=videos": "E2E Main",
        "/downloads?fpage=1": "Downloads",
    }
    for path, name in lists.items():
        page.goto(BASE + path)
        page.locator(f"main a[href='{video}']").first.click()
        expect(page).to_have_url(BASE + video)
        expect(back).to_have_attribute("href", path)
        expect(back).to_have_text(f"Back to {name}")
        settle(page)
    page.reload()
    expect(back).to_have_attribute("href", "/downloads?fpage=1")
    back.click()
    expect(page).to_have_url(BASE + "/downloads?fpage=1")

    # Each visit keeps its own list: a later one does not change where an earlier leads.
    page.goto(BASE + "/videos?type=videos")
    page.locator(f"main a[href='{video}']").first.click()
    expect(back).to_have_attribute("href", "/videos?type=videos")
    page.get_by_role("link", name="Downloads", exact=True).click()
    page.locator(f"main a[href='{video}']").first.click()
    expect(back).to_have_attribute("href", "/downloads")
    page.go_back()
    page.go_back()
    expect(back).to_have_attribute("href", "/videos?type=videos")
    settle(page)

    page.goto(BASE + "/videos?type=videos")
    with page.context.expect_page() as opened:
        page.locator(f"main a[href='{video}']").first.click(modifiers=["ControlOrMeta"])
    expect(opened.value.get_by_role("link", name="Back to Videos")).to_have_attribute(
        "href", "/videos"
    )
    settle(opened.value)
    return f"{len(lists)} lists, a reload, history and a new tab"


def check_live(page: Page) -> str:
    """The next 5 scheduled streams show, and one control shows the rest."""
    base = datetime(2999, 1, 1, tzinfo=UTC)

    def schedule(body, query):
        if query.get("state") == ["running"]:
            [job, *_] = page.request.get(BASE + "/api/jobs?kind=record&state=succeeded").json()
            return [{**job, "state": "running", "progress": {"step": "verifying"}}]
        if query.get("state") != ["queued"]:
            poll = {"event": "next_poll", "at": None}
            return [{**j, "next": poll} if j["state"] == "missed" else j for j in body]
        # The API answers the newest job first, which is no order of start.
        return [
            {
                **body[0],
                "id": 9000 + i,
                "title": f"Scheduled {i}",
                "scheduled_at": (base + timedelta(hours=i)).isoformat(),
            }
            for i in (3, 7, 0, 5, 1, 6, 2, 4)
        ]

    patch_api(page, "/api/jobs", schedule)
    page.goto(BASE + "/live")
    rows = page.get_by_role("list", name="Scheduled").get_by_role("listitem")
    expect(rows).to_have_count(5)
    # A recording in its last steps has its bytes already.
    recording = page.locator("section").filter(
        has=page.get_by_role("heading", name="Recording now")
    )
    expect(recording).to_contain_text("Checking the file")
    expect(recording).not_to_contain_text("first bytes")
    for i in range(5):
        expect(rows.nth(i).get_by_role("link", name=f"Scheduled {i}", exact=True)).to_be_visible()
    rest = page.get_by_role("button", name="Show all 8")
    expect(rest).to_have_attribute("aria-expanded", "false")
    rest.click()
    expect(rows).to_have_count(8)
    page.locator("button[aria-expanded=true]", has_text="Show").click()
    expect(rows).to_have_count(5)

    # A missed recording says why, and opens for its Dismiss.
    streams = page.get_by_role("table", name="Streams")
    missed = streams.get_by_role("row").filter(has_text="Missed stream")
    expect(missed).to_contain_text("ended before detection")
    # No poll records a live again.
    expect(missed).to_contain_text("The next poll downloads the video instead.")
    dismiss = page.get_by_role("button", name="Dismiss")
    expect(dismiss).to_have_count(0)
    missed.locator("button[aria-expanded]").press("Enter")
    expect(dismiss).to_have_count(1)
    dismiss.press("Enter")
    expect(missed).to_contain_text("dismissed")
    # It is the last row, so the focus goes to the list.
    expect(page.get_by_role("group", name="Streams jobs")).to_be_focused()
    settle(page)
    return "5 of 8 scheduled streams first, missed stream dismissed by keyboard"


def check_downloads(page: Page) -> str:
    def finished(r) -> bool:
        return path_of(r.url) == "/api/jobs" and "succeeded" in query_of(r.url).get(
            "state", []
        )

    with page.expect_response(finished) as first:
        page.goto(BASE + "/downloads")
    assert first.value.ok
    assert query_of(first.value.url).get("unresolved") == ["true"], first.value.url
    expect(page.get_by_role("table").last).to_be_visible()
    settle(page)
    # A replace shares the queue, so it lists among the downloads.
    expect(page.get_by_text("replace 299")).to_be_visible()
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/downloads.png", full_page=True)
    # A failure of a video YouTube removed counts as resolved.
    expect(page.get_by_text("Removed upload")).to_have_count(0)

    # Every failure says what comes next, and only what a retry helps offers one.
    table = page.get_by_role("table", name="Finished")
    retry_now = {
        "Flaky upload": ("next poll", 0),
        "Broken upload": ("Next automatic try", 1),
        "Processing stream": ("after the live ends", 0),
        "Members talk 12": ("member cookie profile", 0),
        "Unlisted upload": ("Nothing retries it", 1),
        "Waiting upload": ("Resumes by itself", 0),
    }
    for title, (following, buttons) in retry_now.items():
        row = table.get_by_role("row").filter(has=page.get_by_role("link", name=title)).first
        expect(row).to_contain_text(following)
        expect(row.get_by_role("button", name="Retry now")).to_have_count(buttons)
    expect(page.get_by_role("button", name="Retry all failed")).to_have_count(0)

    menu = page.get_by_role("button", name="State: ")
    menu.click()
    hide = page.get_by_role("menuitemcheckbox", name="Hide resolved")
    expect(hide).to_be_checked()
    with page.expect_response(finished) as every:
        hide.click()
    assert every.value.ok and "unresolved" not in query_of(every.value.url)
    expect(page).to_have_url(re.compile(r"[?&]resolved=show"))
    settle(page)

    menu.click()
    with page.expect_response(
        lambda r: path_of(r.url) == "/api/jobs" and query_of(r.url).get("state") == ["failed"]
    ) as failed:
        page.get_by_role("menuitemradio", name="failed", exact=True).click()
    assert failed.value.ok
    expect(page).to_have_url(BASE + "/downloads?resolved=show&state=failed")
    # The menu reads both filters from the address.
    page.reload()
    expect(menu).to_contain_text("failed")
    settle(page)

    # The current choice again is no step of the history.
    steps = page.evaluate("history.length")
    menu.click()
    page.get_by_role("menuitemradio", name="failed", exact=True).click()
    expect(page.get_by_role("menu")).to_have_count(0)
    assert page.evaluate("history.length") == steps, "the same state again adds a step"

    # Every row says what comes next, the superseded ones too.
    following = {
        "Removed upload": ["Gone from YouTube"],
        "Broken upload": ["Next automatic try", "Another job took over", "Another job took over"],
        "A short": ["Nothing retries it"],
        "Processing stream": ["after the live ends"],
        "Members talk 13": ["member cookie profile"],
        "Members talk 12": ["member cookie profile"],
        "Unlisted upload": ["Nothing retries it"],
        "Flaky upload": ["next poll"],
    }
    expect(table.locator("tbody tr")).to_have_count(sum(map(len, following.values())))
    for title, words in following.items():
        rows = table.get_by_role("row").filter(has=page.get_by_role("link", name=title))
        expect(rows).to_contain_text(words)

    gone = table.get_by_role("row").filter(has_text="Removed upload")
    expect(gone).to_contain_text("Gone from YouTube")
    expect(gone.get_by_role("button", name="Retry now")).to_have_count(0)
    # Its newest failure waits a week for the next poll that retries it.
    broken = table.get_by_role("row").filter(has_text="Broken upload")
    retry = broken.get_by_role("button", name="Retry now")
    expect(retry).to_have_count(1)

    # A keyboard opens the row: its log, its times and Dismiss.
    expect(page.get_by_role("button", name="Dismiss")).to_have_count(0)
    details = broken.first.locator("button[aria-expanded]")
    expect(details).to_have_attribute("aria-expanded", "false")
    details.focus()
    page.keyboard.press("Enter")
    expect(details).to_have_attribute("aria-expanded", "true")
    opened = page.locator(f"[id='{details.get_attribute('aria-controls')}']")
    expect(opened.locator("pre")).to_contain_text("Video unavailable")
    expect(opened).to_contain_text("E2E Main")
    expect(opened.get_by_role("button", name="Dismiss")).to_be_visible()
    if SHOTS:
        page.screenshot(path=f"{SHOTS}/downloads-failed.png", full_page=True)
    with page.expect_response(
        lambda r: re.fullmatch(r"/api/jobs/\d+/retry", path_of(r.url)) is not None
    ) as retried:
        retry.click()
    assert retried.value.ok, retried.value.status
    # The failed job is no longer its video's newest.
    expect(retry).to_have_count(0)
    expect(broken).to_contain_text(["Another job took over"] * 3)
    return "next events, state menu, opened row and retry sent"


def check_channel(page: Page) -> str:
    channel_id = MANIFEST["channel_id"]
    page.goto(f"{BASE}/channels/{channel_id}")
    # A single-choice Radix ToggleGroup: a radiogroup of radios.
    group = page.get_by_role("radiogroup", name="Channel section")
    expect(group).to_be_visible()
    items = group.get_by_role("radio")
    expect(items.nth(1)).to_be_visible()
    settle(page)
    visited = []
    for i in range(items.count()):
        item = items.nth(i)
        if item.get_attribute("aria-checked") == "true":
            visited.append(query_of(page.url).get("tab", ["(default)"])[0])
            continue
        before = page.url
        item.click()
        expect(item).to_have_attribute("aria-checked", "true")
        expect(page).not_to_have_url(before)
        settle(page)
        visited.append(query_of(page.url).get("tab", ["(default)"])[0])
    assert len(set(visited)) == items.count(), (
        f"tabs did not each change the URL: {visited}"
    )
    return "tabs " + ", ".join(visited)


def check_channel_search(page: Page) -> str:
    """A channel tab's search, sort and page live in the URL, and back from a video restores them."""
    channel = f"{BASE}/channels/{MANIFEST['channel_id']}"
    video = f"/videos/{MANIFEST['video_id']}"

    def fill(row, query):
        offset, text = int(query.get("offset", ["0"])[0]), query.get("q", [""])[0]
        # The first row opens a video that exists.
        ids = [MANIFEST["video_id"], *(f"fake{offset + i:07}" for i in range(1, 30))]
        rows = [
            {**row, "id": v, "title": f"Row {offset + i} {text}"} for i, v in enumerate(ids)
        ]
        return {"total": 120, "items": rows}

    row = page.request.get(BASE + "/api/videos").json()["items"][0]
    page.route(
        lambda url: path_of(url) == "/api/videos",
        lambda route: route.fulfill(json=fill(row, query_of(route.request.url))),
    )
    page.goto(channel)
    settle(page)
    box = page.locator("main").get_by_role("searchbox")
    before = page.evaluate("history.length")
    box.press_sequentially("abc", delay=30)
    expect(page.get_by_text("Row 0 abc", exact=True)).to_be_visible()
    expect(page).to_have_url(f"{channel}?q=abc")
    assert page.evaluate("history.length") == before, "typing added history entries"
    page.get_by_role("button", name="Newest first").click()
    page.get_by_role("button", name="Next page").click()
    at = f"{channel}?q=abc&order=oldest&page=2"
    expect(page).to_have_url(at)
    page.get_by_text("Row 30 abc", exact=True).click()
    expect(page).to_have_url(BASE + video)
    page.go_back()
    expect(page).to_have_url(at)
    expect(box).to_have_value("abc")
    expect(page.get_by_text("Row 30 abc", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Oldest first")).to_be_visible()

    # Another tab starts without the search, and back returns to it.
    page.get_by_role("radio", name="Shorts").click()
    expect(page).to_have_url(f"{channel}?tab=shorts&order=oldest")
    expect(box).to_have_value("")
    expect(page.get_by_text("Row 0", exact=True)).to_be_visible()
    # The header's link is the only one to YouTube.
    expect(page.locator("main a[target=_blank]")).to_have_count(1)
    # Longer than the pause that ends typing, so the empty search has settled.
    page.wait_for_timeout(500)
    asked = []
    page.on("request", lambda r: path_of(r.url) == "/api/videos" and asked.append(query_of(r.url)))
    page.go_back()
    expect(box).to_have_value("abc")
    expect(page.get_by_text("Row 30 abc", exact=True)).to_be_visible()
    page.wait_for_timeout(500)
    # The tab counts ask for one video.
    stale = [q for q in asked if q["limit"] != ["1"] and q.get("q") != ["abc"]]
    assert not stale, f"back loads the list without its search: {stale}"
    expect(page.locator("main a[target=_blank]")).to_have_count(1)

    page.goto(f"{channel}?tab=playlists")
    fold = page.locator("main button[aria-expanded]").first
    fold.click()
    page.get_by_role("button", name="Next page").click()
    page.get_by_text("Row 30", exact=True).click()
    expect(page).to_have_url(BASE + video)
    page.go_back()
    expect(fold).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_text("Row 30", exact=True)).to_be_visible()
    expect(page.locator("main a[target=_blank]")).to_have_count(1)
    settle(page)
    return "back restores tab, search, sort, page and an open playlist"


def check_channel_settings(page: Page) -> str:
    """The Settings tab holds the settings, and asks before a tab change drops a change."""
    channel_id = MANIFEST["channel_id"]
    channel = f"{BASE}/channels/{channel_id}"
    page.goto(f"{channel}?tab=downloads")
    main = page.locator("main")
    # The channel's name heads the page.
    expect(main.locator("h2, h3").nth(1)).to_have_text("Downloading now")
    tabs = page.get_by_role("radiogroup", name="Channel section").get_by_role("radio")
    expect(tabs.nth(-2)).to_have_text("Downloads")
    expect(tabs.last).to_have_text("Settings")
    tabs.last.click()
    settings = f"{channel}?tab=settings"
    expect(page).to_have_url(settings)
    for name in ["What to archive", "Title words", "Download settings"]:
        expect(main.get_by_role("heading", name=name)).to_be_visible()
    # An entry ahead, for the forward button.
    tabs.first.click()
    expect(page).to_have_url(channel)
    page.go_back()
    expect(page).to_have_url(settings)

    ask = page.get_by_role("dialog", name="Leave without saving?")
    keep = ask.get_by_role("button", name="Keep editing")
    bar = page.locator("[data-slot=save-bar]")
    cutoff = page.locator("#channel-date-after")
    day = "2020-02-03" if cutoff.input_value() != "2020-02-03" else "2020-02-04"
    cutoff.fill(day)
    expect(bar.get_by_role("status")).to_have_text("1 unsaved change")
    for go in [tabs.first.click, page.go_back, page.go_forward]:
        go()
        expect(ask).to_be_visible()
        keep.click()
        expect(ask).to_have_count(0)
        expect(page).to_have_url(settings)
        expect(cutoff).to_have_value(day)
    bar.get_by_role("button", name="Save").click()
    expect(bar.get_by_role("status")).to_have_text("Saved.")
    own = next(c for c in stored(page, "/api/channels") if c["id"] == channel_id)
    assert own["date_after"] == day, own["date_after"]

    # Another source to preview keeps the interval's form, so nothing asks.
    interval = page.locator("#channel-interval")
    minutes = "45" if interval.input_value() != "45" else "46"
    interval.fill(minutes)
    bar = page.locator("form").filter(has=interval).locator("[data-slot=save-bar]")
    source = page.get_by_role("combobox", name="Preview of")

    def choose(index: int):
        source.click()
        page.get_by_role("option").nth(index).click()

    choose(1)
    expect(page).to_have_url(re.compile(r"[?&]source=\d+$"))
    expect(ask).to_have_count(0)
    expect(interval).to_have_value(minutes)
    bar.get_by_role("button", name="Save").click()
    expect(bar.get_by_role("status")).to_have_text("Saved.")
    intervals = {
        s["poll_interval_minutes"]
        for s in stored(page, "/api/sources")
        if s["channel_id"] == channel_id
    }
    assert intervals == {int(minutes)}, intervals

    # A source's own words go with its form, a word that was only typed too.
    page.locator("details:has(#source-exclude)").evaluate("e => { e.open = true }")
    page.locator("#source-exclude").fill("typed")
    shown = source.inner_text()
    choose(0)
    expect(ask).to_be_visible()
    keep.click()
    expect(source).to_have_text(shown)
    expect(page.locator("#source-exclude")).to_have_value("typed")
    choose(0)
    ask.get_by_role("button", name="Discard and leave").click()
    expect(source).not_to_have_text(shown)

    main.get_by_role("button", name="Stop queueing new videos").click()
    expect(main.get_by_text("New videos are not queued", exact=True)).to_be_visible()
    expect(main.get_by_text("Only Pause channel holds videos already queued.")).to_be_visible()
    main.get_by_role("button", name="Queue new videos", exact=True).click()
    expect(main.get_by_role("button", name="Stop queueing new videos")).to_be_enabled()
    settle(page)
    return "asks on a tab, back, forward and another source, saves the cutoff and the interval"


def check_channel_narrow(page: Page) -> str:
    """At 320 px no name, handle or word cuts a control of the channel page."""
    long = {"name": LONG_NAME, "handle": "@" + "w" * 30, "include_words": ["w" * 100]}
    patch_api(page, "/api/channels", lambda rows, _: [{**c, **long} for c in rows])
    patch_api(
        page,
        "/api/sources",
        lambda rows, _: [{**s, "title": LONG_NAME, "exclude_words": ["w" * 100]} for s in rows],
    )
    page.set_viewport_size({"width": 320, "height": 640})
    controls = page.locator("main").locator("button, input, a, [role=combobox]")
    counts = []
    for tab in ["videos", "shorts", "playlists", "downloads", "settings"]:
        page.goto(f"{BASE}/channels/{MANIFEST['channel_id']}?tab={tab}")
        expect(page.get_by_role("radiogroup", name="Channel section")).to_be_visible()
        settle(page)
        # A section clips what is wider than it, inside the window's edge.
        cut = controls.evaluate_all(
            """all => all.filter((e) => {
                const box = e.getBoundingClientRect()
                let [left, right] = [0, window.innerWidth]
                for (let p = e.parentElement; p; p = p.parentElement) {
                    if (getComputedStyle(p).overflowX !== "clip") continue
                    const section = p.getBoundingClientRect()
                    left = Math.max(left, section.left)
                    right = Math.min(right, section.right)
                }
                return box.width > 0 && (box.left < left || box.right > right)
            }).map((e) => e.outerHTML.slice(0, 200))"""
        )
        assert not cut, f"{tab} cuts {cut}"
        counts.append(controls.count())
    expect(page.get_by_role("button", name="Remove " + "w" * 100)).to_have_count(2)
    return f"{counts} controls"


def check_word_draft(page: Page) -> str:
    """A long word keeps its button on a phone, and a word only typed asks before it goes."""
    patch_api(page, "/api/words", lambda words, _: {**words, "include_words": ["w" * 100]})
    page.set_viewport_size({"width": 320, "height": 640})
    page.goto(BASE + "/live")
    settle(page)
    page.get_by_role("button", name="Toggle Sidebar").click()
    page.get_by_role("link", name="Settings", exact=True).click()
    remove = page.get_by_role("button", name="Remove " + "w" * 100)
    remove.scroll_into_view_if_needed()
    assert in_viewport(page, remove), "the remove button is cut"
    draft = page.locator("#global-exclude")
    draft.fill("typed")
    page.go_back()
    ask = page.get_by_role("dialog", name="Leave without saving?")
    ask.get_by_role("button", name="Keep editing").click()
    expect(ask).to_have_count(0)
    expect(draft).to_have_value("typed")
    draft.fill(" ")
    page.go_back()
    expect(page).to_have_url(BASE + "/live")
    settle(page)
    return "asked about the typed word"


def check_playlist_picker(page: Page) -> str:
    """The playlist picker says once that it could not load, and fills by itself."""
    answers = [{"status": 502, "json": {"detail": "listing the playlists failed"}}, {"json": []}]
    page.route(
        lambda url: path_of(url) == "/api/channel-playlists",
        lambda route: route.fulfill(**answers.pop(0)),
    )
    page.goto(f"{BASE}/channels/{MANIFEST['channel_id']}?tab=settings")
    settle(page)
    page.context.set_offline(True)
    page.get_by_role("button", name="Pick playlists").click()
    dialog = page.get_by_role("dialog", name="Pick playlists")
    failure = dialog.get_by_text("Could not load the playlists. Trying again automatically.")
    expect(failure).to_have_count(1)
    expect(dialog.locator("[data-slot=skeleton]")).to_have_count(0)
    assert len(answers) == 2, "a request went out while offline"
    with page.expect_response(lambda r: path_of(r.url) == "/api/channel-playlists"):
        page.context.set_offline(False)
    expect(failure).to_have_count(1)
    # Longer than the 15 s between two tries.
    expect(dialog.get_by_text("The channel has no playlists.")).to_be_visible(timeout=20_000)
    return "offline and a failed listing, then filled"


def check_settings(page: Page) -> str:
    page.goto(BASE + "/settings")
    for control in (
        "#dl-concurrent",
        "#dl-rate",
        "#dl-daily",
        "#dl-window-enabled",
        "#dl-cookie-profile",
        "#subtitle-lang",
    ):
        expect(page.locator(control)).to_be_visible()
    settle(page)
    # The header holds the only pause, and the Encode page the re-encoding settings.
    expect(page.get_by_role("button", name=re.compile("^Pause"))).to_have_count(1)
    expect(page.get_by_role("heading", name="Re-encoding")).to_have_count(0)
    concurrent, daily = page.locator("#dl-concurrent"), page.locator("#dl-daily")
    form = page.locator("form").filter(has=concurrent)
    bar = page.locator("[data-slot=save-bar]")
    count = bar.get_by_role("status")
    first_value = concurrent.input_value()
    new = 4 if first_value == "3" else 3
    expect(bar).to_have_count(0)
    concurrent.fill(str(new))
    expect(count).to_have_text("1 unsaved change")
    daily.fill("77")
    expect(count).to_have_text("2 unsaved changes")
    concurrent.fill(first_value)
    expect(count).to_have_text("1 unsaved change")
    bar.get_by_role("button", name="Discard").click()
    expect(bar).to_have_count(0)
    expect(daily).not_to_have_value("77")
    # A word taken out and put back is no change, wherever it lands in the list.
    words = page.locator("form").filter(has=page.locator("#global-exclude"))
    first, second = (uuid4().hex for _ in range(2))
    for word in [first, second]:
        words.locator("#global-exclude").fill(word)
        page.keyboard.press("Enter")
    words.locator("button[type=submit]").click()
    expect(count).to_have_text("Saved.")
    words.get_by_role("button", name=f"Remove {first}").click()
    expect(count).to_have_text("1 unsaved change")
    words.locator("#global-exclude").fill(first)
    page.keyboard.press("Enter")
    expect(bar).to_have_count(0)

    concurrent.fill(str(new))
    with page.expect_response(
        lambda r: (
            path_of(r.url) == "/api/download-settings" and r.request.method == "PUT"
        )
    ) as put:
        form.locator("button[type=submit]").click()
    assert 200 <= put.value.status < 300, f"PUT answered {put.value.status}"
    saved = put.value.json()["max_concurrent"]
    assert saved == new, f"PUT saved max_concurrent={saved}, sent {new}"
    expect(count).to_have_text("Saved.")
    expect(concurrent).to_have_value(str(new))
    before = daily.input_value()
    daily.fill("77")
    expect(count).to_have_text("1 unsaved change")
    daily.fill(before)
    expect(bar).to_have_count(0)

    # What is typed while a save runs stays an edit.
    held = hold_puts(page, "/api/download-settings")
    limit = "56" if before == "55" else "55"
    daily.fill(limit)
    submit = form.locator("button[type=submit]")
    put = held_put(page, held, submit.click)
    expect(submit).to_be_disabled()
    concurrent.fill("9")
    put.continue_()
    expect(count).to_have_text("1 unsaved change")
    expect(concurrent).to_have_value("9")
    expect(daily).to_have_value(limit)
    page.set_viewport_size({"width": 1920, "height": 900})
    assert form.bounding_box()["width"] <= 800, "the form spreads over a wide screen"
    settle(page)
    return f"PUT stored max_concurrent={saved}"


def check_encode(page: Page) -> str:
    with page.expect_response(lambda r: path_of(r.url) == "/api/encode") as first:
        page.goto(BASE + "/encode")
    assert first.value.ok, f"/api/encode answered {first.value.status}"
    switch = page.locator("#encode-enabled")
    expect(switch).to_be_visible()
    expect(page.get_by_role("table")).to_have_count(2)
    settle(page)
    tops = [
        part.bounding_box()["y"]
        for part in (
            page.locator("main dl"),
            page.get_by_role("table", name="Waiting"),
            page.get_by_role("table", name="Finished"),
        )
    ]
    assert tops == sorted(tops), f"the summary, the queue and the finished list start at {tops}"
    tune = page.locator("#encode-tune")
    expect(tune).to_be_hidden()
    edit = page.get_by_role("button", name="Edit settings")
    expect(edit).to_have_attribute("aria-expanded", "false")
    edit.click()
    expect(edit).to_have_attribute("aria-expanded", "true")
    expect(tune).to_be_visible()
    before = switch.get_attribute("aria-checked")
    with page.expect_response(
        lambda r: path_of(r.url) == "/api/encode" and r.request.method == "PUT"
    ) as put:
        switch.click()
    assert put.value.ok, f"PUT answered {put.value.status}"
    expect(switch).not_to_have_attribute("aria-checked", before or "")
    settle(page)
    return f"PUT {put.value.status}, enabled={put.value.json()['enabled']}"


def check_unsaved(page: Page) -> str:
    """Unsaved settings ask before a link, back, a reload or a closed tab drops them."""
    ask = page.get_by_role("dialog", name="Leave without saving?")
    keep = ask.get_by_role("button", name="Keep editing")
    leave = ask.get_by_role("button", name="Discard and leave")

    pages = {"/settings": ("Settings", "#dl-concurrent"), "/encode": ("Encode", "#encode-cq")}
    for path, (link, field) in pages.items():
        page.goto(BASE + "/live")
        settle(page)
        page.get_by_role("link", name=link, exact=True).click()
        expect(page.locator("[data-slot=save-bar]")).to_have_count(0)
        # Without a change nothing asks.
        page.get_by_role("link", name="Videos", exact=True).click()
        expect(page).to_have_url(BASE + "/videos")
        page.get_by_role("link", name=link, exact=True).click()
        if path == "/encode":
            page.get_by_role("button", name="Edit settings").click()
        value = "7" if page.locator(field).input_value() != "7" else "6"
        page.locator(field).fill(value)
        for go in [page.get_by_role("link", name="Downloads", exact=True).click, page.go_back]:
            go()
            expect(ask).to_be_visible()
            keep.click()
            expect(ask).to_have_count(0)
            expect(page).to_have_url(BASE + path)
            expect(page.locator(field)).to_have_value(value)
        with page.expect_event("dialog") as asked:
            page.once("dialog", lambda d: d.dismiss())
            page.evaluate("setTimeout(() => location.reload())")
        assert asked.value.type == "beforeunload", f"{path}: {asked.value.type}"
        expect(page.locator(field)).to_have_value(value)
        with page.expect_event("dialog") as asked:
            page.once("dialog", lambda d: d.dismiss())
            page.close(run_before_unload=True)
        assert asked.value.type == "beforeunload", f"{path}: {asked.value.type}"
        page.go_back()
        leave.click()
        expect(page).to_have_url(BASE + "/videos")
        settle(page)
    return "asks on a link, back, a reload and a closed tab"


def check_save_failure(page: Page) -> str:
    """A failed save keeps the values beside its error, and a refetch changes only the others."""
    server = {"daily_limit": 20, "max_concurrent": 2}
    patch_api(page, "/api/download-settings", lambda body, _: {**body, **server})
    page.route(
        lambda url: path_of(url) == "/api/download-settings",
        lambda route: (
            route.fulfill(status=500, json={"detail": "The database is down"})
            if route.request.method == "PUT"
            else route.fallback()
        ),
    )
    page.goto(BASE + "/settings")
    concurrent, daily = page.locator("#dl-concurrent"), page.locator("#dl-daily")
    bar = page.locator("[data-slot=save-bar]")
    concurrent.fill("6")
    bar.get_by_role("button", name="Save").click()
    expect(bar).to_contain_text("The database is down")
    expect(bar.get_by_role("status")).to_have_text("1 unsaved change")
    expect(concurrent).to_have_value("6")
    server.update(daily_limit=11, max_concurrent=9)
    # Longer than the 15 s between two polls of the header's pause.
    expect(daily).to_have_value("11", timeout=20_000)
    expect(concurrent).to_have_value("6")
    concurrent.fill("9")
    expect(bar).to_have_count(0)
    return "error at the bar, the edit outlives a refetch"


def check_save_races(page: Page) -> str:
    """A save drops neither an edit of the same field nor what another device stored."""
    page.goto(BASE + "/settings")
    concurrent = page.locator("#dl-concurrent")
    count = page.locator("[data-slot=save-bar]").get_by_role("status")
    save = page.get_by_role("button", name="Save", exact=True)
    before = concurrent.input_value()
    other = "8" if before != "8" else "7"
    held = hold_puts(page, "/api/download-settings")
    concurrent.fill(other)
    put = held_put(page, held, save.click)
    concurrent.fill(before)
    expect(count).to_have_text("1 unsaved change")
    put.continue_()
    expect(save).to_be_enabled()
    expect(count).to_have_text("1 unsaved change")
    expect(concurrent).to_have_value(before)
    assert stored(page, "/api/download-settings")["max_concurrent"] == int(other)
    put = held_put(page, held, save.click)
    put.continue_()
    expect(count).to_have_text("Saved.")
    assert stored(page, "/api/download-settings")["max_concurrent"] == int(before)

    mine, theirs, later = (uuid4().hex for _ in range(3))
    words = {"include_words": [], "exclude_words": []}
    save_elsewhere(page, "/api/words", {**words, "exclude_words": [theirs]})
    page.locator("#global-exclude").fill(mine)
    page.keyboard.press("Enter")
    save.click()
    expect(page.get_by_role("button", name=f"Remove {theirs}")).to_be_visible()
    assert set(stored(page, "/api/words")["exclude_words"]) == {theirs, mine}
    save_elsewhere(page, "/api/words", {**words, "exclude_words": [theirs, mine, later]})
    page.get_by_role("button", name=f"Remove {theirs}").click()
    save.click()
    expect(page.get_by_role("button", name=f"Remove {later}")).to_be_visible()
    assert set(stored(page, "/api/words")["exclude_words"]) == {mine, later}

    # The values another device stored refuse the edit, and the fields show them.
    now = stored(page, "/api/download-settings")
    keys = ["max_concurrent", "rate_limit_bytes", "daily_limit", "cookie_profile"]
    body = {**{k: now[k] for k in keys}, "window_enabled": False}
    start = "03:10" if now["window_start"] != "03:10" else "03:20"
    save_elsewhere(
        page, "/api/download-settings", {**body, "window_start": start, "window_end": "04:10"}
    )
    page.get_by_label("Window end").fill(start)
    save.click()
    expect(page.locator("form").filter(has=concurrent)).to_contain_text("must differ")
    # Sooner than the header's next poll would bring them.
    expect(page.get_by_label("Window start")).to_have_value(start, timeout=1_000)
    expect(page.get_by_label("Window end")).to_have_value(start)
    return "keeps the same field's edit and another device's changes"


def check_encode_paged_save(page: Page) -> str:
    """A save that answers after a page turn still shows, and the switch keeps it."""
    patch_api(page, "/api/encode", encode_pages)
    page.goto(BASE + "/encode")
    page.get_by_role("button", name="Edit settings").click()
    cq = page.locator("#encode-cq")
    save = page.get_by_role("button", name="Save", exact=True)
    new = "21" if cq.input_value() != "21" else "22"
    cq.fill(new)
    held = hold_puts(page, "/api/encode")
    put = held_put(page, held, save.click)
    pages = page.get_by_role("navigation", name="Waiting pages")
    pages.get_by_role("button", name="Next page").click()
    expect(page.get_by_role("link", name="Waiting 10", exact=True)).to_be_visible()
    put.continue_()
    expect(page.locator("[data-slot=save-bar]").get_by_role("status")).to_have_text("Saved.")
    expect(cq).to_have_value(new)
    put = held_put(page, held, page.locator("#encode-enabled").click)
    assert put.request.post_data_json["cq"] == int(new), "the switch reverts the save"
    put.continue_()
    pages.get_by_role("button", name="Previous page").click()
    expect(page.get_by_role("link", name="Waiting 0", exact=True)).to_be_visible()
    expect(cq).to_have_value(new)
    settle(page)
    assert stored(page, "/api/encode")["cq"] == int(new)

    # The answer comes while a page opened for the first time still loads.
    loading, slow = [], {"on": True}
    page.route(
        lambda url: path_of(url) == "/api/encode" and query_of(url).get("open_offset") == ["20"],
        lambda route: loading.append(route) if slow["on"] else route.fallback(),
    )
    new = "23"
    cq.fill(new)
    put = held_put(page, held, save.click)
    pages.get_by_role("button", name="Page 3").click()
    expect(page).to_have_url(re.compile("qpage=3"))
    put.continue_()
    expect(page.locator("[data-slot=save-bar]").get_by_role("status")).to_have_text("Saved.")
    expect(cq).to_have_value(new)
    slow["on"] = False
    for route in loading:
        route.fallback()
    expect(page.get_by_role("link", name="Waiting 20", exact=True)).to_be_visible()
    settle(page)
    return "kept over a page turn and the switch"


def check_undone_word(page: Page) -> str:
    """A word added and taken out leaves nothing behind when another device adds one."""
    page.goto(BASE + "/encode")
    page.get_by_role("button", name="Edit settings").click()
    mine, theirs = (uuid4().hex for _ in range(2))
    page.locator("#encode-still-words").fill(mine)
    page.keyboard.press("Enter")
    page.get_by_role("button", name=f"Remove {mine}").click()
    now = stored(page, "/api/encode")
    keys = ["enabled", "tune", "cq", "fps_cap", "still_fps_cap", "motion_threshold"]
    body = {k: now[k] for k in [*keys, "still_words", "still_exclude_words"]}
    save_elsewhere(page, "/api/encode", {**body, "still_words": [*now["still_words"], theirs]})
    # Longer than the 15 s between two polls.
    expect(page.get_by_role("button", name=f"Remove {theirs}")).to_be_visible(timeout=20_000)
    expect(page.locator("[data-slot=save-bar]")).to_have_count(0)
    return "no change of its own after a refetch"


def check_session_end(page: Page) -> str:
    """A session that ends covers the app, and what the user typed is there after a login."""
    session = end_session(page)
    page.goto(BASE + "/settings")
    concurrent = page.locator("#dl-concurrent")
    new = "7" if concurrent.input_value() != "7" else "6"
    save = page.get_by_role("button", name="Save", exact=True)
    login = page.get_by_role("link", name="Log in")
    downloads = page.get_by_role("link", name="Downloads", exact=True)
    ask = page.get_by_role("dialog", name="Leave without saving?")
    concurrent.fill(new)

    def covered():
        expect(login).to_be_visible()
        expect(downloads).to_have_count(0)
        assert concurrent.evaluate("e => e.closest('[inert]') !== null"), "the page is not inert"
        page.keyboard.press("Escape")
        for _ in range(3):
            page.keyboard.press("Tab")
            focus = "document.activeElement.closest('[role=dialog]')?.innerText ?? 'the page'"
            assert "Log in" in page.evaluate(focus), "the focus left the wall"
        with page.expect_event("dialog") as asked:
            page.once("dialog", lambda d: d.dismiss())
            login.click(no_wait_after=True)
        assert asked.value.type == "beforeunload"
        expect(login).to_be_visible()

    # The save itself meets the end of the session.
    session["over"] = True
    save.click()
    covered()
    session["over"] = False
    come_back(page)
    expect(login).to_have_count(0)
    expect(page.locator("[data-slot=save-bar]")).not_to_contain_text("Not signed in")
    expect(save).to_be_focused()
    expect(concurrent).to_have_value(new)
    # A dialog is open when the session ends.
    downloads.click()
    expect(ask).to_be_visible()
    session["over"] = True
    come_back(page)
    covered()
    expect(ask).to_have_count(0)
    fresh = page.context.new_page()
    fresh.goto(BASE + "/settings")
    expect(fresh.get_by_role("link", name="Log in")).to_be_visible()
    expect(fresh.locator("main")).to_have_count(0)
    session["over"] = False
    come_back(page)
    expect(ask).to_be_visible()
    ask.get_by_role("button", name="Keep editing").click()
    expect(concurrent).to_have_value(new)
    save.click()
    expect(page.locator("[data-slot=save-bar]").get_by_role("status")).to_have_text("Saved.")
    return "the wall covers the page and gives it back"


def check_wall(page: Page) -> str:
    """Under the login wall nothing scrolls or asks, and a login beside the window lifts it."""
    session = end_session(page)
    page.goto(BASE + "/live")
    page.get_by_role("link", name="Settings", exact=True).click()
    daily = page.locator("#dl-daily")
    limit = "61" if daily.input_value() != "61" else "62"
    daily.fill(limit)
    login = page.get_by_role("link", name="Log in")
    ask = page.get_by_role("dialog", name="Leave without saving?")
    session["over"] = True
    come_back(page)
    expect(login).to_be_visible()
    before = page.evaluate("window.scrollY")
    page.mouse.move(640, 300)
    page.mouse.wheel(0, 600)
    page.go_back()
    page.wait_for_timeout(500)
    assert page.evaluate("window.scrollY") == before, "the covered page scrolls"
    expect(page.get_by_role("dialog")).to_have_count(1)
    expect(login).to_be_visible()
    session["over"] = False
    # Longer than the 15 s between two tries.
    expect(login).to_have_count(0, timeout=20_000)
    expect(ask).to_be_visible()
    ask.get_by_role("button", name="Keep editing").click()
    expect(page).to_have_url(BASE + "/settings")
    expect(daily).to_have_value(limit)
    return "holds the page still, lifts by itself, then asks"


def check_wall_media(page: Page) -> str:
    """The login wall silences a player."""
    if not MANIFEST["media"]:
        return "SKIPPED: no ffmpeg made the media"
    session = end_session(page)
    page.goto(f"{BASE}/videos/{MANIFEST['video_id']}")
    video = page.locator("main video")
    expect(video).to_be_visible()
    video.evaluate("e => { e.muted = true; e.loop = true; return e.play() }")
    assert not video.evaluate("e => e.paused")
    session["over"] = True
    come_back(page)
    expect(page.get_by_role("link", name="Log in")).to_be_visible()
    page.wait_for_function("document.querySelector('main video').paused")
    return "paused"


def check_encode_edits(page: Page) -> str:
    """Unsaved encode settings outlive the switch, a fold and a page that fails to load."""

    def answer(route):
        query = query_of(route.request.url)
        if route.request.method != "GET":
            route.continue_()
        elif query.get("open_offset", ["0"]) != ["0"]:
            route.fulfill(status=500, json={"detail": "down"})
        else:
            response = route.fetch()
            route.fulfill(response=response, json=encode_pages(response.json(), query))

    page.route(lambda url: path_of(url) == "/api/encode", answer)
    page.goto(BASE + "/encode")
    switch, cq = page.locator("#encode-enabled"), page.locator("#encode-cq")
    edit = page.get_by_role("button", name="Edit settings")
    status = page.locator("[data-slot=save-bar]").get_by_role("status")
    edit.click()
    new = "34" if cq.input_value() == "33" else "33"
    cq.fill(new)
    before = switch.get_attribute("aria-checked")
    switch.click()
    expect(switch).not_to_have_attribute("aria-checked", before or "")
    expect(cq).to_have_value(new)
    edit.click()
    expect(cq).to_be_hidden()
    expect(status).to_have_text("1 unsaved change")
    pages = page.get_by_role("navigation", name="Waiting pages")
    pages.get_by_role("button", name="Next page").click()
    expect(page.locator("[data-slot=load-notice]")).to_contain_text("encode jobs")
    expect(status).to_have_text("1 unsaved change")
    page.go_back()
    expect(page.get_by_role("link", name="Waiting 0", exact=True)).to_be_visible()
    edit.click()
    expect(cq).to_have_value(new)
    # A save from the folded line opens the field the browser refuses.
    cq.fill("")
    edit.click()
    page.get_by_role("button", name="Save", exact=True).click()
    expect(cq).to_be_visible()
    expect(cq).to_be_focused()
    cq.fill(new)
    page.get_by_role("button", name="Save", exact=True).click()
    expect(status).to_have_text("Saved.")
    after = stored(page, "/api/encode")
    assert after["cq"] == int(new), "the save dropped the edit"
    assert after["enabled"] == (before == "false"), "the save moved the switch"
    return "kept through the switch, a fold and a failed page"


def check_video(page: Page) -> str:
    video_id = MANIFEST["video_id"]
    if not MANIFEST["media"]:
        page.goto(f"{BASE}/videos/{video_id}")
        expect(page.locator("main")).to_be_visible()
        settle(page)
        return "SKIPPED media assertion: no ffmpeg made the media"
    with page.expect_response(
        lambda r: path_of(r.url) == f"/api/videos/{video_id}/media"
    ) as media:
        page.goto(f"{BASE}/videos/{video_id}")
    status = media.value.status
    assert status in (200, 206), f"media answered {status}"
    expect(page.locator("main video")).to_be_visible()
    settle(page)
    return f"media {status}"


def check_player_width(page: Page) -> str:
    """The player switches between wide and narrow while it plays, and the choice stays."""
    if not MANIFEST["media"]:
        return "SKIPPED: no ffmpeg made the media"
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(f"{BASE}/videos/{MANIFEST['video_id']}")
    player = page.locator("main video")
    title = page.locator("main").get_by_text("Playable smoke video", exact=True)
    widen = page.get_by_role("button", name="Wide view")
    narrow = page.get_by_role("button", name="Narrow view")

    def beside() -> bool:
        video, text = player.bounding_box(), title.bounding_box()
        return text["x"] >= video["x"] + video["width"]

    expect(widen).to_be_visible()
    assert beside(), "the page does not open narrow"
    small = player.bounding_box()["width"]
    audio = page.locator("main audio").bounding_box()["width"]
    assert audio > small * 0.7, f"the audio player is {audio} px under {small} px of video"
    player.evaluate("v => { v.muted = true; v.loop = true; window.player = v; return v.play() }")
    widen.click()
    expect(narrow).to_be_visible()
    assert not beside(), "the title stays beside a wide player"
    assert player.bounding_box()["width"] > small + 200, "the player did not grow"
    kept = player.evaluate("v => v === window.player && !v.paused")
    assert kept, "the switch stopped the playback"

    page.reload()
    expect(narrow).to_be_visible()
    # Too narrow for two columns: no control, and the choice outlives it.
    page.set_viewport_size({"width": 800, "height": 900})
    expect(narrow).to_be_hidden()
    expect(widen).to_be_hidden()
    page.reload()
    expect(player).to_be_visible()
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(narrow).to_be_visible()
    # The card clips what does not fit, so the page itself never scrolls sideways.
    page.set_viewport_size({"width": 320, "height": 640})
    expect(page.locator("[data-slot=sidebar][data-state]")).to_have_count(0)
    for media in [player, page.locator("main audio")]:
        box = media.bounding_box()
        assert box["x"] + box["width"] <= 320, "the player is cut on a phone"
    settle(page)
    return "same player over the switch, choice kept over reloads and a small window"


def check_formats(page: Page) -> str:
    video_id = MANIFEST["video_id"]
    with page.expect_response(
        lambda r: path_of(r.url) == f"/api/videos/{video_id}/formats"
    ) as formats:
        page.goto(f"{BASE}/videos/{video_id}")
    assert formats.value.ok, f"formats answered {formats.value.status}"
    card = page.locator("#format-watch")
    # Collapsed until its title, or the upgrade beside the player, opens it.
    toggle = card.get_by_role("button", name="Formats")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(card.get_by_role("table")).to_have_count(0)
    expect(card.get_by_role("button", name="Probe now")).to_have_count(0)
    page.get_by_role("button", name="Choose format").click()
    expect(toggle).to_be_focused()
    expect(card.get_by_role("button", name="Probe now")).to_be_enabled()
    video = card.get_by_role("table", name="Video formats")
    audio = card.get_by_role("table", name="Audio formats")
    expect(video).to_be_visible()
    # The kept video and the offered audio carry the badges.
    expect(video.locator("[data-slot=badge]")).to_have_count(1)
    expect(audio.locator("[data-slot=badge]")).to_have_count(1)
    # The stored streams start selected, so nothing is picked yet.
    expect(audio.get_by_role("radio", name="Keep stored audio")).to_be_checked()
    expect(video.get_by_role("radio", name="Keep stored video")).to_be_checked()
    expect(card.get_by_role("button", name="Replace", exact=True)).to_be_disabled()
    # The VOD's 137 is another encode of the stored id, so it is selectable.
    expect(video.get_by_role("radio", name="Select format 137")).to_be_enabled()
    # The seed's stored streams carry no size: 1100 kbps over 2 s.
    stored_row = video.locator("tbody tr").filter(
        has=page.get_by_role("radio", name="Keep stored video")
    )
    expect(stored_row).to_contain_text("≈ 269 KiB")
    # The stored 140 came from YouTube, so its listed row stands for it.
    kept_audio = audio.locator("tbody tr").filter(
        has=page.get_by_role("radio", name="Keep stored audio")
    )
    expect(kept_audio).to_have_count(1)
    expect(kept_audio).to_contain_text("YouTube, stored")
    expect(kept_audio).to_contain_text("140")
    # The stored stream comes first, above the better formats.
    expect(audio.locator("tbody tr").first).to_contain_text("YouTube, stored")
    audio.get_by_role("radio", name="Select format 251").check()
    expect(card.get_by_role("button", name="Replace with 251")).to_be_enabled()
    settle(page)
    rows = video.locator("tbody tr").count() + audio.locator("tbody tr").count()
    return f"{rows} rows"


LONG_NAME = "International Official Archive Channel 神椿スタジオ公式 " * 3
PAGES = ["/", "/live", "/videos", "/downloads", "/encode", "/settings"]


def check_narrow(page: Page) -> str:
    """The header stays usable and no page scrolls sideways, whatever the names hold."""
    until = "2999-01-01T00:00:00Z"
    patch_api(
        page, "/api/channels", lambda rows, _: [{**c, "name": LONG_NAME} for c in rows]
    )
    patch_api(
        page, "/api/download-settings", lambda s, _: {**s, "blocked_until": until}
    )
    patch_api(
        page,
        "/api/cookie-profiles",
        lambda _names, _query: [
            {
                "name": "members-main-profile",
                "account_name": None,
                "account_handle": None,
                "blocked_until": until,
            }
        ],
    )
    channel = f"/channels/{MANIFEST['channel_id']}"
    tabs = [channel, f"{channel}?tab=downloads", f"{channel}?tab=settings"]
    paths = [*PAGES, *tabs, f"/videos/{MANIFEST['video_id']}"]
    widths = [320, 375, 768, 1280, 2560]
    sidebar = page.locator("[data-slot=sidebar][data-state]")
    for path in paths:
        page.set_viewport_size({"width": widths[0], "height": 640})
        page.goto(BASE + path)
        pause = page.locator("header").get_by_role("button", name="Pause")
        expect(pause).to_be_visible()
        settle(page)
        title = page.locator("header h1")
        assert in_viewport(page, title), f"{path}: title outside"
        readable = title.evaluate("e => e.clientWidth >= Math.min(e.scrollWidth, 80)")
        assert readable, f"{path}: title squeezed"
        assert in_viewport(page, pause), f"{path}: pause control outside"
        for width in widths:
            page.set_viewport_size({"width": width, "height": 640})
            # The desktop sidebar mounts once the page has switched its layout.
            expect(sidebar).to_have_count(1 if width >= 768 else 0)
            header = page.locator("header").bounding_box()
            for block in ["YouTube block until", "members-main-profile refused"]:
                line = page.locator("p", has_text=block)
                expect(line).to_be_visible()
                top = line.bounding_box()["y"]
                assert top >= header["y"] + header["height"], f"{path}: {block} in the header"
            wide = page.evaluate("document.documentElement.scrollWidth")
            assert wide <= width, f"{path} is {wide} px wide in a {width} px viewport"
    return f"{len(paths)} pages at {widths}"


def check_sidebar(page: Page) -> str:
    page.set_viewport_size({"width": 375, "height": 720})
    page.goto(BASE + "/")
    toggle = page.get_by_role("button", name="Toggle Sidebar")
    sheet = page.get_by_role("dialog", name="Sidebar")
    channel = f"/channels/{MANIFEST['channel_id']}"
    # The last two choose the page that is already open, then the logo.
    for href in ["/downloads", channel, channel, "/"]:
        toggle.click()
        expect(sheet).to_be_visible()
        sheet.locator(f"a[href='{href}']").first.click()
        expect(sheet).to_have_count(0)
        expect(page).to_have_url(BASE + href)
    settle(page)

    page.set_viewport_size({"width": 1280, "height": 720})
    page.reload()
    sidebar = page.locator("[data-slot=sidebar][data-state]")
    expect(sidebar).to_have_attribute("data-state", "expanded")
    for state in ["collapsed", "expanded"]:
        toggle.click()
        expect(sidebar).to_have_attribute("data-state", state)
        page.reload()
        expect(sidebar).to_have_attribute("data-state", state)
    settle(page)
    return "closes on each destination, keeps its state over a reload"


def check_titles(page: Page) -> str:
    titles = {
        "/": "Home",
        "/downloads": "Downloads",
        f"/channels/{MANIFEST['channel_id']}": "E2E Main",
        f"/videos/{MANIFEST['video_id']}": "Playable smoke video",
    }
    for path, name in titles.items():
        page.goto(BASE + path)
        expect(page).to_have_title(re.compile(rf"^{name}\b.*savetube$"))
        settle(page)
    return ", ".join(titles.values())


ENCODE_JOB = {
    "id": 1,
    "video_id": MANIFEST["video_id"],
    "title": LONG_NAME,
    "state": "failed",
    "profile": "av1",
    "source_size": 2_000_000,
    "result_size": None,
    "reason": "The encoded file is too short",
    "log_tail": "last log line",
    "created_at": "2026-10-01T00:00:00Z",
    "finished_at": "2026-10-01T01:00:00Z",
    "dismissed": False,
}
QUEUED_JOB = {**ENCODE_JOB, "id": 2, "state": "queued", "reason": None, "log_tail": None}


def encode_pages(body, query):
    """Both encode lists with 30 jobs, named by their place in the list."""

    def rows(job, name, key):
        offset = int(query.get(key, ["0"])[0])
        titles = [{"id": offset + i, "title": f"{name} {offset + i}"} for i in range(10)]
        return {"total": 30, "items": [{**job, **t} for t in titles]}

    return {
        **body,
        "waiting": rows(QUEUED_JOB, "Waiting", "open_offset"),
        "finished": rows(ENCODE_JOB, "Finished", "finished_offset"),
    }


def check_paging(page: Page) -> str:
    """Page 2 starts at the top of its list, under a header that stays."""

    def fill(body, query):
        offset = int(query.get("offset", ["0"])[0])
        rows = [
            {**body["items"][0], "id": f"fake{offset + i:07}", "title": f"Row {offset + i}"}
            for i in range(50)
        ]
        return {"total": 120, "items": rows}

    # Only the first page holds a row to copy.
    page.route(
        lambda url: path_of(url) == "/api/videos",
        lambda route: route.fulfill(
            json=fill(page.request.get(BASE + "/api/videos").json(), query_of(route.request.url))
        ),
    )
    page.set_viewport_size({"width": 1280, "height": 720})
    page.goto(BASE + "/videos")
    expect(page.get_by_role("link", name="Row 0", exact=True)).to_be_visible()
    page.get_by_role("button", name="Next page").click()
    first = page.get_by_role("link", name="Row 50", exact=True)
    expect(first).to_be_visible()
    assert in_viewport(page, first), "page 2 does not start at its first row"
    header = page.get_by_role("columnheader").first
    page.mouse.move(700, 400)
    page.mouse.wheel(0, 900)
    expect(first).not_to_be_in_viewport()
    assert in_viewport(page, header), "the column header scrolled away"
    settle(page)

    # The second list of a page starts far below the page's own top. A low viewport
    # puts the list's top above it once the pager is in view.
    page.set_viewport_size({"width": 1280, "height": 400})
    patch_api(page, "/api/encode", encode_pages)
    page.goto(BASE + "/encode")
    expect(page.get_by_role("link", name="Finished 0", exact=True)).to_be_visible()
    pages = page.get_by_role("navigation", name="Finished pages")
    pages.get_by_role("button", name="Next page").click()
    first = page.get_by_role("link", name="Finished 10", exact=True)
    expect(first).to_be_visible()
    assert in_viewport(page, first), "page 2 of the second list does not start at its first row"
    assert first.bounding_box()["y"] < 200, "page 2 of the second list starts low"
    settle(page)
    return "page 2 starts at its first row on both lists, header stays"


def fail_api(page: Page, switch: dict[str, bool]) -> None:
    """Answer every /api request but /api/me with a 500 while `switch["down"]` holds."""
    page.context.route(
        lambda url: is_api(url) and path_of(url) != "/api/me",
        lambda route: (
            route.fulfill(status=500, json={"detail": "down"})
            if switch["down"]
            else route.continue_()
        ),
    )


def check_load_failure(page: Page) -> str:
    """Every page names a failed load once, and shows no zero, no Retry and no Loading."""
    fail_api(page, {"down": True})
    # What only the page itself loads, beside the header's and the sidebar's data.
    paths = {
        "/": "statistics",
        "/live": "jobs",
        "/videos": "videos",
        "/downloads": "jobs",
        "/encode": "encode jobs",
        "/settings": "title words",
        f"/channels/{MANIFEST['channel_id']}": "sources",
        f"/channels/{MANIFEST['channel_id']}?tab=downloads": "sources",
        f"/videos/{MANIFEST['video_id']}": "the video",
    }
    # Side by side, because each page spends seconds on its quick retries.
    tabs = [page.context.new_page() for _ in paths]
    for path, tab in zip(paths, tabs, strict=True):
        tab.goto(BASE + path)
    for (path, own), tab in zip(paths.items(), tabs, strict=True):
        notice = tab.locator("[data-slot=load-notice]")
        expect(notice).to_contain_text("channels")
        expect(notice).to_contain_text(re.compile(rf"(: |, ){own}[,.]"))
        # The slowest query has used up its quick retries.
        expect(tab.locator("main [data-slot=skeleton]")).to_have_count(0)
        expect(tab.get_by_text("Channels", exact=True)).to_be_visible()
        text = tab.locator("body").inner_text()
        expect(tab.get_by_role("button", name="Retry", exact=True)).to_have_count(0)
        for word in ["Loading", "down\n"]:
            assert word not in text, f"{path} shows {word!r}"
        assert text.count("Trying again") == 1, f"{path} repeats the failure"
    return f"{len(paths)} pages"


def check_data_kept(page: Page) -> str:
    """A page keeps its data through a failed refetch."""
    switch = {"down": False}
    fail_api(page, switch)
    notice = page.locator("[data-slot=load-notice]")
    page.goto(BASE + "/downloads")
    row = page.get_by_role("link", name="Playable smoke video", exact=True)
    expect(row).to_be_visible()
    switch["down"] = True
    expect(notice).to_contain_text("jobs")
    expect(row).to_be_visible()
    return "rows stay beside the notice"


def check_recovery(page: Page) -> str:
    """A failed page fills by itself."""
    switch = {"down": True}
    fail_api(page, switch)
    notice = page.locator("[data-slot=load-notice]")
    page.goto(BASE + "/")
    expect(notice).to_contain_text("statistics")
    switch["down"] = False
    # Longer than the 15 s between two tries.
    expect(notice).to_be_hidden(timeout=20_000)
    expect(page.locator("main [data-slot=card]").nth(2)).to_be_visible()
    expect(page.get_by_text(re.compile(r"^Channels \(\d+\)$"))).to_be_visible()
    return "recovered without a reload"


def check_failed_page(page: Page) -> str:
    """Through a retry, a page that fails shows no other page's rows, and a refusal stays one."""
    refused = page.context.new_page()
    refused.route(
        lambda url: path_of(url) == "/api/jobs",
        lambda route: route.fulfill(status=404, json={"detail": "No such list"}),
    )
    refused.goto(BASE + "/downloads")
    refusal = refused.locator("[data-slot=load-notice]")
    expect(refusal).to_contain_text("jobs: No such list")
    refused.evaluate(
        """() => {
            const notice = document.querySelector("[data-slot=load-notice]")
            window.seen = []
            new MutationObserver(() => window.seen.push(notice.innerText)).observe(notice, {
                childList: true, subtree: true, characterData: true,
            })
        }"""
    )

    def answer(route):
        query = query_of(route.request.url)
        if query.get("open_offset", ["0"]) != ["0"]:
            route.fulfill(status=500, json={"detail": "down"})
            return
        response = route.fetch()
        route.fulfill(response=response, json=encode_pages(response.json(), query))

    page.route(lambda url: path_of(url) == "/api/encode", answer)
    page.goto(BASE + "/encode")
    rows = page.get_by_role("link", name=re.compile(r"^Waiting \d+$"))
    count = page.get_by_role("heading", name=re.compile(r"^Waiting \(\d+\)"))
    expect(rows).to_have_count(10)
    expect(count).to_be_visible()
    pages = page.get_by_role("navigation", name="Waiting pages")
    pages.get_by_role("button", name="Next page").click()
    expect(page.locator("[data-slot=load-notice]")).to_contain_text("encode jobs")
    with page.expect_request(lambda r: path_of(r.url) == "/api/encode", timeout=20_000):
        pass
    # The quick retries of this try take 3 s, and the page renders it at once.
    page.wait_for_timeout(500)
    assert rows.count() == 0, "page 1's rows stand in for the failed page"
    assert count.count() == 0, "page 1's count stands in for the failed page"
    seen = refused.evaluate("window.seen")
    assert not any("Trying again" in text for text in seen), "a refusal reads as a retry"
    return "no rows of another page, a refusal stays"


def check_offline(page: Page) -> str:
    """A page opened while the browser is offline says so, and fills when it is back."""
    page.goto(f"{BASE}/channels/{MANIFEST['channel_id']}")
    notice = page.locator("[data-slot=load-notice]")
    settle(page)
    page.context.set_offline(True)
    page.get_by_role("link", name="E2E Other").first.click()
    expect(notice).to_contain_text("videos")
    expect(page.locator("main [data-slot=skeleton]")).to_have_count(0)
    page.context.set_offline(False)
    expect(notice).to_be_hidden()
    settle(page)
    return "named the missing data, then filled"


def open_words_step(page: Page):
    """The add-channel dialog on a phone, at the title words of a scanned channel."""
    entry = {"id": "fake0000001", "title": "Scanned title"}
    scan = {
        "url": "https://www.youtube.com/@e2e",
        "channel_id": "UCfake",
        "handle": "@e2e",
        "name": "Scanned channel",
        "avatar_url": None,
        "tabs": {"videos": [entry], "shorts": None, "streams": None},
        "playlists": [],
        "memberships": [],
        "suggestions": [],
    }
    page.route(lambda url: path_of(url) == "/api/channel-scan", lambda r: r.fulfill(json=scan))
    page.set_viewport_size({"width": 375, "height": 720})
    page.goto(BASE + "/")
    page.get_by_role("button", name="Toggle Sidebar").click()
    page.get_by_role("button", name="Add channel").click()
    dialog = page.get_by_role("dialog", name="Add channel")
    dialog.get_by_role("textbox", name="Channel URL").fill(scan["url"])
    dialog.get_by_role("button", name="Scan", exact=True).click()
    step = dialog.get_by_role("button", name="Next", exact=True)
    step.click()
    step.click()
    return dialog, step


def check_add_channel(page: Page) -> str:
    """On a phone, a failed title preview retries by itself, and the added channel shows."""
    previews = {"down": True}

    def preview(route):
        if previews["down"]:
            route.fulfill(status=500, json={"detail": "down"})
        else:
            route.fulfill(json=[{"title": "Scanned title", "kept": True}])

    def create(route):
        if route.request.method != "POST":
            route.continue_()
            return
        channels = page.request.get(BASE + "/api/channels").json()
        added = next(c for c in channels if c["id"] == MANIFEST["channel_id"])
        route.fulfill(status=201, json={**added, "sources": []})

    page.route(lambda url: path_of(url) == "/api/title-preview", preview)
    page.route(lambda url: path_of(url) == "/api/channels", create)
    dialog, step = open_words_step(page)
    expect(dialog.get_by_text("Could not load the title preview")).to_be_visible()
    previews["down"] = False
    # Longer than the 15 s between two tries.
    expect(dialog.get_by_text("Kept (1)")).to_be_visible(timeout=20_000)
    step.click()
    dialog.get_by_role("button", name="Save and start downloads").click()
    expect(page).to_have_url(f"{BASE}/channels/{MANIFEST['channel_id']}")
    expect(page.get_by_role("dialog")).to_have_count(0)
    settle(page)
    return "preview retried, sidebar closed on the added channel"


def check_refused_preview(page: Page) -> str:
    """A refused title preview stays a refusal while the user's return tries it again."""
    held, answer = [], {"now": True}

    def refuse(route):
        if answer["now"]:
            route.fulfill(status=422, json={"detail": "No such words"})
        else:
            held.append(route)

    page.route(lambda url: path_of(url) == "/api/title-preview", refuse)
    dialog, _ = open_words_step(page)
    refusal = dialog.get_by_text("Could not load the title preview: No such words")
    expect(refusal).to_be_visible()
    answer["now"] = False
    with page.expect_request(lambda r: path_of(r.url) == "/api/title-preview"):
        come_back(page)
    # The page renders the running try at once.
    page.wait_for_timeout(300)
    expect(refusal).to_be_visible()
    expect(dialog.get_by_text("Trying again")).to_have_count(0)
    for route in held:
        route.fulfill(status=422, json={"detail": "No such words"})
    return "no word of a retry"


def check_stacked_rows(page: Page) -> str:
    """The Encode lists open a failed row by keyboard, and it stays open when the layout swaps."""
    patch_api(
        page,
        "/api/encode",
        lambda body, _: {
            **body,
            "waiting": {"total": 1, "items": [QUEUED_JOB]},
            "finished": {"total": 1, "items": [ENCODE_JOB]},
        },
    )
    page.set_viewport_size({"width": 320, "height": 640})
    page.goto(BASE + "/encode")
    waiting = page.get_by_role("list", name="Waiting").get_by_role("listitem")
    failed = page.get_by_role("list", name="Finished").get_by_role("listitem")
    expect(failed).to_have_count(1)
    expect(page.get_by_role("table")).to_have_count(0)
    # Only a row with details offers to open.
    expect(waiting.get_by_role("button")).to_have_count(1)
    expect(failed.get_by_role("button", name="Requeue")).to_be_visible()
    details = failed.locator("button[aria-expanded]")
    expect(details).to_have_attribute("aria-expanded", "false")
    expect(failed.get_by_text(ENCODE_JOB["log_tail"])).to_have_count(0)
    details.focus()
    page.keyboard.press("Enter")
    expect(details).to_have_attribute("aria-expanded", "true")
    expect(failed.get_by_text(ENCODE_JOB["log_tail"])).to_be_visible()
    settle(page)
    page.set_viewport_size({"width": 1280, "height": 720})
    expect(page.get_by_role("table")).to_have_count(2)
    finished = page.get_by_role("table", name="Finished")
    expect(finished.get_by_role("button", name="Requeue")).to_be_visible()
    details = finished.locator("button[aria-expanded]")
    for expanded, shown in [("true", 1), ("false", 0), ("true", 1)]:
        expect(details).to_have_attribute("aria-expanded", expanded)
        expect(finished.get_by_text(ENCODE_JOB["log_tail"])).to_have_count(shown)
        details.press("Enter")
    return "rows and tables open by keyboard, an open row survives the swap"


def check_job_rows(page: Page) -> str:
    """A phone shows the job lists as rows that say what comes next and open by keyboard."""
    page.set_viewport_size({"width": 320, "height": 640})
    page.goto(BASE + "/downloads")
    rows = page.get_by_role("list", name="Finished").get_by_role("listitem")
    failed = rows.filter(has_text="Unlisted upload")
    expect(failed).to_contain_text("Nothing retries it")
    expect(failed.get_by_role("button", name="Retry now")).to_be_visible()
    expect(page.get_by_role("table")).to_have_count(0)
    expect(failed.get_by_role("button", name="Dismiss")).to_have_count(0)
    details = failed.locator("button[aria-expanded]")
    details.focus()
    page.keyboard.press("Enter")
    expect(details).to_have_attribute("aria-expanded", "true")
    expect(failed.locator("pre")).to_be_visible()
    # A row stays open when the width changes the list's layout.
    page.set_viewport_size({"width": 1280, "height": 720})
    expect(page.get_by_role("table", name="Finished")).to_be_visible()
    opener = page.get_by_role("button", name="Details of Unlisted upload")
    expect(opener).to_have_attribute("aria-expanded", "true")
    page.set_viewport_size({"width": 320, "height": 640})
    expect(rows.first).to_be_visible()
    expect(details).to_have_attribute("aria-expanded", "true")
    failed.get_by_role("button", name="Dismiss").press("Enter")
    expect(failed).to_have_count(0)
    # The next row takes the focus, not the top of the page.
    expect(page.get_by_role("button", name="Details of Flaky upload")).to_be_focused()
    waiting = page.get_by_role("list", name="Queued").get_by_role("listitem")
    expect(waiting.filter(has_text="Second upload")).to_contain_text("E2E Main")
    settle(page)
    page.goto(BASE + "/live")
    missed = page.get_by_role("list", name="Streams").get_by_role("listitem")
    expect(missed.filter(has_text="Missed stream")).to_contain_text("ended before detection")
    expect(page.get_by_role("table")).to_have_count(0)
    settle(page)
    page.goto(f"{BASE}/channels/{MANIFEST['channel_id']}?tab=downloads")
    own = page.get_by_role("list", name="Finished").get_by_role("listitem")
    expect(own.filter(has_text="Members talk 12")).to_contain_text("member cookie profile")
    expect(page.get_by_role("table")).to_have_count(0)
    settle(page)
    return "rows on Downloads, Live and the channel"


def check_job_focus(page: Page) -> str:
    """The focus stays in the list after Retry now and Dismiss, also when they fail."""

    def fail(route):
        route.fulfill(status=500, json={"detail": "down"})

    def retries(url):
        return re.fullmatch(r"/api/jobs/\d+/retry", path_of(url)) is not None

    def dismisses(url):
        return path_of(url) == "/api/attention/dismiss"

    page.goto(BASE + "/downloads")
    table = page.get_by_role("table", name="Finished")
    short = table.get_by_role("row").filter(has=page.get_by_role("link", name="A short"))
    details = page.get_by_role("button", name="Details of A short")
    retry = short.get_by_role("button", name="Retry now")
    dismiss = page.get_by_role("button", name="Dismiss")

    # After a failed request the row is still there, and so is the focus.
    page.route(retries, fail)
    with page.expect_response(lambda r: retries(r.url)):
        retry.press("Enter")
    expect(details).to_be_focused()
    page.route(dismisses, fail)
    details.press("Enter")
    with page.expect_response(lambda r: dismisses(r.url)):
        dismiss.press("Enter")
    expect(details).to_be_focused()
    page.unroute_all()

    # The user moves on before the answer comes, so the focus stays with the user.
    elsewhere = page.get_by_role("button", name="Details of Flaky upload")

    def move_on(route):
        elsewhere.focus()
        route.fulfill(status=204)

    page.route(dismisses, move_on)
    with page.expect_response(lambda r: dismisses(r.url)):
        dismiss.press("Enter")
    expect(dismiss).to_be_enabled()
    expect(elsewhere).to_be_focused()
    page.unroute_all()

    # The retried row leaves the list, so the next one takes the focus.
    retry.press("Enter")
    expect(short).to_have_count(0)
    expect(page.get_by_role("button", name="Details of Processing stream")).to_be_focused()
    settle(page)
    return "failed, slow and successful actions keep the focus"


def check_next_events(page: Page) -> str:
    """A failure the seed has no row for says what comes next, by kind and video state."""
    stored = "The video is stored."
    deleted = "The video was deleted, so no retry runs."
    taken = "Another job took over."
    absent = "The archive does not hold the video, so nothing is replaced."
    later = {"event": "later", "at": "2999-01-01T00:00:00Z"}
    cases = [
        ("archive", "complete", None, stored),
        ("archive", "staged", None, stored),
        ("archive", "deleted", None, deleted),
        ("archive", "downloading", None, taken),
        ("record", "complete", None, stored),
        ("record", "staged", None, stored),
        ("record", "deleted", None, deleted),
        ("record", "downloading", None, taken),
        ("record", "failed", later, re.compile(r"A poll after .+ downloads the video instead\.")),
        (
            "record",
            "failed",
            {**later, "at": None},
            "A poll downloads the video once the live is over.",
        ),
        ("replace", "complete", None, taken),
        ("replace", "staged", None, absent),
        ("replace", "failed", None, absent),
        ("replace", "deleted", None, deleted),
    ]

    def failures(body, query):
        if "failed" not in query.get("state", []):
            return body
        job = next(j for j in body if j["state"] == "failed")
        return [
            {**job, "id": 9000 + i, "kind": kind, "video_state": state, "next": following}
            for i, (kind, state, following, _) in enumerate(cases)
        ]

    patch_api(page, "/api/jobs", failures)
    page.goto(BASE + "/downloads")
    rows = page.get_by_role("table", name="Finished").locator("tbody tr")
    expect(rows).to_have_count(len(cases))
    expect(rows).to_contain_text([words for *_, words in cases])
    settle(page)
    return f"{len(cases)} kinds and video states"


def check_table_width(page: Page) -> str:
    """No width beside the sidebar hides a job list's state or actions."""
    channel = f"/channels/{MANIFEST['channel_id']}?tab=downloads"
    lists = {
        "/downloads": "Finished",
        channel: "Finished",
        "/live": "Streams",
        "/encode": "Finished",
    }
    # The seed holds no encode job.
    patch_api(page, "/api/encode", encode_pages)
    widths = [768, 900, 1023, 1024, 1100, 1279, 1280]
    sidebar = page.locator("[data-slot=sidebar][data-state]")
    for path, name in lists.items():
        page.goto(BASE + path)
        for width in widths:
            page.set_viewport_size({"width": width, "height": 720})
            expect(sidebar).to_have_attribute("data-state", "expanded")
            role = "table" if width >= 1280 else "list"
            jobs = page.get_by_role(role, name=name, exact=True)
            expect(jobs).to_be_visible()
            expect(page.get_by_role("table")).to_have_count(
                0 if role == "list" else 1 if path == "/live" else 2
            )
            hidden = page.locator("[data-slot=table-container]").evaluate_all(
                "boxes => boxes.filter(b => b.scrollWidth > b.clientWidth).length"
            )
            assert hidden == 0, f"{path} scrolls a table sideways at {width} px"
            for button in jobs.get_by_role("button").all():
                box = button.bounding_box()
                assert box and box["x"] + box["width"] <= width, (
                    f"{path} hides a button at {width} px"
                )
        settle(page)
    return f"{len(lists)} pages at {widths}"


def check_failed_jobs(page: Page) -> str:
    """While jobs fail to load, a channel shows no heading with nothing under it."""
    path = f"{BASE}/channels/{MANIFEST['channel_id']}?tab=downloads"

    def fail(only=None):
        def answer(route):
            if only and query_of(route.request.url).get("state") != [only]:
                route.continue_()
            else:
                route.fulfill(status=500, json={"detail": "down"})

        page.unroute_all()
        page.route(lambda url: path_of(url) == "/api/jobs", answer)

    fail(only="queued")
    page.goto(path)
    expect(page.locator("[data-slot=load-notice]")).to_contain_text("jobs")
    expect(page.locator("main [data-slot=skeleton]")).to_have_count(0)
    for name, count in {"Downloading now": 1, "Queued": 0, "Recently finished": 1}.items():
        expect(page.locator("main").get_by_role("heading", name=name)).to_have_count(count)

    fail()
    page.goto(path)
    # A new document, so nothing of the first load is left.
    expect(page.locator("[data-slot=load-notice]")).to_contain_text("jobs")
    expect(page.locator("main [data-slot=skeleton]")).to_have_count(0)
    expect(page.get_by_role("radiogroup", name="Channel section")).to_be_visible()
    for name in ["Downloading now", "Queued", "Recently finished"]:
        expect(page.locator("main").get_by_role("heading", name=name)).to_have_count(0)
    return "no empty heading"


CHECKS = [
    ("Home", check_home),
    ("Attention", check_attention),
    ("Attention groups", check_attention_groups),
    ("Dismiss undo", check_dismiss_undo),
    ("First channel", check_first_channel),
    ("Pause", check_pause),
    ("Channel pause", check_channel_pause),
    ("Failed word", check_failed_word),
    ("Reduced motion", check_reduced_motion),
    ("Storage", check_storage),
    ("Chart", check_chart),
    ("Sources waiting", check_sources_waiting),
    ("Videos", check_videos),
    ("Video list", check_video_list),
    ("Search", check_search),
    ("Back link", check_back_link),
    ("Failure note", check_failure_note),
    ("Live", check_live),
    ("Downloads", check_downloads),
    ("Channel", check_channel),
    ("Channel search", check_channel_search),
    ("Channel settings", check_channel_settings),
    ("Channel narrow", check_channel_narrow),
    ("Word draft", check_word_draft),
    ("Playlist picker", check_playlist_picker),
    ("Settings", check_settings),
    ("Encode", check_encode),
    ("Unsaved changes", check_unsaved),
    ("Save failure", check_save_failure),
    ("Encode edits", check_encode_edits),
    ("Save races", check_save_races),
    ("Encode paged save", check_encode_paged_save),
    ("Undone word", check_undone_word),
    ("Session end", check_session_end),
    ("Wall", check_wall),
    ("Wall media", check_wall_media),
    ("Video", check_video),
    ("Player width", check_player_width),
    ("Formats", check_formats),
    ("Narrow", check_narrow),
    ("Sidebar", check_sidebar),
    ("Titles", check_titles),
    ("Paging", check_paging),
    ("Load failure", check_load_failure),
    ("Data kept", check_data_kept),
    ("Recovery", check_recovery),
    ("Failed page", check_failed_page),
    ("Offline", check_offline),
    ("Add channel", check_add_channel),
    ("Refused preview", check_refused_preview),
    ("Stacked rows", check_stacked_rows),
    ("Job rows", check_job_rows),
    ("Job focus", check_job_focus),
    ("Next events", check_next_events),
    ("Table width", check_table_width),
    ("Failed jobs", check_failed_jobs),
]
# These make the API or the network fail on purpose, so errors are no problem there.
FAILING_API = {
    check_save_failure,
    check_encode_edits,
    check_session_end,
    check_wall,
    check_wall_media,
    check_load_failure,
    check_data_kept,
    check_recovery,
    check_failed_page,
    check_offline,
    check_add_channel,
    check_refused_preview,
    check_playlist_picker,
    check_job_focus,
    check_failed_jobs,
    check_pause,
    check_channel_pause,
    check_failed_word,
}


def run(playwright, name, check) -> bool:
    problems: list[str] = []
    # A browser per check: Chrome 159 started by Playwright quits by itself, with
    # exit code 0, about 30 s after its launch.
    browser = playwright.chromium.launch(channel="chrome", headless=True)
    context = browser.new_context(base_url=BASE)

    def outside(route):
        req = route.request
        if req.resource_type == "image":
            route.fulfill(status=200, content_type="image/png", body=PIXEL)
        else:
            problems.append(f"external request: {req.method} {req.url}")
            route.abort()

    context.route(lambda url: not url.startswith(BASE + "/"), outside)
    # On the context, so the pages a check opens beside its first one count too.
    context.on(
        "console",
        lambda m: (
            m.type == "error"
            and check not in FAILING_API
            and problems.append(f"console error: {m.text} at {m.location}")
        ),
    )
    context.on("weberror", lambda e: problems.append(f"page error: {e.error}"))
    context.on(
        "response",
        lambda r: (
            is_api(r.url)
            and r.status >= 400
            and check not in FAILING_API
            and problems.append(f"api {r.request.method} {r.url} -> {r.status}")
        ),
    )
    context.on(
        "requestfailed",
        lambda r: (
            is_api(r.url)
            and "ERR_ABORTED" not in (r.failure or "")
            and problems.append(f"api {r.method} {r.url} failed: {r.failure}")
        ),
    )
    page = context.new_page()
    detail = ""
    try:
        detail = check(page)
    except Exception as e:  # noqa: BLE001 -- one failing check must not stop the others
        problems.append(f"assertion: {type(e).__name__}: {e}")
        traceback.print_exc(file=sys.stderr)
    finally:
        browser.close()
    status = "FAIL" if problems else "PASS"
    print(f"{status} {name}: {detail}", flush=True)
    for p in problems:
        print(f"    {p}", flush=True)
    return not problems


def main() -> int:
    with sync_playwright() as p:
        results = [run(p, name, check) for name, check in CHECKS[GROUP - 1 :: GROUPS]]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
