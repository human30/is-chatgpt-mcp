"""Optional, offline GPT activity and quota indicator for the Antigravity CLI (POSIX)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import stat
import sys
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path

if os.name == "posix":
    import fcntl


def _folder():
    if os.name != "posix":
        return None
    with suppress(OSError, RuntimeError):
        folder = Path.home() / ".gemini/antigravity-cli/chatgpt-jobs"
        info = folder.lstat()
        if stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077:
            return folder
    return None


def _tag(origin):
    uuid = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    if isinstance(origin, str) and re.fullmatch(uuid, origin.lower()):
        return hashlib.sha256(origin.lower().encode()).hexdigest()[:16]
    return None


def _viewer():
    with suppress(OSError, ValueError, RecursionError):
        if sys.stdin and not sys.stdin.isatty():
            data = json.load(sys.stdin)
            if isinstance(data, dict):
                return _tag(data.get("conversation_id", data.get("session_id")))
    return None


class Activity:
    """Publish one empty file only after acquiring its lock. Crashes release the lock."""

    def __init__(self, origin=None):
        self.fd = None
        try:
            folder = _folder()
            if folder is None:
                return
            tag = _tag(origin)
            self.fd, name = tempfile.mkstemp(dir=folder, prefix=".starting-",
                                             suffix="." + tag if tag else "")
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


def _counts(viewer):
    folder = _folder()
    counts = {"here": 0, "other": 0, "?": 0}
    if folder is not None:
        now = time.time()
        for path in folder.glob("job-.starting-*"):
            with suppress(OSError):
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                try:
                    info = os.fstat(fd)
                    if not stat.S_ISREG(info.st_mode) or info.st_size or info.st_uid != os.getuid():
                        continue
                    # Concurrent readers can share the lock. Only a live job holds it exclusively.
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    path.unlink()  # An unlocked marker survived a terminated server.
                except BlockingIOError:
                    tag = path.suffix[1:]
                    if not viewer or not re.fullmatch(r"[0-9a-f]{16}", tag):
                        counts["?"] += 1
                    else:
                        counts["here" if tag == viewer else "other"] += 1
                finally:
                    os.close(fd)
        for pattern in (".starting-*", ".limits-*"):
            for stale in folder.glob(pattern):
                with suppress(OSError):
                    info = stale.lstat()
                    if (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                            and now - info.st_mtime > 60):
                        fd = os.open(stale, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                        try:
                            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                            stale.unlink(missing_ok=True)
                        except BlockingIOError:
                            pass
                        finally:
                            os.close(fd)
    return counts


def count():
    return sum(_counts(None).values())


def _cache_name(account):
    # Same alias rules as accounts.py; avoid filename normalization of Unicode aliases.
    if isinstance(account, str) and re.fullmatch(r"\w[\w-]{0,29}", account):
        return "limits-" + hashlib.sha256(account.encode()).hexdigest()[:16] + ".json"
    return None


def _clean_percent(value):
    rounded = round(max(0.0, min(100.0, float(value))), 1)
    return int(rounded) if rounded.is_integer() else rounded


def _windows(bucket, now, *, raw=False):
    """Allowlist the same fields on both sides of the cache boundary."""
    windows = {}
    for name in ("primary", "secondary"):
        window = bucket.get(name)
        if not isinstance(window, dict):
            continue
        minutes = window.get("windowDurationMins" if raw else "minutes")
        percent = window.get("usedPercent" if raw else "left")
        reset = window.get("resetsAt" if raw else "resets_at")
        if (type(minutes) in (int, float) and math.isfinite(minutes) and 0 < minutes <= 2**31 - 1
                and type(percent) in (int, float) and math.isfinite(percent) and 0 <= percent <= 100
                and type(reset) in (int, float) and math.isfinite(reset)
                and now < reset < 253402300800):
            mins = int(minutes) if float(minutes).is_integer() else minutes
            left = _clean_percent(100.0 - percent if raw else percent)
            windows[name] = {"minutes": mins, "left": left, "resets_at": reset}
    return windows


_local = {}
_local_lock = threading.Lock()


def monitor_limits():
    # A GUI installation without the optional CLI directory still has its own observations.
    if _folder():
        return cached_limits()  # Deletions by other servers must be authoritative.
    rows = {}
    now = time.time()
    with _local_lock:
        snapshot = list(_local.items())
    for alias, row in snapshot:
        windows = _windows(row, now)
        if windows and row["at"] > rows.get(alias, {}).get("at", 0):
            rows[alias] = {"account": alias, "at": row["at"], **windows}
    return sorted(rows.values(), key=lambda row: row["at"], reverse=True)


def save_limits(account, limits):
    """Atomically replace one alias's snapshot, never the raw rateLimits response."""
    folder = _folder()
    bucket = limits.get("rateLimits") if isinstance(limits, dict) else None
    filename = _cache_name(account)
    if not filename or not isinstance(bucket, dict):
        return
    now = time.time()
    windows = _windows(bucket, now, raw=True)
    if not folder:
        with _local_lock:
            if windows:
                _local[account] = {"account": account, "at": now, **windows}
            else:
                _local.pop(account, None)
        return
    with _local_lock:
        _local.pop(account, None)
    path = folder / filename
    with suppress(OSError):
        if not windows:
            path.unlink(missing_ok=True)
            return
        fd, name = tempfile.mkstemp(dir=folder, prefix=".limits-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump({"account": account, "at": now, **windows}, out)
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)


def cached_limits():
    """Return only unexpired windows, most recently observed account first."""
    folder = _folder()
    if not folder:
        return []
    now = time.time()
    rows = []
    for path in folder.glob("limits-*.json"):
        with suppress(OSError, ValueError, RecursionError):
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as src:
                info = os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                        or info.st_mode & 0o077 or info.st_size > 4096):
                    continue
                row = json.load(src)
            if not isinstance(row, dict) or _cache_name(row.get("account")) != path.name:
                continue
            at = row.get("at")
            windows = _windows(row, now)
            if windows and type(at) in (int, float) and 0 < at <= now:
                rows.append({"account": row["account"], "at": at, **windows})
    return sorted(rows, key=lambda row: row["at"], reverse=True)


def _duration(minutes):
    if minutes and minutes % 1440 == 0:
        return f"{minutes // 1440}d"
    if minutes and minutes % 60 == 0:
        return f"{minutes // 60}h"
    return f"{minutes}m"


def _age(seconds):
    minutes = max(0, int(seconds // 60))
    if minutes >= 1440:
        return f"{minutes // 1440}d"
    if minutes >= 60:
        return f"{minutes // 60}h"
    return f"{minutes}m"


def _quota(row):
    windows = (row[k] for k in ("primary", "secondary") if k in row)
    left = " · ".join(f"{_duration(w['minutes'])} {w['left']:g}%" for w in windows)
    return f"{row['account']} {left} left ({_age(time.time() - row['at'])} ago)"


if __name__ == "__main__":
    with suppress(OSError, RuntimeError, UnicodeError):
        if _folder():
            active = _counts(_viewer())
            jobs = " · ".join(f"{key} {n}" for key, n in active.items() if n)
            rows = cached_limits()
            if jobs or rows:
                print("GPT", " | ".join(filter(None, [jobs, _quota(rows[0]) if rows else ""])))
