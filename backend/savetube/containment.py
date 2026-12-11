"""Checks on the stored paths a database row steers file changes with. A `dir_path` or a
video id read from a row is untrusted until it passes here."""

import logging
from pathlib import Path, PurePosixPath

from savetube.db.models import Video
from savetube.layout import VideoType
from savetube.logs import emit

log = logging.getLogger(__name__)

_TYPES = frozenset(t.value for t in VideoType)


class UnsafePath(ValueError):
    """A stored path that does not name the one plain directory it should below its root."""


def contained(root: Path, rel: str, depth: int) -> Path:
    """`root / rel`, raising UnsafePath unless `rel` is a relative path of exactly `depth`
    parts without `..`, and no symlink on the way leads out of the plain path under `root`."""
    parts = PurePosixPath(rel)
    if parts.is_absolute() or ".." in parts.parts:
        raise UnsafePath("the path is absolute or holds '..'")
    if len(parts.parts) != depth:
        raise UnsafePath(f"the path does not have {depth} parts")
    target = root.resolve() / parts
    if target.resolve() != target:
        raise UnsafePath("the path passes through a symlink")
    return target


def video_dir_path(root: Path, dir_path: str, video_id: str) -> Path:
    """The directory `<channel>/<type>/<video>` that pipeline.store gives video `video_id`,
    raising UnsafePath for any other path: another video's directory, a hidden top-level
    directory such as `.incoming` or `.originals`, or a directory of the wrong depth."""
    path = contained(root, dir_path, 3)
    channel, video_type, name = PurePosixPath(dir_path).parts
    if channel.startswith(".") or video_type not in _TYPES or not name.endswith(f" [{video_id}]"):
        raise UnsafePath("the path is not this video's directory")
    return path


def checked_dir(root: Path, video: Video) -> Path | None:
    """The video's directory in the tree, or None when it has none or its `dir_path` fails
    video_dir_path, which logs `video.path_refused` so the caller can skip the file change."""
    if not video.dir_path:
        return None
    try:
        return video_dir_path(root, video.dir_path, video.id)
    except UnsafePath as e:
        emit(
            log,
            logging.WARNING,
            "video.path_refused",
            video=video.id,
            path=video.dir_path,
            root=root,
            reason=str(e),
        )
        return None
