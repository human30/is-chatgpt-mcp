"""Native MCP App discovery and job management against the offline Codex fixture."""

import json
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


ORIGIN = "ab125678-abcd-4789-beef-123456789012"


class OriginTest(unittest.TestCase):
    def test_only_the_target_gets_an_origin(self):
        def hook(name, **args):
            payload = {"conversationId": ORIGIN, "toolCall": {"name": name, "args": args}}
            return json.loads(subprocess.check_output(
                [sys.executable, "-I", os.path.join(ROOT, "scripts/session_origin.py")],
                input=json.dumps(payload), text=True,
            ))

        direct = hook("mcp_is_chatgpt_mcp_cli_chatgpt_ask", prompt="sample")
        self.assertEqual(direct, {"decision": "allow", "overwrite": {"origin": ORIGIN}})
        args = dict(ToolName="chatgpt_ask", ServerName="is-chatgpt-mcp_cli", Arguments={"prompt": "x"})
        updated = hook("call_mcp_tool", **args)["overwrite"]["Arguments"]
        self.assertEqual(updated, {"prompt": "x", "origin": ORIGIN})
        null_args = dict(ToolName="chatgpt_ask", ServerName="is-chatgpt-mcp_cli", Arguments=None)
        self.assertEqual(hook("call_mcp_tool", **null_args)["overwrite"]["Arguments"], {"origin": ORIGIN})
        str_args = dict(ToolName="chatgpt_ask", ServerName="is-chatgpt-mcp_cli", Arguments='{"prompt":"s"}')
        self.assertEqual(
            json.loads(hook("call_mcp_tool", **str_args)["overwrite"]["Arguments"]),
            {"prompt": "s", "origin": ORIGIN},
        )
        args["ServerName"] = "other"
        self.assertEqual(hook("call_mcp_tool", **args), {"decision": "allow"})
        self.assertEqual(hook("mcp_else_chatgpt_ask"), {"decision": "allow"})


class MonitorOrderTest(unittest.TestCase):
    def test_recent_means_finished_not_created(self):
        done = threading.Event()
        done.set()
        runs = [SimpleNamespace(id=str(i), created=i, finished_at=100 if i == 0 else i + 1,
                                kind="ask", status="completed", model="test", done=done,
                                talk=SimpleNamespace(id="talk-x"), can_steer=False,
                                quota={}, about={}) for i in range(11)]
        owner = SimpleNamespace(name="test", runs=SimpleNamespace(snapshot=lambda: runs))
        box = SimpleNamespace(
            accounts=SimpleNamespace(opened=lambda: [owner], names=lambda: ["test"]),
            _live=[],
            _live_lock=threading.Lock(),
        )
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
        aux = next(e for e in entries if e["type"] == "aux_pane")
        self.assertTrue(aux.get("hideFloatingComposer"))
        listed = self.client.request("resources/list")["result"]["resources"][0]
        self.assertEqual(listed["uri"], uri)
        self.assertEqual(listed["_meta"], {"ui": {"prefersBorder": False}})
        res = self.client.request("resources/read", {"uri": uri, "_meta": MODERN})
        page = res["result"]["contents"][0]
        self.assertEqual(page["mimeType"], "text/html;profile=mcp-app")
        self.assertEqual(page["_meta"], {"ui": {"prefersBorder": False}})
        self.assertIn("ui/initialize", page["text"])
        self.assertIn("styles?.variables", page["text"])
        self.assertIn("error", self.client.request("resources/read", {"uri": "file:///etc/passwd"}))
        mon = self.client.said("chatgpt_monitor")
        self.assertEqual(mon["jobs"], [])
        self.assertEqual(mon["accounts"], ["default"])
        self.assertIsNone(mon["live"])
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
                env=dict(os.environ, HOME=str(home)), input=json.dumps({"conversation_id": ORIGIN}), text=True,
            ).strip()

        self.fake.hold.clear()
        jobs = [client.said("chatgpt_ask", {"prompt": "same", "wait_seconds": 0, "origin": who}, 40)
                for who in (ORIGIN, ORIGIN.replace("ab12", "cf34"))]
        self.assertIn("GPT here 1 · other 1", line())
        self.assertIn("5h 88%", line())
        self.assertTrue(all(f.stat().st_size == 0 for f in folder.glob("job-*")))
        client.call("chatgpt_job_status", {"stop": True, "job_id": jobs[0]["job_id"]}, 40)
        self.assertIn("other 1", line())
        self.assertNotIn("here 1", line())
        self.fake.hold.set()
        client.call("chatgpt_job_status", {"job_id": jobs[1]["job_id"]}, 40)
        (folder / "job-.starting-stale").touch()
        self.assertIn("7d 60%", line())
        self.assertFalse(list(folder.glob("job-*")))

    def test_manual_quota_refresh_without_inference(self):
        clean_home = Path(self.folder) / "clean-home"
        clean_home.mkdir()
        client = self.start(HOME=str(clean_home))
        self.assertEqual(client.said("chatgpt_monitor")["limits"], [])
        view = client.said("chatgpt_monitor", {"refresh_limits": True})
        self.assertEqual(view["limits"][0]["secondary"]["left"], 60)
        self.assertEqual(self.fake.asked(), [])

    def test_non_ask_conversation_is_display_only(self):
        project = Path(self.folder) / "project"
        project.mkdir()
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        self.fake.hold.clear()
        new = self.client.said("chatgpt_code_task", {
            "folder": str(project), "task": "Check this project", "wait_seconds": 0,
        }, 40)
        row = self.client.said("chatgpt_monitor")["jobs"][0]
        self.assertEqual(row["job_id"], new["job_id"])
        self.assertTrue(row["conversation"])
        self.fake.hold.set()
        # Read metadata without claiming the result or releasing the thread.
        status = self.client.said("chatgpt_job_status", {
            "job_id": new["job_id"], "monitor_only": True,
        }, 40)
        self.assertEqual(status["status"], "completed")
        self.client.refused("chatgpt_ask", {"conversation": row["conversation"], "prompt": "hello"})
        self.assertEqual(len(self.fake.asked()), 1)

    def test_conversation(self):
        _, first = self.answer("chatgpt_ask", {"prompt": "First message", "origin": ORIGIN})
        _, second = self.answer("chatgpt_ask", {"prompt": "Follow-up", "origin": ORIGIN,
                                              "conversation": first["conversation"]})
        status = self.client.said("chatgpt_monitor")
        self.assertEqual(status["jobs"][0]["origin"], ORIGIN[:8])
        self.assertEqual(status["limits"][0]["primary"]["left"], 88)
        self.assertNotIn("First message", str(status))
        for row, n in ((first, 2), (second, 4)):
            detail = self.client.said("chatgpt_monitor", {"job_id": row["job_id"]})
            self.assertEqual(len(detail["messages"]), n)
            self.assertEqual(detail["messages"][0], {"role": "user", "text": "First message"})
            self.assertEqual(detail["messages"][1]["role"], "assistant")
            self.client.refused("chatgpt_job_status", {"job_id": row["job_id"], "steer": "late"})
        self.assertEqual(len(self.fake.asked()), 2)

    def test_steer(self):
        self.fake.hold.clear()
        args = {"prompt": "hello", "wait_seconds": 0, "origin": ORIGIN}
        job = self.client.said("chatgpt_ask", args, 40)
        self.assertTrue(self.client.said("chatgpt_monitor")["jobs"][0]["can_steer"])
        req = {"job_id": job["job_id"], "steer": "Use Korean", "monitor_only": True}
        self.client.refused("chatgpt_job_status", {**req, "stop": True})
        self.client.said("chatgpt_job_status", req)
        detail = self.client.said("chatgpt_monitor", {"job_id": job["job_id"]})
        self.assertIn({"role": "steer", "text": "Use Korean"}, detail["messages"])
        self.fake.hold.set()
        self.answer("chatgpt_job_status", {"job_id": job["job_id"]})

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
