"""Native MCP App discovery and job management against the offline Codex fixture."""

import os
import subprocess
import sys
from pathlib import Path
import threading
import unittest
from types import SimpleNamespace

from case import CodexCase
from stdio_client import MODERN, ROOT

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp.tools import Toolbox


class MonitorOrderTest(unittest.TestCase):
    def test_recent_means_finished_not_created(self):
        done = threading.Event()
        done.set()
        runs = [SimpleNamespace(id=str(i), created=i, finished_at=100 if i == 0 else i + 1,
                                kind="ask", status="completed", model="test", done=done,
                                quota={}, about={}) for i in range(11)]
        owner = SimpleNamespace(name="test", runs=SimpleNamespace(snapshot=lambda: runs))
        box = SimpleNamespace(accounts=SimpleNamespace(opened=lambda: [owner]))
        rows = Toolbox.monitor(box, {}, None)["jobs"]
        self.assertEqual([r["job_id"] for r in rows], ["0"] + list(map(str, range(10, 1, -1))))


class MonitorTest(CodexCase):
    def test_view(self):
        for method in ("initialize", "server/discover"):
            result = self.client.request(method, {})["result"]
            self.assertIn("resources", result["capabilities"])
        tools = self.client.request("tools/list")["result"]["tools"]
        view = next(t for t in tools if t["name"] == "chatgpt_monitor")
        uri = view["_meta"]["ui"]["resourceUri"]
        entries = view["_meta"]["com.google.antigravity/ui"]["entrypoints"]
        self.assertEqual({e["type"] for e in entries}, {"aux_pane", "global"})
        self.assertEqual(self.client.request("resources/list")["result"]["resources"][0]["uri"], uri)
        res = self.client.request("resources/read", {"uri": uri, "_meta": MODERN})
        page = res["result"]["contents"][0]
        self.assertEqual(page["mimeType"], "text/html;profile=mcp-app")
        self.assertIn("ui/initialize", page["text"])
        self.assertIn("error", self.client.request("resources/read", {"uri": "file:///etc/passwd"}))
        self.assertEqual(self.client.said("chatgpt_monitor"), {"jobs": []})
        self.assertFalse(self.fake.seen)

    @unittest.skipUnless(os.name == "posix", "uses POSIX advisory locks")
    def test_status_line(self):
        home = Path(self.folder) / "terminal"
        folder = home / ".gemini/antigravity-cli/chatgpt-jobs"
        folder.mkdir(parents=True, mode=0o700)
        client = self.start(HOME=str(home))

        def line():
            return subprocess.check_output(
                [sys.executable, "-I", os.path.join(ROOT, "scripts/chatgpt_mcp/statusline.py")],
                env=dict(os.environ, HOME=str(home)), input="{}", text=True,
            ).strip()

        self.fake.hold.clear()
        jobs = [client.said("chatgpt_ask", {"prompt": p, "wait_seconds": 0}, 40)
                for p in ("one", "two")]
        self.assertEqual(line(), "GPT 2개 실행 중")
        self.assertTrue(all(f.stat().st_size == 0 for f in folder.iterdir()))
        client.call("chatgpt_job_status", {"stop": True, "job_id": jobs[0]["job_id"]}, 40)
        self.assertEqual(line(), "GPT 1개 실행 중")
        self.fake.hold.set()
        client.call("chatgpt_job_status", {"job_id": jobs[1]["job_id"]}, 40)
        (folder / "job-.starting-stale").touch()
        self.assertEqual(line(), "")
        self.assertFalse(list(folder.iterdir()))

    def test_watch_and_stop(self):
        self.fake.hold.clear()
        args = {"prompt": "private body", "wait_seconds": 0}
        job = self.client.said("chatgpt_ask", args, 40)
        rows = self.client.said("chatgpt_monitor")["jobs"]
        self.assertEqual(rows[0]["job_id"], job["job_id"])
        self.assertNotIn("private body", str(rows))
        self.assertEqual(rows[0]["status"], "running")
        stopped = self.client.said("chatgpt_job_status", {
            "job_id": job["job_id"], "stop": True, "monitor_only": True,
        }, 40)
        self.assertEqual(set(stopped), {"job_id", "status"})
        self.fake.hold.set()
        self.assertEqual(self.client.said("chatgpt_monitor")["jobs"][0]["status"], "stopped")
