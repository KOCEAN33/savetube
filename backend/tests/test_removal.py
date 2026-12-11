import pytest

from savetube.removal import UnsafePath, contained


def test_contained_returns_the_plain_path_below_the_root(tmp_path):
    video = "A [UC1]/videos/x [v1]"
    assert contained(tmp_path, video, 3) == tmp_path.resolve() / video
    assert contained(tmp_path, "v1", 1) == tmp_path.resolve() / "v1"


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
