"""Optional per-user GPT activity indicator for the Antigravity CLI (POSIX)."""

from __future__ import annotations

import os
import stat
import tempfile
from contextlib import suppress
from pathlib import Path

if os.name == "posix":
    import fcntl


def _folder():
    if os.name != "posix":
        return None
    folder = Path.home() / ".gemini/antigravity-cli/chatgpt-jobs"
    info = folder.lstat()
    if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077:
        return folder
    return None


class Activity:
    """Publish one empty file only after acquiring its lock. Crashes release the lock."""

    def __init__(self):
        self.fd = None
        try:
            folder = _folder()
            if folder is None:
                return
            self.fd, name = tempfile.mkstemp(dir=folder, prefix=".starting-")
            self.path = Path(name)
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.path = self.path.rename(folder / ("job-" + self.path.name))
        except (OSError, RuntimeError):
            self.close()  # A missing opt-in directory or failed indicator never blocks work.

    def close(self):
        if self.fd is not None:
            with suppress(OSError):
                self.path.unlink()
            with suppress(OSError):
                os.close(self.fd)
            self.fd = None


def count():
    folder = _folder()
    total = 0
    if folder is not None:
        for path in folder.glob("job-.starting-*"):
            with suppress(OSError):
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_size or info.st_uid != os.getuid():
                    continue
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                try:
                    # Concurrent readers can share the lock. Only a live job holds it exclusively.
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    path.unlink()  # An unlocked marker survived a terminated server.
                except BlockingIOError:
                    total += 1
                finally:
                    os.close(fd)
    return total


if __name__ == "__main__":
    with suppress(OSError, RuntimeError):
        active = count()
        if active:
            print(f"GPT {active}개 실행 중")
