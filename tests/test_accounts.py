"""Several ChatGPT accounts: signing in, never mixing them, and leaving."""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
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
