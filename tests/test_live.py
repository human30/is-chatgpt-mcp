"""The live voice chat: the page, the call through the real Codex client, and how it ends."""

from __future__ import annotations

import http.client
import json
import os
import sys
import threading
import time
import unittest
from urllib.parse import urlparse

from case import CodexCase
from fake_chatgpt import ANSWER_SDP, says
from stdio_client import ROOT

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp import live
from chatgpt_mcp.mcp_stdio import ToolError

OFFER = "v=0\r\no=- 2 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\n"


def heard(role, words):
    kind = "input" if role == "user" else "output"
    return {"type": f"{kind}_transcript.added", "item": {"text": words}}


def turn(role, words):
    return {"type": "turn.done", "turn": {"role": role, "transcript": words}}


def visit(page, path="", method="GET", body=None, **headers):
    """One request to the page's server, as a browser would send it."""
    where = urlparse(page)
    connection = http.client.HTTPConnection(where.hostname, where.port, timeout=30)
    if method == "POST":
        headers.setdefault("Origin", f"http://{where.netloc}")
    connection.request(method, where.path + path, body, headers)
    answer = connection.getresponse()
    raw = answer.read()
    connection.close()
    return answer.status, raw


class CallTest(CodexCase):
    def test_a_whole_conversation(self):
        ask = {"type": "delegation", "target": "client", "id": "d1",
               "content": [{"type": "input_text", "text": "Look up the weather"}]}  # fmt: skip
        self.fake.answers = [[says("It rains.")]]
        self.fake.spoken = [
            {"type": "session.started", "session": {"id": "s1"}},
            heard("user", "안녕"),
            heard("user", "하세요"),
            heard("assistant", "반가"),
            turn("user", "안녕하세요."),
            turn("assistant", "반가워요."),
            {"type": "delegation.created", "item": ask},
            heard("assistant", "잠시만"),
        ]
        job = self.client.said(
            "chatgpt_start_live", {"open_browser": False, "instructions": "Weather", "web": True}
        )
        page = job["page"]
        self.assertIn(b"getUserMedia", visit(page)[1])
        self.assertIn("already open", self.client.refused("chatgpt_start_live"))
        status, raw = visit(page, "offer", "POST", OFFER)
        self.assertEqual((status, json.loads(raw)), (200, {"sdp": ANSWER_SDP}))
        (call,) = self.fake.sent("/realtime/calls")
        self.assertEqual(call["sdp"], OFFER)
        self.assertIn("Weather", call["session"]["instructions"])
        words = "User: 안녕하세요.\nChatGPT: 반가워요.\nChatGPT: 잠시만"
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            said, facts = self.answer("chatgpt_live_status", {})
            if said == words and self.fake.asked():
                break
            time.sleep(0.1)
        self.assertEqual((said, facts["status"]), (words, "talking"))
        self.assertIn("web__run", self.reach(self.fake.asked()[0]))
        self.assertIn("Look up the weather", json.dumps(self.fake.asked()[0]))
        self.assertEqual(len(json.loads(visit(page, "state")[1])["lines"]), 3)
        self.fake.used = 16
        self.assertEqual(json.loads(visit(page, "end", "POST")[1])["status"], "ended")
        self.assertTrue(self.fake.left_call.wait(10))
        target = os.path.join(self.folder, "talk.txt")
        said, facts = self.answer("chatgpt_live_status", {"save_to": target})
        self.assertEqual((facts["status"], self.read(target).decode()), ("ended", words))
        self.assertEqual(facts["quota"]["primary"]["delta_pp"], 4)

    def test_refused_call(self):
        self.fake.pick_up = lambda offer: None
        page = self.client.said("chatgpt_start_live", {"open_browser": False})["page"]
        status, raw = visit(page, "offer", "POST", OFFER)
        self.assertEqual(status, 502)
        self.assertIn("No voice on this plan", json.loads(raw)["error"])
        _, facts = self.answer("chatgpt_live_status", {})
        self.assertEqual(facts["status"], "ended")

    def test_strangers_get_nothing(self):
        page = self.client.said("chatgpt_start_live", {"open_browser": False})["page"]
        guess = page.rsplit("/", 2)[0] + "/guess/"
        self.assertEqual(visit(guess)[0], 404)
        self.assertEqual(visit(page, Host="evil.example")[0], 404)
        self.assertEqual(visit(page, "state", Origin="http://evil.example")[0], 404)
        self.assertEqual(visit(page, "end", "POST", Origin="http://evil.example")[0], 404)
        self.assertEqual(visit(page, "end", "POST", Origin="null")[0], 404)
        self.assertEqual(visit(page, "offer", "POST", "x" * 300_000)[0], 403)
        _, facts = self.answer("chatgpt_live_status", {})
        self.assertEqual(facts["status"], "waiting")
        _, facts = self.answer("chatgpt_live_status", {"stop": True})
        self.assertEqual(facts["status"], "ended")


class ClockTest(unittest.TestCase):
    """A call that everybody forgot must not go on using the plan."""

    def call(self, status, **about):
        def prepare(connection):
            raise ToolError("not here")

        call = live.LiveCall(None, prepare, {"instructions": "", "minutes": 1})
        self.addCleanup(call.close)
        for name, value in about.items():
            setattr(call, name, value)
        call.status = status
        deadline = time.monotonic() + 10
        while call.status != "ended" and time.monotonic() < deadline:
            time.sleep(0.05)
        return call.reason

    def test_every_way_it_ends(self):
        now, clock = time.time(), time.monotonic()
        self.assertIn("time limit", self.call("talking", started_at=now - 61))
        self.assertIn("closed", self.call("talking", started_at=now, _seen=clock - 91))
        self.assertIn("Nobody", self.call("waiting", created=now - 601))


class EndedEarlyTest(unittest.TestCase):
    """The user ends the call while it is still being set up."""

    def setUp(self):
        self.asked, self.watchers, self.at = [], {}, {}
        self.measure_lock, self.measuring = threading.Lock(), set()
        about = {"instructions": "", "minutes": 1}
        self.call = live.LiveCall(self, self.prepare, about)
        self.addCleanup(self.call.close)

    # -- what the call needs of a client and its connection --

    def connect(self):
        return self

    def require_plan(self, included_only=False):
        self.reach("measure")
        return {}

    def prepare(self, connection):
        self.reach("prepare")
        return "t1"

    def watch(self, thread_id, watcher):
        self.watchers[thread_id] = watcher
        if watcher:
            self.reach("watch")

    def request(self, method, params=None, timeout=60):
        if method != "account/rateLimits/read":
            self.asked.append((method, params["threadId"]))
        self.reach(method)
        return {}

    def reach(self, step):
        """End the call from another thread, as the page does, when the test wants it here."""
        if step == self.at.get("step"):
            if self.at.get("answered"):
                self.watchers["t1"]("thread/realtime/sdp", {"sdp": ANSWER_SDP})
            ending = threading.Thread(target=self.call.end, args=("The user ended it.",))
            ending.start()
            ending.join(10)
            self.assertFalse(ending.is_alive())

    def end_at(self, step, **more):
        self.at = {"step": step, **more}
        with self.assertRaises(ToolError):
            self.call.connect(OFFER)
        self.assertEqual((self.call.status, self.call.reason), ("ended", "The user ended it."))
        self.assertEqual(self.measuring, set())
        self.assertNotEqual(self.call.quota["status"], "pending")
        with self.assertRaises(ToolError):
            self.call.connect(OFFER)
        return [method for method, thread_id in self.asked if thread_id == "t1"]

    def test_before_there_is_a_conversation(self):
        self.assertEqual(self.end_at("measure"), [])

    def test_while_the_conversation_is_made(self):
        asked = self.end_at("prepare")
        self.assertNotIn("thread/realtime/start", asked)
        self.assertEqual(asked.count("thread/unsubscribe"), 1)
        self.assertIsNone(self.watchers["t1"])

    def test_just_before_the_call_is_asked_for(self):
        asked = self.end_at("watch")
        self.assertNotIn("thread/realtime/start", asked)
        self.assertEqual(asked.count("thread/unsubscribe"), 1)
        self.assertIsNone(self.watchers["t1"])

    def test_while_the_call_is_asked_for(self):
        for answered in (False, True):
            with self.subTest(answered=answered):
                self.setUp()
                asked = self.end_at("thread/realtime/start", answered=answered)
                whole = ["thread/realtime/start", "thread/realtime/stop", "thread/unsubscribe"]
                self.assertEqual(asked, whole)
                self.assertIsNone(self.watchers["t1"])

    def test_a_bug_while_it_starts_does_not_leave_it_open(self):
        self.call._prepare = lambda connection: {}["nothing"]
        with self.assertRaises(ToolError):
            self.call.connect(OFFER)
        self.assertEqual((self.call.status, self.measuring), ("ended", set()))


if __name__ == "__main__":
    unittest.main()
