"""yt-dlp embedded as a library. One YoutubeDL instance per download, never shared."""

import re
import shutil
import threading
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp.plugins import load_all_plugins
from yt_dlp.postprocessor import PostProcessor

from savetube.joblog import CHALLENGE_LOG
from savetube.layout import OUTTMPL
from savetube.logs import YtdlpLogger

DEFAULT_FORMAT = "bv*+ba/b"
# Resolution, then fps, then HDR over SDR, then AV1 over VP9 over H.264. Fields
# given here go before the YouTube extractor's own, whose `source` field ranks
# Premium VP9 (616) above AV1. Audio-only formats tie on all four, so the audio
# pick holds. `hdr:12` ranks dynamic ranges up to 12-bit, HDR first.
FORMAT_SORT = ["res", "fps", "hdr:12", "vcodec:av01"]

# YoutubeDL loads plugins on first use, unlocked. Two threads creating the first
# instances at once import the bgutil plugin twice, and yt-dlp prints the failed
# registration as a raw traceback on stderr.
load_all_plugins()

# yt-dlp's `-t sleep` preset. The yt-dlp wiki puts the limits near 300
# videos/hour as a guest and 2000/hour logged in, and warns that a logged-in
# account risks a temporary or permanent ban:
# https://github.com/yt-dlp/yt-dlp/wiki/Extractors#youtube
_SLEEP = {
    "sleep_interval_requests": 0.75,
    "sleep_interval": 10,
    "max_sleep_interval": 20,
    "sleep_interval_subtitles": 5,
}

# Seconds between retries while a scheduled stream has not started.
WAIT_FOR_VIDEO = (30, 120)
# A params key of savetube's, not yt-dlp's: the Unix time after which a
# recording stops waiting for its stream to start. `download` takes it out.
WAIT_UNTIL = "savetube_wait_until"
# A params key of savetube's: refuse a degraded format list (`degraded`).
# `download` takes it out.
REFUSE_DEGRADED = "savetube_refuse_degraded"
# The tallest pick a degraded format list gives. YouTube throttling a session
# serves members-only videos as the progressive 360p format 18 alone, while a
# later probe offers 1080p.
DEGRADED_HEIGHT = 360
# DegradedFormats' text, which reaches the parent inside the child's error.
DEGRADED_MARKER = "only a degraded format list"
# yt-dlp's text when a requested format is not in the list.
FORMAT_GONE = "Requested format is not available"
# yt-dlp's warning when YouTube served a client's formats without URLs, under
# its SABR-only streaming experiment (https://github.com/yt-dlp/yt-dlp/issues/12482).
# YouTube runs it per account, so a session without cookies still gets the URLs.
SABR_WARNING_MARKERS = ("sabr-only streaming",)
# The prefix `download` puts on a failure to pick a format after that warning.
SABR_MARKER = "YouTube withheld format URLs from this session (SABR)"


class NotStarted(Exception):
    """The stream was still upcoming at the recording's WAIT_UNTIL."""


class DegradedFormats(Exception):
    def __init__(self, info: dict[str, Any], *, sabr: bool = False) -> None:
        text = f"YouTube offered {DEGRADED_MARKER}: {info.get('format_id')}"
        super().__init__(f"{SABR_MARKER}: {text}" if sabr else text)


def degraded(info: dict[str, Any]) -> bool:
    """Whether YouTube withheld the adaptive formats. A video uploaded at 360p
    still offers a video-only format, so its pick does not count. An info
    dict without a format list shows nothing withheld."""
    listed = info.get("formats")
    if not listed or (info.get("height") or 0) > DEGRADED_HEIGHT:
        return False
    return not any(
        f.get("vcodec") not in (None, "none") and f.get("acodec") == "none" for f in listed
    )


def degraded_formats(message: str) -> bool:
    """Whether a failure is DegradedFormats."""
    return DEGRADED_MARKER in message


def sabr_only(message: str) -> bool:
    """Whether a failure to pick a format followed YouTube's SABR warning, as
    `download` raises it."""
    return SABR_MARKER in message


# yt-dlp's text when YouTube refuses this client rather than the video. Each
# group matches when all its lowercase parts are in the message. The bot check
# reads "Sign in to confirm you’re not a bot", with a straight or curly
# apostrophe, so no part includes it.
BLOCK_MARKERS = (("confirm you", "not a bot"), ("http error 429",))
# yt-dlp's text when the connection to the media host drops or times out, in
# the same groups as BLOCK_MARKERS. "4392287 bytes read, 5689076 more expected"
# is a body cut short.
NETWORK_MARKERS = (
    ("read timed out",),
    ("read operation timed out",),
    ("bytes read", "more expected"),
    ("connection reset",),
    ("connection refused",),
    ("remote end closed",),
    ("incompleteread",),
    ("network is unreachable",),
    ("failed to establish a new connection",),
)
# yt-dlp's text when googlevideo answers HTTP 500 to every retry of a stream,
# in the same groups as BLOCK_MARKERS. Some formats of some videos fail this way
# every time, from any network. An HLS download skips each fragment that keeps
# failing and ends on an empty file.
SERVER_ERROR_MARKERS = (("http error 500", "giving up after"), ("the downloaded file is empty",))
# YouTube's text for a members-only video the account may not watch, in both
# forms: "Join this channel to get access to members-only content like this
# video, and other exclusive perks." and "This video is available to this
# channel's members on level: ... Join this channel to get access to
# members-only content and other exclusive perks."
MEMBERS_ONLY_MARKERS = ("join this channel", "members-only content")
# yt-dlp's text for a stream that ended before a format was chosen. YouTube can
# show it for many hours, until the archive of the stream is ready.
LIVE_ENDED_MARKERS = ("this live event has ended",)
# yt-dlp's warnings when it cannot solve a JS challenge of YouTube's player.
CHALLENGE_MARKERS = ("challenge solving failed", "signature solving failed")
# The membership level in the second form of that text.
_MEMBERS_LEVEL = re.compile(r"members on level: (.+?) \(or any higher level\)")
# yt-dlp's text when googlevideo refuses the media, such as "unable to download
# video data: HTTP Error 403: Forbidden", in the same groups as BLOCK_MARKERS.
# It refuses every video one account's session asks for while other accounts
# download.
FORBIDDEN_MARKERS = (("http error 403",),)
# The player clients a download refused with HTTP 403 tries next. yt-dlp's
# default falls back to `web_embedded` for a members-only video, whose media
# googlevideo refuses while `mweb` serves it with the same cookies.
FORBIDDEN_FALLBACK_CLIENTS = ["mweb"]
# YouTube's text for a video no later attempt can download, in the same groups
# as BLOCK_MARKERS. The members-only text counts too (`permanent`).
PERMANENT_MARKERS = (
    ("private video",),
    ("has been removed",),
    ("account associated with this video has been terminated",),
    ("copyright claim",),
)
# yt-dlp's text when YouTube says only "Video unavailable" or "This video is
# not available", with no sentence after it, such as
# "DownloadError: ERROR: [youtube] <id>: Video unavailable". A throttled client
# gets this for public videos. A deleted video usually adds why, such as "This
# video has been removed by the uploader", but a members-only video YouTube
# took down while still listing it gets the bare "This video is not available".
_BARE_UNAVAILABLE = re.compile(
    r"(?:\w+: )?(?:ERROR: )?\[youtube\] [\w-]+: "
    r"(?:Video unavailable|This video is not available)\.?"
)
# yt-dlp's wrapping around the message itself: the exception name, its
# "ERROR:" prefix, a "[download] Got error:" retry line, and an
# "[extractor] <id>:" tag, such as "[youtube:tab] @handle:".
_NOISE = re.compile(
    r"^(?:\w+Error:\s*)?(?:ERROR:\s*)?(?:\[download\]\s*Got error:\s*)?"
    r"(?:\[[\w:]+\]\s*[@\w-]+:\s*)?"
)


def strip_noise(message: str) -> str:
    """`message` on one line without yt-dlp's wrapping around it."""
    # yt-dlp puts a carriage return before its retry line, so lines do not split it.
    flat = " ".join(message.split())
    return _NOISE.sub("", flat) or flat


def youtube_block(message: str) -> bool:
    """Whether a failure is YouTube refusing this client."""
    text = message.lower()
    return any(all(part in text for part in group) for group in BLOCK_MARKERS)


def bare_unavailable(message: str) -> bool:
    """Whether a failure is YouTube's unavailable text with no reason. It is
    a block or a deleted video, so alone it marks neither."""
    return _BARE_UNAVAILABLE.fullmatch(message.strip()) is not None


def network_error(message: str) -> bool:
    """Whether a failure is a dropped or timed-out connection."""
    text = message.lower()
    return any(all(part in text for part in group) for group in NETWORK_MARKERS)


def format_server_error(message: str) -> bool:
    """Whether googlevideo answered HTTP 500 to every retry of one stream."""
    text = message.lower()
    return any(all(part in text for part in group) for group in SERVER_ERROR_MARKERS)


def exclude_formats(selector: str, format_ids: list[str]) -> str:
    """`selector` with the formats in `format_ids` removed from its choices.

    A filter after a group drops the formats before any alternative inside it
    picks one. The id is quoted, because yt-dlp reads `format_id!=299` as a
    number comparison that keeps every format."""
    filters = "".join(
        "[format_id!='{}']".format(i.replace("\\", "\\\\").replace("'", "\\'")) for i in format_ids
    )
    return f"({selector.strip()}){filters}" if filters else selector


def members_only(message: str) -> bool:
    """Whether a failure is a members-only video the account may not watch."""
    text = message.lower()
    return any(marker in text for marker in MEMBERS_ONLY_MARKERS)


def members_level(message: str) -> str | None:
    """The membership level a members-only video asks for, None when the text
    names none."""
    m = _MEMBERS_LEVEL.search(message)
    return m.group(1) if m else None


def forbidden(message: str) -> bool:
    """Whether a failure is googlevideo refusing the media to this session."""
    text = message.lower()
    return any(all(part in text for part in group) for group in FORBIDDEN_MARKERS)


def with_clients(params: dict[str, Any], clients: list[str]) -> dict[str, Any]:
    """`params` with the YouTube player clients set to `clients`, yt-dlp's
    default when empty."""
    if not clients:
        return params
    extractor_args = params.get("extractor_args") or {}
    youtube = {**extractor_args.get("youtube", {}), "player_client": clients}
    return {**params, "extractor_args": {**extractor_args, "youtube": youtube}}


def gone(message: str) -> bool:
    """Whether a failure says YouTube removed the video or hid it."""
    text = message.lower()
    return any(all(part in text for part in group) for group in PERMANENT_MARKERS)


def permanent(message: str) -> bool:
    """Whether a failure is one no later attempt gets past."""
    return members_only(message) or gone(message)


def video_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def copy_cookies(src: Path, workdir: Path) -> Path:
    """yt-dlp writes the cookie jar back, and the Secret mount is read-only."""
    dest = workdir / "cookies.txt"
    shutil.copyfile(src, dest)
    dest.chmod(0o600)
    return dest


def build_params(
    workdir: Path,
    *,
    format: str = DEFAULT_FORMAT,
    cookiefile: Path | None = None,
    live: bool = False,
    ratelimit: int | None = None,
    wait_until: float | None = None,
) -> dict[str, Any]:
    """Picklable, because a download child gets them through `spawn`. The child
    adds the logger and the hooks itself (`download`)."""
    params: dict[str, Any] = {
        "format": format,
        "merge_output_format": "mkv",
        "paths": {"home": str(workdir), "temp": str(workdir / ".tmp")},
        "outtmpl": {"default": OUTTMPL},
        "writeinfojson": True,
        "writethumbnail": True,
        # `all` includes the `live_chat` track, which is the chat replay.
        "writesubtitles": True,
        "subtitleslangs": ["all"],
        "noprogress": True,
        "quiet": True,
        "no_warnings": False,
        # The CLI defaults. As a library yt-dlp retries nothing without them, so
        # one dropped connection ended the run instead of resuming in place.
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 3,
        "file_access_retries": 3,
        **_SLEEP,
    }
    if live:
        params["live_from_start"] = True
        params["wait_for_video"] = WAIT_FOR_VIDEO
        if wait_until is not None:
            params[WAIT_UNTIL] = wait_until
        # A sleep before a DVR-off stream is footage lost.
        del params["sleep_interval"], params["max_sleep_interval"]
        # yt-dlp writes subtitles before the media, and a running live's chat
        # downloads until the stream ends. The VOD's archive keeps the replay.
        params["subtitleslangs"] = ["all", "-live_chat"]
    else:
        # A recording keeps yt-dlp's order: a live stream rarely offers AV1,
        # and a changed pick there cannot be tried again once the live ends.
        params["format_sort"] = FORMAT_SORT
        params[REFUSE_DEGRADED] = True
    if cookiefile is not None:
        params["cookiefile"] = str(cookiefile)
    if ratelimit is not None:
        # Bytes per second, per download.
        params["ratelimit"] = ratelimit
    return params


def list_entries(
    url: str, cookiefile: Path | None = None, limit: int | None = None
) -> dict[str, Any]:
    """A channel tab or playlist with flat entries: ids, titles, no per-video request.

    `approximate_date` turns "3 weeks ago" into an entry `timestamp`, which the
    channel's date cutoff reads. `limit` stops after that many entries, so only
    the pages holding them are requested.
    """
    params: dict[str, Any] = {
        "extract_flat": "in_playlist",
        "extractor_args": {"youtubetab": {"approximate_date": [""]}},
        "quiet": True,
        "logger": YtdlpLogger(),
        "sleep_interval_requests": _SLEEP["sleep_interval_requests"],
    }
    if cookiefile is not None:
        params["cookiefile"] = str(cookiefile)
    if limit is not None:
        params["playlistend"] = limit
    with yt_dlp.YoutubeDL(params) as ydl:
        return ydl.sanitize_info(ydl.extract_info(url, download=False))


def list_streams(channel_id: str, cookiefile: Path | None = None) -> dict[str, Any]:
    """The first page of the channel's Live tab: upcoming, live and past streams."""
    params: dict[str, Any] = {
        "extract_flat": "in_playlist",
        "playlistend": 10,
        "quiet": True,
        "logger": YtdlpLogger(),
        "sleep_interval_requests": _SLEEP["sleep_interval_requests"],
    }
    if cookiefile is not None:
        params["cookiefile"] = str(cookiefile)
    with yt_dlp.YoutubeDL(params) as ydl:
        return ydl.sanitize_info(
            ydl.extract_info(
                f"https://www.youtube.com/channel/{channel_id}/streams", download=False
            )
        )


def fetch_feed(channel_id: str) -> str:
    """The channel's RSS feed: its 15 newest uploads and scheduled streams."""
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read().decode()


def _probe(url: str, cookiefile: Path | None, *, formats_required: bool = False) -> dict[str, Any]:
    params: dict[str, Any] = {
        "quiet": True,
        "logger": YtdlpLogger(),
        # An upcoming stream has no formats yet. Without this, yt-dlp raises
        # "This live event will begin in ..." instead of returning
        # `release_timestamp`.
        "ignore_no_formats_error": not formats_required,
        "sleep_interval_requests": _SLEEP["sleep_interval_requests"],
    }
    if cookiefile is not None:
        params["cookiefile"] = str(cookiefile)
    with yt_dlp.YoutubeDL(params) as ydl:
        return ydl.sanitize_info(ydl.extract_info(url, download=False))


def probe_video(video_id: str, cookiefile: Path | None = None) -> dict[str, Any]:
    return _probe(video_url(video_id), cookiefile)


def probe_live(channel_id: str, cookiefile: Path | None = None) -> dict[str, Any]:
    """The stream live on the channel now. Raises "is not currently live" otherwise."""
    return _probe(f"https://www.youtube.com/channel/{channel_id}/live", cookiefile)


def probe_member(video_id: str, cookiefile: Path) -> dict[str, Any]:
    """A members-only video's info, formats included, read with one profile's
    cookies. Raises YouTube's members-only text when the account is no member."""
    return _probe(video_url(video_id), cookiefile, formats_required=True)


def probe_formats(video_id: str, cookiefile: Path | None) -> dict[str, Any]:
    """A stored live's info with the formats its VOD offers now. Raises when
    the video offers none, such as a live with no VOD."""
    return _probe(video_url(video_id), cookiefile, formats_required=True)


class NotSignedIn(Exception):
    def __init__(self) -> None:
        super().__init__("not signed in")


def read_account(cookiefile: Path) -> tuple[str, str | None]:
    """The name and handle of the YouTube account a writable cookie file copy
    signs in. Raises NotSignedIn for a logged-out file.

    yt-dlp has no public call for this, so it uses YoutubeTab's private
    methods."""
    params = {"quiet": True, "logger": YtdlpLogger(), "cookiefile": str(cookiefile)}
    with yt_dlp.YoutubeDL(params) as ydl:
        ie = ydl.get_info_extractor("YoutubeTab")
        page = ie._download_webpage("https://www.youtube.com/", None, note=False)
        cfg = ie.extract_ytcfg(None, page)
        response = ie._extract_response(
            item_id="x",
            query={},
            ep="account/account_menu",
            ytcfg=cfg,
            headers=ie.generate_api_headers(ytcfg=cfg),
            note=False,
        )
    menu = response["actions"][0]["openPopupAction"]["popup"]["multiPageMenuRenderer"]
    header = (menu.get("header") or {}).get("activeAccountHeaderRenderer")
    if header is None:
        raise NotSignedIn
    return header["accountName"]["simpleText"], header.get("channelHandle", {}).get("simpleText")


def avatar_url(listing: dict[str, Any]) -> str | None:
    """The channel's profile picture from a tab listing's thumbnails: the square
    one, else the uncropped original, which can be megabytes."""
    thumbnails = listing.get("thumbnails") or []
    square = [t for t in thumbnails if t.get("width") and t.get("width") == t.get("height")]
    if square:
        return min(square, key=lambda t: t["width"])["url"]
    return next((t["url"] for t in thumbnails if t.get("id") == "avatar_uncropped"), None)


class _BeforeDownload(PostProcessor):
    def __init__(self, on_format: Callable[[dict[str, Any]], None]) -> None:
        super().__init__()
        self._on_format = on_format

    def run(self, info: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        self._on_format(info)
        return [], info


class _DownloadLogger(YtdlpLogger):
    """Ends yt-dlp's wait for a stream on YouTube's members-only text or on
    LIVE_ENDED_MARKERS. While `wait_for_video` is set, yt-dlp only warns that
    text and extracts again forever. Without the option, it raises "No video
    formats found", so `download` raises the kept text instead. Also notes a
    CHALLENGE_MARKERS warning, whose failure `download` names as such, and a
    SABR_WARNING_MARKERS warning."""

    def __init__(self) -> None:
        self.ydl: yt_dlp.YoutubeDL | None = None
        self.final: str | None = None
        self.challenge = False
        self.sabr = False

    def warning(self, msg: str) -> None:
        super().warning(msg)
        text = msg.lower()
        if any(marker in text for marker in CHALLENGE_MARKERS):
            self.challenge = True
        if any(marker in text for marker in SABR_WARNING_MARKERS):
            self.sabr = True
        if self.ydl is not None and (members_only(msg) or _live_ended(msg)):
            self.final = msg
            self.ydl.params.pop("wait_for_video", None)


def _live_ended(message: str) -> bool:
    text = message.lower()
    return any(marker in text for marker in LIVE_ENDED_MARKERS)


def challenge_failed(message: str) -> bool:
    """Whether a download failed because yt-dlp could not solve YouTube's JS
    challenges, as `download` raises it."""
    return CHALLENGE_LOG.lower() in message.lower()


def download(
    url: str,
    params: dict[str, Any],
    *,
    on_format: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Download one video and return its sanitised info dict. `on_format` sees
    the info dict once the format is chosen, before the download starts.

    With WAIT_UNTIL in `params`, a stream with no format chosen by then
    raises NotStarted. With REFUSE_DEGRADED, a `degraded` pick raises
    DegradedFormats before any byte. A degraded pick or a requested format
    missing after YouTube's SABR warning fails with SABR_MARKER."""
    logger = _DownloadLogger()
    params = {**params, "logger": logger}
    wait_until = params.pop(WAIT_UNTIL, None)
    refuse_degraded = params.pop(REFUSE_DEGRADED, False)
    chosen = threading.Event()
    gave_up = threading.Event()

    def before_download(info: dict[str, Any]) -> None:
        if refuse_degraded and degraded(info):
            raise DegradedFormats(info, sabr=logger.sabr)
        chosen.set()
        if on_format is not None:
            on_format(info)

    with yt_dlp.YoutubeDL(params) as ydl:
        logger.ydl = ydl
        ydl.add_post_processor(_BeforeDownload(before_download), when="before_dl")

        def give_up() -> None:
            gave_up.set()
            # yt-dlp's wait has no bound. Without the option, the next
            # extraction of a stream still upcoming raises "This live event
            # will begin in ...".
            ydl.params.pop("wait_for_video", None)

        timer = None
        if wait_until is not None:
            timer = threading.Timer(max(wait_until - time.time(), 0), give_up)
            timer.daemon = True
            timer.start()
        try:
            info = ydl.extract_info(url, download=True)
        except yt_dlp.utils.DownloadError as e:
            if gave_up.is_set() and not chosen.is_set():
                raise NotStarted(str(e)) from e
            if logger.final is not None and not chosen.is_set():
                raise yt_dlp.utils.DownloadError(logger.final) from e
            # The error itself names a symptom, such as "The page needs to be reloaded".
            if logger.challenge and not chosen.is_set():
                raise yt_dlp.utils.DownloadError(f"{CHALLENGE_LOG}: {e}") from e
            if logger.sabr and not chosen.is_set() and FORMAT_GONE in str(e):
                raise yt_dlp.utils.DownloadError(f"{SABR_MARKER}: {e}") from e
            raise
        finally:
            if timer is not None:
                timer.cancel()
        return ydl.sanitize_info(info)
