import os
import shutil
from pathlib import Path


def dir_size(path: Path) -> int:
    """Every file in the video's directory, so subtitles and thumbnails count."""
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def finalize(incoming: Path, final: Path, *, replace: bool = False) -> None:
    """Move a finished download into the tree, or into staging's `ready/`.

    `incoming` sits on the same filesystem as `final`, so this is one rename and
    a half-written file never appears there. With `incoming` gone and
    `final` present, an earlier call moved it and its caller's commit failed,
    so this moves nothing. That `final` can be a live's only copy, so `replace`
    deletes `final` only while `incoming` is there to take its place.
    """
    final.parent.mkdir(parents=True, exist_ok=True)
    if not incoming.exists() and final.exists():
        return
    if replace and incoming.exists():
        shutil.rmtree(final, ignore_errors=True)
    if final.exists():
        raise FileExistsError(final)
    shutil.rmtree(incoming / ".tmp", ignore_errors=True)
    os.rename(incoming, final)


def disk_usage(path: Path) -> tuple[int, int]:
    """(total, free) bytes of the filesystem holding `path`."""
    st = os.statvfs(path)
    return st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
