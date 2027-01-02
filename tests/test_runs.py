"""Jobs without any client behind them: one request is one job, and what becomes of its answer."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from stdio_client import ROOT

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp import tools
from chatgpt_mcp.mcp_stdio import Call, Cancelled, ToolError
from chatgpt_mcp.runs import MAX_RUNNING, Runs


class FakeClient:
    """A client and its connection. A turn ends when the test says so."""

    steers = False

    def __init__(self):
        self.closed = threading.Event()
        self.measure_lock, self.measuring = threading.Lock(), set()
        self.opened, self.turns, self.watchers = 0, [], {}

    def connect(self):
        return self

    def require_plan(self, included_only=False):
        return {}

    def locked(self, cwd=None, **features):
        return {}

    def start_thread(self, connection, **options):
        self.opened += 1
        return {"thread": {"id": f"t{self.opened}"}, "model": "m"}

    def watch(self, thread_id, watcher):
        self.watchers[thread_id] = watcher

    def request(self, method, params=None, timeout=60):
        if method in ("turn/start", "review/start"):
            self.turns.append(params["threadId"])
            return {"turn": {"id": f"turn-{params['threadId']}"}}
        return {}

    def finish(self, run, words="Done."):
        item = {"type": "agentMessage", "text": words}
        run.watch("item/completed", {"item": item})
        run.watch("turn/completed", {"turn": {"status": "completed"}})
        assert run.done.wait(10)


class Meets(Call):
    """Its first look at the cancellation waits for the other side."""

    def __init__(self, barrier):
        super().__init__()
        self._barrier, self._met = barrier, False

    def check(self):
        if not self._met:
            self._met = True
            self._barrier.wait(10)
        super().check()


class StartTest(unittest.TestCase):
    def setUp(self):
        self.client, self.runs = FakeClient(), Runs()

    def start(self, open_talk=None, key="same", **more):
        open_talk = open_talk or (lambda: self.runs.open(self.client))
        return self.runs.start("ask", key, open_talk, "turn/start", {}, client=self.client, **more)

    def both(self, after=lambda: None, give_up=False):
        """Two equal requests, where the second comes while the first is still starting.

        The barrier opens once both are inside ``start``: the second waits for the first there, or,
        if that ever breaks, opens a conversation of its own.
        """
        barrier, first_is_in, ends = threading.Barrier(2), threading.Event(), {}

        def open_talk():
            first_is_in.set()
            barrier.wait(10)
            after()
            return self.runs.open(self.client)

        def go(name, call):
            try:
                ends[name] = self.start(open_talk, call=call)
            except Exception as exc:
                ends[name] = exc

        calls = {"first": Call(), "second": Meets(barrier)}
        if give_up:
            calls["second"].cancelled.set()
        threads = [threading.Thread(target=go, args=pair) for pair in calls.items()]
        threads[0].start()
        self.assertTrue(first_is_in.wait(10))
        threads[1].start()
        for thread in threads:
            thread.join(20)
            self.assertFalse(thread.is_alive())
        return ends["first"], ends["second"]

    def test_equal_requests_at_the_same_moment_are_one_job(self):
        first, second = self.both()
        self.assertIs(first, second)
        self.assertEqual((self.client.opened, self.client.turns), (1, ["t1"]))
        self.assertIs(self.start(), first)  # Still running.
        self.client.finish(first)
        self.assertIs(self.start(), first)  # Never fetched.
        first.delivered = True
        self.assertIsNot(self.start(), first)

    def test_both_learn_that_it_could_not_start_and_it_can_be_tried_again(self):
        for trouble in (ToolError("No."), RuntimeError("A bug.")):
            with self.subTest(trouble=trouble):

                def fail(trouble=trouble):
                    raise trouble

                self.assertEqual(self.both(after=fail), (trouble, trouble))
                self.assertEqual((self.client.turns, self.client.measuring), ([], set()))
        jobs = [self.start(key=f"k{i}") for i in range(MAX_RUNNING)]  # No slot was lost.
        self.assertEqual(len({run.id for run in jobs}), MAX_RUNNING)
        with self.assertRaisesRegex(ToolError, "already going"):
            self.start(key="one more")

    def test_who_waits_for_a_start_can_give_up_alone(self):
        first, second = self.both(give_up=True)
        self.assertIsInstance(second, Cancelled)
        self.assertEqual(self.client.turns, ["t1"])
        self.assertEqual(first.status, "running")

    def test_a_finished_job_is_handed_back_only_for_the_same_state(self):
        first = self.start(state="a")
        self.assertIs(self.start(state="b"), first)  # It runs, so there is nothing to start.
        self.client.finish(first)
        second = self.start(state="b")
        self.assertIsNot(second, first)
        self.client.finish(second)
        self.assertIs(self.start(state="a"), first)


class ToolCase(unittest.TestCase):
    def setUp(self):
        self.folder = os.path.realpath(tempfile.mkdtemp(prefix="chatgpt-mcp-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        settings = SimpleNamespace(
            output_dir=os.path.join(self.folder, "out"), empty_dir=self.folder,
            private_dirs=(), account_order=[],
        )
        self.client = FakeClient()
        self.account = SimpleNamespace(
            name="a", usual=self.client, client=self.client, runs=Runs(),
            models=lambda client: [{"model": "m", "isDefault": True}],
        )  # fmt: skip
        accounts = SimpleNamespace(
            settings=settings, several=lambda: False, opened=lambda: [self.account]
        )
        self.box = tools.Toolbox(accounts)


@unittest.skipUnless(shutil.which("git"), "needs git")
class ReviewTest(ToolCase):
    def setUp(self):
        super().setUp()
        self.project = os.path.join(self.folder, "project")
        os.mkdir(self.project)
        self.write("a.txt", "one\n")
        self.git("init", "-q")
        self.commit()
        self.write("a.txt", "two\n")

    def write(self, name, words):
        with open(os.path.join(self.project, name), "w", encoding="utf-8") as handle:
            handle.write(words)

    def git(self, *arguments):
        subprocess.run(["git", "-C", self.project, *arguments], check=True, capture_output=True)

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-qm", "x")

    def review(self, **asked):
        """The ID of the job that a request without waiting ends up with."""
        args = {"folder": self.project, "wait_seconds": 0, **asked}
        answer = self.box.review_code(self.account, args, Call())
        facts = answer if isinstance(answer, dict) else json.loads(answer[1]["text"])
        return facts["job_id"]

    def finish(self, job):
        self.client.finish(self.account.runs.find(job))

    def test_a_running_review_is_joined_whatever_the_clock_says(self):
        job = self.review()
        real = tools.time.strftime
        for minute in ("202701010000", "202701010001"):
            fake = lambda form, *rest, now=minute: now if form == "%Y%m%d%H%M" else real(form, *rest)
            with mock.patch.object(tools.time, "strftime", fake):
                self.assertEqual(self.review(), job)
        self.write("a.txt", "three\n")
        self.assertEqual(self.review(), job)
        self.assertEqual(len(self.client.turns), 1)
        self.assertNotEqual(self.review(focus="Races"), job)

    def test_a_finished_review_counts_only_for_the_code_it_saw(self):
        job = self.review()
        self.finish(job)
        self.assertEqual(self.review(), job)  # This fetches it.
        self.assertNotEqual(self.review(), job)

        for change in (
            lambda: self.write("a.txt", "four\n"),
            lambda: self.write("new.txt", "x\n"),
            lambda: self.git("add", "."),
            lambda: os.remove(os.path.join(self.project, "a.txt")),
            self.commit,
        ):
            job = self.review()
            self.finish(job)
            change()
            self.assertNotEqual(self.review(), job)

    def test_the_state_of_a_repository(self):
        os.mkdir(os.path.join(self.project, "below"))
        below = os.path.join(self.project, "below")
        state = tools._repo_state(below, None, None)
        self.assertEqual(tools._repo_state(below, None, None), state)
        self.write("outside.txt", "x\n")  # A review of a subfolder sees the whole repository.
        self.assertNotEqual(tools._repo_state(below, None, None), state)
        base, commit = (tools._repo_state(self.project, *what) for what in (("v1", None), (None, "HEAD")))
        self.git("tag", "v1")
        self.assertNotEqual(tools._repo_state(self.project, "v1", None), base)
        self.write("a.txt", "five\n")
        self.assertEqual(tools._repo_state(self.project, None, "HEAD"), commit)
        broken = [tools._repo_state(os.path.join(self.folder, "gone"), None, None) for _ in "ab"]
        self.assertNotEqual(*broken)  # Unknown is never the same as before.

    def test_an_unresolved_commit_is_never_reused(self):
        first = tools._repo_state(self.project, "", "nonexistent-ref")
        second = tools._repo_state(self.project, "", "nonexistent-ref")
        self.assertNotEqual(first, second)
        self.assertNotEqual(
            tools._repo_state(self.project, None, "nonexistent-ref"),
            tools._repo_state(self.project, None, "nonexistent-ref"),
        )
        job = self.review(commit="nonexistent-ref")
        self.finish(job)
        self.assertNotEqual(self.review(commit="nonexistent-ref"), job)


class DecisionTest(ToolCase):
    questions = [
        {"question": "Good?", "type": "yes_no"},
        {"question": "What?", "type": "choice", "choices": ["praise", "question"]},
        {"question": "How warm?", "type": "score", "min": 1, "max": 5},
    ]
    good = {
        "q1": {"reason": "Yes.", "answer": True, "confidence": 80},
        "q2": {"answer": "praise", "confidence": 0, "reason": "친절해요."},
        "q3": {"answer": 5, "confidence": 100, "reason": ""},
    }

    def changed(self, number, **values):
        row = {**self.good[number], **values}
        return {**self.good, number: {k: v for k, v in row.items() if v is not None}}

    def test_only_what_the_schema_allows(self):
        rows = json.loads(tools._decisions(json.dumps(self.good), self.questions))["decisions"]
        self.assertEqual([row["answer"] for row in rows], [True, "praise", 5])
        self.assertEqual([list(r) for r in rows], [["question", "answer", "confidence", "reason"]] * 3)
        for bad in (
            self.changed("q3", answer=1.5),
            self.changed("q3", answer=2.0),
            self.changed("q3", answer=True),
            self.changed("q3", answer=0),
            self.changed("q3", answer=6),
            self.changed("q3", answer="3"),
            self.changed("q1", answer=1),
            self.changed("q2", answer="other"),
            self.changed("q2", answer=["praise"]),
            self.changed("q1", confidence=None),
            self.changed("q1", reason=None),
            self.changed("q1", confidence=101),
            self.changed("q1", confidence=-1),
            self.changed("q1", confidence=50.5),
            self.changed("q1", confidence=True),
            self.changed("q1", reason=7),
            self.changed("q1", question="Another one?"),
            {name: row for name, row in self.good.items() if name != "q3"},
            {**self.good, "q4": self.good["q1"]},
            {**self.good, "q1": [True, 80, "Yes."]},
            [self.good],
            "x",
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(ToolError, "did not fit"):
                tools._decisions(json.dumps(bad), self.questions)
        for bad in ("", "{", "[" * 200_000):
            with self.subTest(bad=bad[:5]), self.assertRaisesRegex(ToolError, "did not fit"):
                tools._decisions(bad, self.questions)

    def decide(self, words, name):
        """Ask, let the model say ``words`` and fetch the job. The second call is the same one."""
        target = os.path.join(self.folder, name)
        asked = {"input": "x", "questions": self.questions, "save_to": target, "wait_seconds": 0}
        job = self.box.decide(self.account, asked, Call())["job_id"]
        self.client.finish(self.account.runs.find(job), words)
        return target, lambda: self.box.decide(self.account, asked, Call())

    def test_the_file_holds_exactly_what_the_answer_says(self):
        target, fetch = self.decide(json.dumps(self.good), "good.json")
        said, facts = (part["text"] for part in fetch())
        with open(target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), said)
        self.assertEqual(json.loads(facts)["saved_to"], [target])
        self.assertEqual(len(json.loads(said)["decisions"]), 3)

    def test_what_does_not_fit_is_a_failure_and_not_saved(self):
        for number, words in enumerate(("Well.", json.dumps(self.changed("q3", answer=1.5)))):
            target, fetch = self.decide(words, f"bad{number}.json")
            with self.assertRaises(ToolError) as caught:
                fetch()
            self.assertIn("did not fit", str(caught.exception))
            self.assertIn(words, str(caught.exception))
            self.assertFalse(os.path.exists(target))


if __name__ == "__main__":
    unittest.main()
