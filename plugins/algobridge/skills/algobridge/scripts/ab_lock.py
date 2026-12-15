"""Use a stable lock file so an interrupted process cannot strand a writer lock."""
from contextlib import contextmanager
import os


@contextmanager
def exclusive(path):
    # Never unlink the inode underneath a competing writer.
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("unexpected lock location")
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("session has an active writer or locking is unavailable") from exc
        yield
