"""Several ChatGPT accounts: signing in, never mixing them, and leaving."""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from urllib.parse import urlparse

from case import CodexCase
from fake_chatgpt import draws, says, wav
from stdio_client import ROOT
from test_live import OFFER, visit

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp import accounts


class AccountsCase(CodexCase):
    def setUp(self):
        super().setUp()
        self.kept = os.path.join(self.folder, "accounts")
        self.own = self.read(os.path.join(self.home, "auth.json"))

    def tearDown(self):
        # Whatever happens to the others, the user's own sign-in stays as it was.
        self.assertEqual(self.read(os.path.join(self.home, "auth.json")), self.own)

    def page(self, name, client=None):
        asked = {"name": name, "open_browser": False, "wait_seconds": 0}
        facts = (client or self.client).said("chatgpt_add_account", asked, 40)
        self.assertEqual(facts["status"], "waiting for the user")
        return facts["page"]

    def add(self, name, who):
        """Register the made-up person ``who`` as ``name``, with the page left to the test."""
        self.fake.visit(self.page(name), who)
        return self.client.said("chatgpt_add_account", {"name": name, "open_browser": False}, 40)

    def three(self):
        self.add("work", "b")
        self.add("셋째", "c")


class SignInTest(AccountsCase):
    def test_three_accounts_and_a_restart(self):
        self.assertFalse(os.path.exists(self.kept))  # Nobody asked for a second one yet.
        page = self.page("Work")
        self.assertEqual(self.client.said("chatgpt_usage", {}, 40)["plan"], "pro")
        asked = self.fake.visit(page, "b")
        self.assertEqual(asked["prompt"], ["select_account"])
        self.assertEqual(urlparse(asked["redirect_uri"][0]).hostname, "127.0.0.1")
        facts = self.client.said("chatgpt_add_account", {"name": "work"}, 40)
        self.assertEqual((facts["account"], facts["status"]), ("work", "registered"))
        self.assertEqual(facts["email"], "b-…@example.com")
        self.add("셋째", "c")
        again = self.client.said("chatgpt_add_account", {"name": "work"}, 40)
        self.assertEqual(again["status"], "already registered")
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.kept, "work")).st_mode), 0o700)

        self.fake.used_by = {"a": 10, "b": 20, "c": 30}
        for client in (self.client, self.start()):
            facts = client.said("chatgpt_usage", {}, 40)
            rows = {row["account"]: row for row in facts["accounts"]}
            self.assertEqual(list(rows), ["default", "work", "셋째"])
            used = [row["limits"][0]["used_percent"] for row in rows.values()]
            self.assertEqual(used, [10, 20, 30])
            self.assertEqual(facts["used_when_none_is_named"], "default")
        one = self.client.said("chatgpt_usage", {"account": "WORK"}, 40)
        self.assertEqual((one["account"], one["limits"][0]["used_percent"]), ("work", 20))

    def test_the_same_account_is_not_added_twice(self):
        self.fake.visit(self.page("second"), "a")
        said = self.client.refused("chatgpt_add_account", {"name": "second"}, 40)
        self.assertIn("already registered as default", said)
        self.assertEqual(os.listdir(self.kept), [])
        self.assertEqual(self.fake.signed_out, ["made-up-a"])  # Only the new sign-in's own token.
        self.assertNotIn("accounts", self.client.said("chatgpt_usage", {}, 40))
        self.answer("chatgpt_ask", {"prompt": "x"})

    def test_openais_refusal_is_passed_on(self):
        self.fake.refused["b"] = "Device limit reached"
        self.fake.visit(self.page("work"), "b")
        said = self.client.refused("chatgpt_add_account", {"name": "work"}, 40)
        self.assertIn("Device limit reached", said)
        self.assertEqual(os.listdir(self.kept), [])

    def test_unfinished_and_impossible_sign_ins_leave_nothing(self):
        self.page("one")
        self.page("two")
        self.assertEqual(os.listdir(self.kept), ["two"])
        self.client.close()
        self.assertEqual(os.listdir(self.kept), [])
        client = self.start()
        for name in ("../codex", "a/b", ".hidden", "default", " ", "x" * 31):
            client.refused("chatgpt_add_account", {"name": name}, 40)
        self.assertIn(
            "Registered: default", client.refused("chatgpt_ask", {"prompt": "x", "account": "two"})
        )
        self.assertEqual(self.fake.asked(), [])

    def test_signed_out_account_can_sign_in_again(self):
        self.add("work", "b")
        os.remove(os.path.join(self.kept, "work", "auth.json"))
        self.client.close()
        self.client = self.start()
        said = self.client.refused("chatgpt_ask", {"prompt": "x", "account": "work"}, 40)
        self.assertIn("not signed in any more", said)
        rows = self.client.said("chatgpt_usage", {}, 40)["accounts"]
        self.assertIn("chatgpt_add_account", rows[1]["problem"])
        self.add("work", "b")
        self.answer("chatgpt_ask", {"prompt": "x", "account": "work"})
        self.assertEqual(self.fake.askers(), ["b"])

    def test_signed_in_from_a_terminal(self):
        os.makedirs(self.kept)
        self.fake.codex_home(os.path.join(self.kept, "Work"))
        token = self.read(os.path.join(self.kept, "Work", "auth.json"))
        self.assertIn(b"tokens", token)
        _, facts = self.answer("chatgpt_ask", {"prompt": "x", "account": "work"})
        self.assertEqual(facts["account"], "Work")
        said = self.client.said("chatgpt_add_account", {"name": "WORK"}, 40)
        self.assertEqual(said["status"], "already registered")

    def test_remove(self):
        self.three()
        self.fake.hold.clear()
        asked = {"prompt": "slow", "account": "work", "wait_seconds": 0}
        job = self.client.said("chatgpt_ask", asked, 40)
        said = self.client.refused("chatgpt_remove_account", {"name": "work"}, 40)
        self.assertIn("still working", said)
        self.fake.hold.set()
        self.answer("chatgpt_job_status", {"job_id": job["job_id"]})
        facts = self.client.said("chatgpt_remove_account", {"name": "work"}, 40)
        self.assertEqual(facts["left"], ["default", "셋째"])
        self.assertEqual(os.listdir(self.kept), ["셋째"])
        self.assertEqual(self.fake.signed_out, ["made-up-b"])
        self.client.refused("chatgpt_remove_account", {"name": "default"}, 40)
        self.answer("chatgpt_ask", {"prompt": "x", "account": "셋째"})
        self.assertEqual(self.fake.askers(), ["b", "c"])


class ApartTest(AccountsCase):
    def test_every_tool_uses_the_named_account_and_says_so(self):
        self.three()
        sound = self.file("a.wav", wav())
        for name, who in ((None, "a"), ("work", "b"), ("셋째", "c")):
            named = {"account": name} if name else {}
            self.fake.seen.clear()
            self.fake.answers = [[says("Hi.")], [says("Text.")], [draws()], [says("Ok.")]]
            _, facts = self.answer("chatgpt_ask", {"prompt": "x", **named})
            _, heard = self.answer("chatgpt_transcribe", {"audio": sound, **named})
            drawn = self.client.said("chatgpt_generate_image", {"prompt": "x", **named}, 40)
            _, coded = self.answer(
                "chatgpt_code_task", {"folder": self.folder, "task": "look", **named}
            )
            models = self.client.said("chatgpt_models", named, 40)
            for answer in (facts, heard, drawn, coded, models):
                self.assertEqual(answer["account"], name or "default")
            self.assertEqual({who for *_, who in self.fake.seen}, {who})
        jobs = self.client.said("chatgpt_job_status", {}, 40)["recent_jobs"]
        self.assertEqual({job["account"] for job in jobs}, {"default", "work", "셋째"})

    def test_conversations_and_repeated_questions_stay_apart(self):
        self.add("work", "b")
        self.fake.answers = [[says("From b.")], [says("From a.")], [says("More from b.")]]
        said, facts = self.answer("chatgpt_ask", {"prompt": "x", "account": "work"})
        same, _ = self.answer("chatgpt_ask", {"prompt": "x"})
        self.assertEqual((said, same), ("From b.", "From a."))
        talk = {"prompt": "go on", "conversation": facts["conversation"]}
        said = self.client.refused("chatgpt_ask", {**talk, "account": "default"}, 40)
        self.assertIn("belongs to the account work", said)
        said, facts = self.answer("chatgpt_ask", talk)
        self.assertEqual((said, facts["account"]), ("More from b.", "work"))
        self.assertEqual(self.fake.askers(), ["b", "a", "b"])

    def test_busy_conversation_rejection_does_not_overlap_quota(self):
        _, first = self.answer("chatgpt_ask", {"prompt": "hello"})
        self.fake.hold.clear()
        follow = {"conversation": first["conversation"], "prompt": "more", "wait_seconds": 0}
        job = self.client.said("chatgpt_ask", follow, 40)
        error = self.client.refused("chatgpt_ask", {**follow, "prompt": "different"}, 40)
        self.assertIn("still answering", error)
        self.fake.used += 3
        self.fake.hold.set()
        _, facts = self.answer("chatgpt_job_status", {"job_id": job["job_id"]})
        self.assertEqual(self.fake.askers(), ["a", "a"])
        self.assertEqual(facts["quota"]["primary"]["delta_pp"], 3)

    def test_three_accounts_at_the_same_time(self):
        self.three()
        self.fake.hold.clear()
        asked = [("default", "a"), ("work", "b"), ("셋째", "c")] * 2
        jobs = []
        for number, (name, _) in enumerate(asked):
            arguments = {"prompt": f"p{number}", "account": name, "wait_seconds": 0}
            jobs.append(self.client.said("chatgpt_ask", arguments, 40)["job_id"])
        self.fake.hold.set()
        for job, (name, _) in zip(jobs, asked):
            _, facts = self.answer("chatgpt_job_status", {"job_id": job})
            self.assertEqual(facts["account"], name)
        for body, who in zip(self.fake.asked(), self.fake.askers()):
            number = next(n for n in range(6) if f'"p{n}"' in json.dumps(body))
            self.assertEqual(asked[number][1], who)

    def test_blank_account_cannot_bypass_pool(self):
        self.add("work", "b")
        pool = self.start(CHATGPT_MCP_ACCOUNT_ORDER="work")
        for name in (" ", ""):
            with self.subTest(account=name):
                error = pool.refused("chatgpt_ask", {"prompt": "x", "account": name}, 40)
                self.assertIn("account must not be empty", error)
            with self.subTest(usage=name):
                pool.refused("chatgpt_usage", {"account": name}, 40)
        self.assertEqual(self.fake.askers(), [])

    def test_pool_uses_only_available_included_quota_in_the_given_order(self):
        self.three()
        self.fake.used_by = {"a": 100, "b": 40, "c": 20}
        pool = self.start(CHATGPT_MCP_ACCOUNT_ORDER="default,셋째,work",
                          CHATGPT_MCP_ALLOW_CREDITS="on")
        usage = pool.said("chatgpt_usage", {}, 40)
        self.assertEqual(usage["account_order"], ["default", "셋째", "work"])
        self.assertEqual(usage["next_account"], "셋째")
        _, facts = self.answer("chatgpt_ask", {"prompt": "x", "service_tier": "fast"}, pool)
        self.assertEqual(facts["account"], "셋째")
        self.assertEqual(facts["skipped_accounts"], ["default"])
        self.assertEqual(facts["quota"]["primary"]["before_percent"], 20)
        self.assertEqual(self.fake.asked()[0]["service_tier"], "priority")
        self.fake.used_by["c"] = 100
        follow = {"conversation": facts["conversation"], "prompt": "again"}
        self.assertIn("used up", pool.refused("chatgpt_ask", follow, 40))
        _, facts = self.answer("chatgpt_ask", {"prompt": "y"}, pool)
        self.assertEqual(facts["skipped_accounts"], ["default", "셋째"])
        self.fake.used_by["b"] = 100
        error = pool.refused("chatgpt_ask", {"prompt": "z"}, 40)
        self.assertIn("resets at", error)
        self.assertIn("work", error)
        self.assertEqual(self.fake.askers(), ["c", "b"])

    def test_pool_retries_find_the_original_job_even_after_reset(self):
        self.add("work", "b")
        self.fake.used_by = {"a": 100}
        self.fake.hold.clear()
        pool = self.start(CHATGPT_MCP_ACCOUNT_ORDER="default,work")
        ask = {"prompt": "x", "wait_seconds": 0}
        first = pool.said("chatgpt_ask", ask, 40)
        self.fake.used_by["a"] = 0
        second = pool.said("chatgpt_ask", ask, 40)
        self.fake.hold.set()
        self.assertEqual(first["job_id"], second["job_id"])
        _, answer = self.answer("chatgpt_job_status", {"job_id": first["job_id"]}, pool)
        self.assertEqual(answer["account"], "work")
        self.fake.used_by["b"] = 100
        follow = {"prompt": "more", "conversation": answer["conversation"]}
        self.assertIn("used up", pool.refused("chatgpt_ask", follow, 40))
        self.assertIn("used up", pool.refused("chatgpt_ask", {**ask, "account": "work"}, 40))
        self.assertEqual(self.fake.askers(), ["b"])

    def test_pool_retry_reports_only_the_job_owner(self):
        self.add("work", "b")
        self.fake.used_by = {"a": 100}
        pool = self.start(CHATGPT_MCP_ACCOUNT_ORDER="default,work")
        self.fake.answers = [429, [says("not JSON")]]
        decide = {"input": "x", "questions": [{"question": "Good?", "type": "yes_no"}]}
        for tool, args in (("chatgpt_ask", {"prompt": "x"}), ("chatgpt_decide", decide)):
            with self.subTest(tool=tool):
                self.fake.hold.clear()
                job = pool.said(tool, {**args, "wait_seconds": 0}, 40)
                self.assertEqual(job["account"], "work")
                retry = pool.begin("tools/call", {"name": tool, "arguments": args})
                self.fake.hold.set()
                result = pool.wait(retry, 40)["result"]
                self.assertTrue(result["isError"])
                error = result["content"][0]["text"]
                if tool == "chatgpt_ask":
                    self.assertIn(job["job_id"], error)
                    self.assertIn('"account": "work"', error)
                else:
                    self.assertIn("did not fit", error)
                    self.assertIn("Account: work", error)
                self.assertNotIn("Account: default", error)
        self.assertEqual(self.fake.askers(), ["b", "b"])

    def test_one_call_order_and_live_stay_pinned(self):
        self.add("work", "b")
        self.fake.used_by = {"a": 100}
        args = {"open_browser": False, "account_order": ["default", "work"]}
        job = self.client.said("chatgpt_start_live", args, 40)
        self.assertEqual(job["account"], "work")
        self.assertEqual(job["skipped_accounts"], ["default"])
        self.fake.used_by["a"] = 0
        self.assertEqual(visit(job["page"], "offer", "POST", OFFER)[0], 200)
        self.assertEqual([who for path, _, who in self.fake.seen if "/realtime/calls" in path], ["b"])
        self.answer("chatgpt_live_status", {"stop": True})
        for bad in ({"account": "work", "account_order": ["work"]},
                    {"account_order": ["default", "DEFAULT"]},
                    {"account_order": ["default", "unknown"]}):
            self.client.refused("chatgpt_ask", {"prompt": "x", **bad})
        self.assertEqual(self.fake.asked(), [])

    def wait_unclaimed(self, pool, job, status):
        # Listing jobs, unlike fetching one by ID, leaves the result unclaimed.
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            recent = pool.said("chatgpt_job_status")["recent_jobs"][0]
            self.assertEqual(recent["job_id"], job["job_id"])
            if recent["status"] != "running":
                self.assertEqual(recent["status"], status)
                return
            time.sleep(0.05)
        self.fail("Job did not finish")

    def test_pool_retry_returns_unclaimed_failure(self):
        self.add("work", "b")
        pool = self.start(CHATGPT_MCP_ACCOUNT_ORDER="default,work")
        self.fake.answers = [429]
        self.fake.hold.clear()
        ask = {"prompt": "once", "wait_seconds": 0}
        job = pool.said("chatgpt_ask", ask, 40)
        self.fake.used_by["a"] = 100
        self.fake.hold.set()
        self.wait_unclaimed(pool, job, "failed")
        error = pool.refused("chatgpt_ask", ask, 40)
        self.assertIn(job["job_id"], error)
        self.assertEqual(self.fake.askers(), ["a"])

    def test_pool_retry_returns_unclaimed_stop(self):
        self.add("work", "b")
        pool = self.start(CHATGPT_MCP_ACCOUNT_ORDER="default,work")
        self.fake.hold.clear()
        ask = {"prompt": "once", "wait_seconds": 0}
        job = pool.said("chatgpt_ask", ask, 40)
        # Hold the final quota read so the stop call cannot claim the result.
        release = threading.Event()
        usage = self.fake.usage

        def delayed(who):
            release.wait(10)
            return usage(who)

        self.fake.usage = delayed
        stop = {"job_id": job["job_id"], "stop": True, "wait_seconds": 0}
        try:
            self.assertEqual(pool.said("chatgpt_job_status", stop)["status"], "running")
        finally:
            release.set()
        self.wait_unclaimed(pool, job, "stopped")
        self.fake.hold.set()
        same = pool.said("chatgpt_ask", ask, 40)
        self.assertEqual((same["job_id"], same["status"]), (job["job_id"], "stopped"))

    def test_provider_refusal_after_dispatch_is_never_replayed(self):
        self.add("work", "b")
        self.fake.answers = [429]
        args = {"account_order": ["default", "work"], "prompt": "one attempt"}
        error = self.client.refused("chatgpt_ask", args, 40)
        self.assertEqual(self.fake.askers(), ["a"])
        self.assertIn("job_id", error)
        self.assertIn("quota", error)

    def test_a_used_up_limit_moves_nothing_to_another_account(self):
        self.fake.used_by = {"b": 100}
        self.three()
        for tool, arguments in (
            ("chatgpt_ask", {"prompt": "x"}),
            ("chatgpt_generate_image", {"prompt": "x"}),
            ("chatgpt_start_live", {"open_browser": False}),
        ):
            said = self.client.refused(tool, {**arguments, "account": "work"}, 40)
            self.assertIn("limit of the account work is used up", said)
            self.assertIn("resets at", said)
            for other in ("default", "셋째"):
                self.assertNotIn(other, said)
        self.assertEqual(self.fake.asked(), [])
        self.answer("chatgpt_ask", {"prompt": "x", "account": "셋째"})  # The user may choose it.
        self.assertEqual(self.fake.askers(), ["c"])

    def test_live(self):
        self.add("work", "b")
        asked = {"open_browser": False, "account": "work"}
        job = self.client.said("chatgpt_start_live", asked, 40)
        self.assertEqual(job["account"], "work")
        said = self.client.refused("chatgpt_remove_account", {"name": "work"}, 40)
        self.assertIn("voice chat", said)
        self.assertEqual(json.loads(visit(job["page"], "state")[1])["account"], "work")
        self.assertEqual(visit(job["page"], "offer", "POST", OFFER)[0], 200)
        calls = [who for path, _, who in self.fake.seen if "/realtime/calls" in path]
        self.assertEqual(calls, ["b"])
        _, facts = self.answer("chatgpt_live_status", {"stop": True})
        self.assertEqual((facts["account"], facts["status"]), ("work", "ended"))


class SettingsTest(unittest.TestCase):
    def test_read_only_files_are_deleted_too(self):
        folder = tempfile.mkdtemp()
        os.mkdir(os.path.join(folder, "pack"))
        with open(os.path.join(folder, "pack", "a.idx"), "w"):
            pass
        os.chmod(os.path.join(folder, "pack", "a.idx"), stat.S_IREAD)
        accounts._delete(folder)
        self.assertFalse(os.path.exists(folder))

    def test_a_new_account_keeps_sign_ins_where_the_user_does(self):
        with tempfile.TemporaryDirectory() as home:
            plain = accounts.first_settings(home)
            self.assertEqual(plain, "[features]\nplugins = false\n")
            with open(os.path.join(home, "config.toml"), "w") as handle:
                handle.write('model = "x"\ncli_auth_credentials_store = "keyring"\n[a]\nb = 1\n')
            kept = 'cli_auth_credentials_store = "keyring"\n'
            self.assertEqual(accounts.first_settings(home), kept + plain)


if __name__ == "__main__":
    unittest.main()
