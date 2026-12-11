import logging

import pytest

from savetube.containment import UnsafePath, contained, video_dir_path
from savetube.db.models import Video
from savetube.jobs.replace import ReplaceFailed, _swap
from savetube.watch import media_path, originals_dir


def test_contained_returns_the_plain_path_below_the_root(tmp_path):
    video = "A [UC1]/videos/x [v1]"
    assert contained(tmp_path, video, 3) == tmp_path / video
    assert contained(tmp_path, "v1", 1) == tmp_path / "v1"


def test_contained_keeps_the_root_as_the_caller_spells_it(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)

    path = contained(link, "A [UC1]/videos/x [v1]", 3)

    assert path == link / "A [UC1]/videos/x [v1]"
    assert path.relative_to(link).as_posix() == "A [UC1]/videos/x [v1]"


@pytest.mark.parametrize(
    ("rel", "depth"),
    [
        ("", 3),
        ("A [UC1]", 3),
        ("A [UC1]/videos", 3),
        ("A [UC1]/videos/x/extra", 3),
        ("A [UC1]/videos/..", 3),
        ("../outside/x", 3),
        ("A [UC1]/../../x", 3),
        ("/etc/videos/x", 3),
        ("/tmp", 1),
        ("..", 1),
    ],
)
def test_contained_refuses_a_path_that_is_not_one_video_directory(tmp_path, rel, depth):
    with pytest.raises(UnsafePath):
        contained(tmp_path, rel, depth)


def test_contained_refuses_a_symlink_leading_out_of_the_root(tmp_path):
    root, outside = tmp_path / "root", tmp_path / "outside"
    (root / "A [UC1]").mkdir(parents=True)
    outside.mkdir()
    (root / "A [UC1]" / "videos").symlink_to(outside)

    with pytest.raises(UnsafePath):
        contained(root, "A [UC1]/videos/x", 3)


def test_contained_refuses_a_symlink_that_stays_inside_the_root(tmp_path):
    (tmp_path / "A [UC1]" / "videos").mkdir(parents=True)
    (tmp_path / "B [UC2]").mkdir()
    (tmp_path / "B [UC2]" / "videos").symlink_to(tmp_path / "A [UC1]" / "videos")

    with pytest.raises(UnsafePath):
        contained(tmp_path, "B [UC2]/videos/x [v1]", 3)


def test_video_dir_path_accepts_the_directory_pipeline_gives_the_video(tmp_path):
    rel = "A [UC1]/lives/2026-10-30 APEX [v1]"
    assert video_dir_path(tmp_path, rel, "v1", "UC1") == tmp_path / rel


def test_video_dir_path_accepts_a_channel_directory_that_starts_with_a_dot(tmp_path):
    rel = ".hack [UC1]/videos/2026-10-30 APEX [v1]"
    assert video_dir_path(tmp_path, rel, "v1", "UC1") == tmp_path / rel


@pytest.mark.parametrize(
    "rel",
    [
        ".originals/v2/x",
        ".incoming/1/x",
        ".incoming/v1/2026-10-30 APEX [v1]",
        "A [UC1]/videos/2026-10-30 other [v9]",
        "A [UC1]/videos/[v1]",
        "A [UC1]/clips/2026-10-30 APEX [v1]",
        "A [UC1]/videos/2026-10-30 APEX [v10]",
        "A [UC2]/videos/2026-10-30 APEX [v1]",
        ".originals [UC2]/videos/2026-10-30 APEX [v1]",
    ],
)
def test_video_dir_path_refuses_a_directory_that_is_not_this_videos(tmp_path, rel):
    with pytest.raises(UnsafePath):
        video_dir_path(tmp_path, rel, "v1", "UC1")


@pytest.mark.parametrize("video_id", ["", ".", "..", "a/b", "../v1"])
def test_video_dir_path_refuses_a_video_id_that_is_not_one_plain_name(tmp_path, video_id):
    with pytest.raises(UnsafePath):
        video_dir_path(tmp_path, f"A [UC1]/videos/x [{video_id}]", video_id, "UC1")


def test_originals_dir_names_the_videos_directory_below_originals(tmp_path):
    assert originals_dir(tmp_path, "v1") == tmp_path / ".originals" / "v1"


@pytest.mark.parametrize("video_id", ["", ".", "..", "a/b", "../v1"])
def test_originals_dir_refuses_a_video_id_that_is_not_one_plain_name(tmp_path, video_id):
    with pytest.raises(UnsafePath):
        originals_dir(tmp_path, video_id)


def test_originals_dir_refuses_originals_that_is_a_symlink(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    (root / ".originals").symlink_to(outside)

    with pytest.raises(UnsafePath):
        originals_dir(root, "v1")


def test_media_path_names_the_media_file_in_the_videos_directory(tmp_path):
    video = Video(
        id="v1",
        channel_id="UC1",
        dir_path="A [UC1]/videos/2026-10-30 t [v1]",
        info={"ext": "mkv"},
    )

    assert media_path(tmp_path, video) == tmp_path / video.dir_path / "v1.mkv"


@pytest.mark.parametrize(
    "dir_path",
    ["A [UC1]/videos/2026-10-30 other [v9]", ".originals/v1/x", "A [UC1]/videos", "/etc/x/y"],
)
def test_media_path_refuses_and_logs_a_dir_path_that_is_not_the_videos_directory(
    tmp_path, caplog, dir_path
):
    video = Video(id="v1", channel_id="UC1", dir_path=dir_path, info={"ext": "mkv"})

    with caplog.at_level(logging.WARNING, logger="savetube"):
        assert media_path(tmp_path, video) is None

    [line] = [r for r in caplog.records if r.getMessage() == "video.path_refused"]
    assert line.levelno == logging.WARNING


def test_a_swap_refuses_a_symlinked_originals_directory_and_changes_no_file(tmp_path):
    root, elsewhere = tmp_path / "root", tmp_path / "elsewhere"
    video_dir = root / "A [UC1]" / "videos" / "t [v1]"
    video_dir.mkdir(parents=True)
    elsewhere.mkdir()
    (root / ".originals").symlink_to(elsewhere)
    stored, out = video_dir / "v1.webm", root / "out.mkv"
    stored.write_bytes(b"old")
    out.write_bytes(b"new")

    with pytest.raises(ReplaceFailed):
        _swap(root, "v1", stored, out, keep_original=True)

    assert stored.read_bytes() == b"old" and out.read_bytes() == b"new"
    assert list(elsewhere.iterdir()) == []
