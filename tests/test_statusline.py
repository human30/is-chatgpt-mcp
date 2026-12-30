"""Offline checks for the standalone Antigravity status line."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from chatgpt_mcp import statusline

HERE = "12345678-abcd-4321-8000-123456789abc"
OTHER = HERE[:-1] + "d"


def limits(now):
    return {"accountId": "private", "rateLimits": {
        "primary": {"windowDurationMins": 300, "usedPercent": 18, "resetsAt": now + 120,
                    "note": "private"},
        "secondary": {"windowDurationMins": 10080, "usedPercent": 45, "resetsAt": now + 600},
        "limitId": "private"}}


@unittest.skipUnless(os.name == "posix", "uses POSIX advisory locks")
class StatusLineTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, HOME=home.name)
        env.start()
        self.addCleanup(env.stop)
        self.folder = Path.home() / ".gemini/antigravity-cli/chatgpt-jobs"
        self.folder.mkdir(mode=0o700, parents=True)

    def line(self, data="{}"):
        return subprocess.check_output([sys.executable, "-I", statusline.__file__],
                                       input=data, text=True, timeout=5).strip()

    def job(self, origin=None):
        job = statusline.Activity(origin)
        self.addCleanup(job.close)
        return job

    def test_counts_by_full_uuid_and_legacy_lock(self):
        import fcntl
        self.job(HERE.upper())
        self.job(OTHER)
        self.job(OTHER)
        stale = self.folder / "job-.starting-stale"
        stale.touch()
        with (self.folder / "job-.starting-old").open("w") as old:
            fcntl.flock(old, fcntl.LOCK_EX)
            self.assertEqual(self.line(json.dumps({"conversation_id": HERE})),
                             "GPT here 1 · other 2 · ? 1")
            self.assertFalse(stale.exists())
            for path in self.folder.iterdir():
                self.assertNotIn(HERE[:8], path.name.lower())
                self.assertEqual(path.read_bytes(), b"")
        self.assertEqual(self.line(json.dumps({"session_id": OTHER})), "GPT here 2 · other 1")
        self.assertEqual(len(list(self.folder.iterdir())), 3)

    def test_unknown_origins_and_viewer(self):
        self.job(HERE)
        self.job(HERE[:8])
        self.job()
        self.assertEqual(self.line(json.dumps({"session_id": HERE})), "GPT here 1 · ? 2")
        for data in ("", "{", "[]", "{}", '{"conversation_id":"12345678"}', '{"session_id":3}'):
            self.assertEqual(self.line(data), "GPT ? 3")

    def test_interactive_stdin_is_not_read(self):
        with patch.object(sys, "stdin") as tty:
            tty.isatty.return_value = True
            self.assertIsNone(statusline._viewer())
            tty.read.assert_not_called()

    def test_private_opt_in_required(self):
        def disabled():
            self.job(HERE)
            statusline.save_limits("default", limits(time.time()))
            self.assertEqual(statusline.cached_limits(), [])
            self.assertEqual(self.line(), "")

        self.folder.chmod(0o755)
        disabled()
        self.folder.rmdir()
        disabled()
        self.assertFalse(self.folder.exists())

    def test_deleted_shared_snapshot_does_not_return(self):
        statusline.save_limits("gone", limits(time.time()))
        snapshot, = self.folder.glob("limits-*.json")
        snapshot.unlink()  # Another server removed the account.
        self.assertNotIn("gone", [row["account"] for row in statusline.monitor_limits()])

    def test_private_snapshot_and_idle_display(self):
        now = int(time.time())
        with patch.object(time, "time", return_value=now - 130):
            statusline.save_limits("default", limits(now))
        row = {"account": "default", "at": now - 130,
               "primary": {"minutes": 300, "left": 82, "resets_at": now + 120},
               "secondary": {"minutes": 10080, "left": 55, "resets_at": now + 600}}
        cache, = self.folder.iterdir()
        self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(cache.read_bytes()), row)
        self.assertEqual(statusline.cached_limits(), [row])
        quota = "default 5h 82% · 7d 55% left (2m ago)"
        self.assertEqual(self.line(), "GPT " + quota)
        self.job()
        self.assertEqual(self.line(), "GPT ? 1 | " + quota)

    def test_replace_order_and_independent_expiry(self):
        now = 1700000000
        with patch.object(time, "time", return_value=now):
            statusline.save_limits("work", limits(now))
            statusline.save_limits("default", limits(now))
        with patch.object(time, "time", return_value=now + 1):
            updated = limits(now)
            del updated["rateLimits"]["secondary"]
            updated["rateLimits"]["primary"]["usedPercent"] = 100
            statusline.save_limits("work", updated)
            rows = statusline.cached_limits()
            self.assertEqual([r["account"] for r in rows], ["work", "default"])
            self.assertEqual(rows[0]["primary"]["left"], 0)
            self.assertNotIn("secondary", rows[0])
        with patch.object(time, "time", return_value=now + 120):
            remaining, = statusline.cached_limits()
            self.assertNotIn("primary", remaining)
            self.assertEqual(remaining["account"], "default")
        with patch.object(time, "time", return_value=now + 600):
            self.assertEqual(statusline.cached_limits(), [])

    def test_invalid_input_and_tampered_cache(self):
        now = int(time.time())
        statusline.save_limits("bad\x1b[2J", limits(now))
        invalid = limits(now)
        invalid["rateLimits"]["primary"]["usedPercent"] = True
        invalid["rateLimits"]["secondary"]["resetsAt"] = now
        statusline.save_limits("default", invalid)
        self.assertFalse(list(self.folder.iterdir()))
        statusline.save_limits("default", limits(now))
        cache, = self.folder.iterdir()
        row = json.loads(cache.read_bytes())
        for alias in ("other", "bad\x1b[2J"):
            cache.write_text(json.dumps(dict(row, account=alias)))
            self.assertEqual(statusline.cached_limits(), [])
        cache.write_text("{")
        self.assertEqual(self.line(), "")

    def test_failed_replace_preserves_previous_reading(self):
        statusline.save_limits("default", limits(time.time()))
        previous = statusline.cached_limits()
        with patch.object(os, "replace", side_effect=OSError):
            statusline.save_limits("default", limits(time.time() + 60))
        self.assertEqual(statusline.cached_limits(), previous)
        self.assertEqual(len(list(self.folder.iterdir())), 1)

    def test_age_formatting_float_minutes_and_rounding(self):
        self.assertEqual(statusline._age(-10), "0m")
        self.assertEqual(statusline._age(65 * 60), "1h")
        self.assertEqual(statusline._age(1500 * 60), "1d")
        now = int(time.time())
        payload = {"rateLimits": {
            "primary": {"windowDurationMins": 300.0, "usedPercent": 99.7, "resetsAt": now + 120},
        }}
        statusline.save_limits("default", payload)
        row, = statusline.cached_limits()
        self.assertEqual(row["primary"]["minutes"], 300)
        self.assertEqual(row["primary"]["left"], 0.3)
