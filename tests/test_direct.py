"""OpenAI's documented sign-in: getting and keeping it, the questions, and Codex next to it."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from case import CodexCase
from fake_chatgpt import png, wav
from fake_openai import FakeOpenAI, says
from stdio_client import ROOT, Client

SERVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "serve.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp import direct, sign_in


class Signing:
    """What the tests below do on a computer with and without Codex."""

    way = {"official": True}

    def page(self, client=None, **asked):
        asked = {"open_browser": False, "wait_seconds": 0, **self.way, **asked}
        facts = (client or self.client).said("chatgpt_add_account", asked, 40)
        self.assertEqual(facts["status"], "waiting for the user")
        return facts["page"]

    def add(self, who="a", client=None, **asked):
        status, _ = self.openai.approve(self.page(client, **asked), who)
        self.assertEqual(status, 200)
        facts = (client or self.client).said("chatgpt_add_account", asked, 40)
        self.assertEqual(facts["status"], "registered")
        return facts

    def file_of(self, name, kind="sign-in.json"):
        return os.path.join(self.folder, "accounts", name, kind)

    def record(self, name="main", kind="sign-in.json"):
        with open(self.file_of(name, kind), encoding="utf-8") as handle:
            return json.load(handle)

    def change(self, name="main", kind="sign-in.json", **values):
        record = {**self.record(name, kind), **values}
        with open(self.file_of(name, kind), "w", encoding="utf-8") as handle:
            json.dump(record, handle)


class DirectCase(Signing, unittest.TestCase):
    """A computer without Codex."""

    def setUp(self):
        self.folder = os.path.realpath(tempfile.mkdtemp(prefix="chatgpt-mcp-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.openai = FakeOpenAI()
        self.addCleanup(self.openai.close)
        self.clients = []
        self.client = self.start()

    def start(self, **env):
        settings = {
            "TEST_NO_CODEX": "1",
            "TEST_OPENAI": self.openai.address,
            "PLUGIN_DATA": os.path.join(self.folder, "data"),
            "CHATGPT_MCP_ACCOUNTS_DIR": os.path.join(self.folder, "accounts"),
            **env,
        }
        client = Client(settings, server=SERVE)
        self.clients.append(client)
        self.addCleanup(client.close)
        return client

    def tearDown(self):
        # Whatever a test does, no token is ever told to the agent or written to a log.
        told = json.dumps([[c.messages, c.stderr] for c in self.clients])
        for secret in self.openai.secrets():
            self.assertNotIn(secret, told)

    def file(self, name, raw):
        path = os.path.join(self.folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(raw)
        return path

    def ask(self, prompt="x", client=None, **asked):
        result = (client or self.client).call("chatgpt_ask", {"prompt": prompt, **asked}, 40)
        self.assertFalse(result["isError"], result)
        said, facts = result["content"]
        return said["text"], json.loads(facts["text"])


class SignInTest(DirectCase):
    def test_from_nothing_to_an_answer(self):
        for tool, asked in (("chatgpt_ask", {"prompt": "x"}), ("chatgpt_usage", {})):
            said = self.client.refused(tool, asked)
            self.assertIn("chatgpt_add_account", said)
            self.assertIn("codex login", said)
        page = self.page()
        self.assertTrue(page.startswith(self.openai.address + "/api/accounts/authorize?"))
        asked = self.openai.asked(page)
        self.assertEqual(asked["client_id"], "dynamic_agent_client")
        self.assertEqual(asked["agent_name_hint"], "is-chatgpt-mcp")
        self.assertRegex(asked["redirect_uri"], r"^http://127\.0\.0\.1:\d+/auth/callback$")
        self.assertEqual(self.page(), page)  # Asking again goes on waiting for the same page.
        status, shown = self.openai.approve(page, "a", "ko-KR,ko;q=0.9")
        self.assertEqual(status, 200)
        self.assertIn("ChatGPT 구독", shown)
        self.assertIn(sign_in.USAGE_PAGE, shown)
        facts = self.client.said("chatgpt_add_account")
        self.assertEqual((facts["account"], facts["status"]), ("main", "registered"))
        self.assertEqual(facts["email"], "a-…@example.com")
        self.assertIn(sign_in.USAGE_PAGE, facts["next"])
        self.assertIn("questions", facts["works_with"])
        self.assertIn("images", facts["not_included"])
        again = self.client.said("chatgpt_add_account", {"official": True})
        self.assertEqual(again["status"], "already registered")

        record = self.record()
        self.assertTrue(record["client_id"].startswith("oaiapp_"))
        self.assertNotIn("id_token", record)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(os.stat(self.file_of("main")).st_mode), 0o600)
            folder = os.path.dirname(self.file_of("main"))
            self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o700)
        for client in (self.client, self.start()):
            said, facts = self.ask("안녕?", client)
            self.assertEqual(said, "Hello from the fake.")
            self.assertNotIn("account", facts)  # There is only one.
            self.assertEqual(facts["tokens"], {"input": 10, "output": 5})
            self.assertEqual(facts["quota"], {"status": "unavailable"})
            usage = client.said("chatgpt_usage")
            self.assertEqual((usage["account"], usage["signed_in"]), ("main", "without Codex"))
            self.assertIn(sign_in.USAGE_PAGE, usage["questions"])
            used = usage["tokens_since_this_server_started"]
            self.assertEqual(used, {"input": 10, "output": 5})

    def test_doctor(self):
        def doctor():
            env = {**os.environ, "TEST_NO_CODEX": "1", "TEST_OPENAI": self.openai.address,
                   "CHATGPT_MCP_ACCOUNTS_DIR": os.path.join(self.folder, "accounts"),
                   "PLUGIN_DATA": os.path.join(self.folder, "data")}  # fmt: skip
            done = subprocess.run(
                [sys.executable, SERVE, "--doctor"], env=env, capture_output=True, text=True
            )
            return done.returncode, json.loads(done.stdout)

        code, report = doctor()
        self.assertEqual((code, report["codex_binary"]), (1, None))
        self.assertIn("chatgpt_add_account", report["usage_error"])
        self.add()
        code, report = doctor()
        self.assertEqual((code, report["usage"]["account"]), (0, "main"))

    def test_it_holds_when_nobody_asks_again(self):
        self.openai.approve(self.page(), "a")
        self.ask()
        self.client.close()
        self.ask(client=self.start())

    def test_strangers_change_nothing(self):
        page = self.page()
        for wrong in ({"state": "guess"}, {"state": None}, {"iss": "https://evil.example"}):
            status, shown = self.openai.approve(page, "a", **wrong)
            self.assertEqual(status, 400)
            self.assertIn("another sign-in", shown)
        self.assertFalse(os.path.exists(self.file_of("main")))
        self.assertEqual(self.openai.approve(page, "a")[0], 200)
        status, _ = self.openai.approve(page, "b")  # Nor does a page that is opened once more.
        self.assertEqual(status, 200)
        self.assertEqual(self.record()["subject"], "user-a")

    def test_what_openai_or_the_user_refuses_leaves_nothing(self):
        now = time.time()
        for claims, changes, words in (
            ({}, {"error": "access_denied", "error_description": "<b>No</b>"}, "<b>No</b>"),
            ({}, {"client_id": None}, "did not finish the registration"),
            ({}, {"client_id": "dynamic_agent_client"}, "did not finish the registration"),
            ({}, {"code": "made-up"}, "No such code"),
            ({"nonce": "other"}, {}, "could not be verified"),
            ({"aud": ["someone-else"]}, {}, "could not be verified"),
            ({"iss": "https://evil.example"}, {}, "could not be verified"),
            ({"exp": now - 600}, {}, "could not be verified"),
            ({"sub": ""}, {}, "could not be verified"),
        ):
            with self.subTest(words=words, claims=claims, changes=changes):
                self.openai.claims = claims
                status, shown = self.openai.approve(self.page(), "a", **changes)
                self.assertEqual(status, 400)
                self.assertNotIn("<b>", shown)
                self.assertIn(words, self.client.refused("chatgpt_add_account"))
                self.assertFalse(os.path.exists(os.path.dirname(self.file_of("main"))))
        self.openai.claims, self.openai.scope = {}, "openid profile email offline_access"
        before = len(self.openai.revoked)
        self.openai.approve(self.page(), "a")
        self.assertIn("was not allowed", self.client.refused("chatgpt_add_account"))
        self.assertEqual(len(self.openai.revoked), before + 1)  # What isn't kept is handed back.

    def test_a_forged_signature_is_refused(self):
        token = self.token("a")
        self.assertEqual(self.verify(token)["sub"], "user-a")
        head, body, seal = token.split(".")
        other = self.token("b").split(".")
        for bad in (
            f"{head}.{other[1]}.{seal}",
            f"{head}.{body}.{other[2]}",
            f"{head}.{body}.",
            f"{head}.{body}.{seal[:-4]}",
            self.token("a", kid="k0"),
            self.token("a", kid="k9"),
            self.token("a", alg="none"),
            self.token("a", alg="HS256"),
            "x",
            "",
        ):
            with self.assertRaises(sign_in.ToolError):
                self.verify(bad)

    def token(self, who, **head):
        from fake_openai import signed

        claims = {"iss": self.openai.address, "aud": "me", "sub": f"user-{who}", "nonce": "n",
                  "exp": time.time() + 60}  # fmt: skip
        return signed(claims, **head)

    def verify(self, token):
        kept, sign_in.ISSUER = sign_in.ISSUER, self.openai.address
        try:
            return sign_in.verified(token, "me", "n")
        finally:
            sign_in.ISSUER = kept

    def test_signing_in_again_keeps_the_registration(self):
        self.add()
        first = self.record()
        self.openai.sign_everyone_out()
        self.change(expires_at=0)
        said = self.client.refused("chatgpt_ask", {"prompt": "x"})
        self.assertIn("not signed in any more", said)
        self.assertEqual(self.record()["access_token"], "")
        self.assertEqual(self.record()["refresh_token"], "")

        page = self.page()
        asked = self.openai.asked(page)
        self.assertEqual(asked["client_id"], first["client_id"])
        self.assertNotIn("id_token_hint", asked)  # The agent sees this address.
        self.openai.approve(page, "b")  # Somebody else is signed in to the browser.
        self.assertIn("another ChatGPT account", self.client.refused("chatgpt_add_account"))
        self.assertEqual(self.record()["subject"], "user-a")
        self.openai.approve(self.page(), "a", client_id=None)
        self.client.said("chatgpt_add_account")
        self.assertEqual(self.record()["client_id"], first["client_id"])
        self.ask()

    def test_several_and_their_computer_id(self):
        self.add("a")
        self.add("b", name="일")
        facts = self.add("a", name="again")
        self.assertIn("same e-mail", facts["note"])
        hosts = set()
        for name in ("x1", "x2"):
            hosts.add(self.openai.asked(self.page(name=name))["ext_agent_host_id"])
        self.assertEqual(len(hosts), 1)
        said, facts = self.ask()
        self.assertEqual(facts["account"], "main")  # The first one, when none is named.
        _, facts = self.ask(account="일")
        self.assertEqual(facts["account"], "일")
        self.assertEqual([who for who, _ in self.openai.seen], ["a", "b"])
        usage = self.client.said("chatgpt_usage")
        self.assertEqual([row["account"] for row in usage["accounts"]], ["again", "main", "일"])
        self.assertEqual(usage["used_when_none_is_named"], "main")
        order = {"prompt": "x", "account_order": ["main", "일"]}
        self.assertIn("through Codex", self.client.refused("chatgpt_ask", order))

    def test_remove(self):
        self.add("a")
        self.add("b", name="work")
        token = self.record("work")["refresh_token"]
        facts = self.client.said("chatgpt_remove_account", {"name": "work"})
        self.assertEqual(facts["left"], ["main"])
        self.assertNotIn("warning", facts)
        self.assertEqual(self.openai.revoked, [token])
        self.assertFalse(os.path.exists(os.path.dirname(self.file_of("work"))))
        self.openai.broken = 400
        facts = self.client.said("chatgpt_remove_account", {"name": "main"})
        self.assertIn("did not confirm", facts["warning"])
        self.assertEqual(sorted(os.listdir(os.path.join(self.folder, "accounts"))), [".host-id"])
        self.assertIn("chatgpt_add_account", self.client.refused("chatgpt_ask", {"prompt": "x"}))


class RenewTest(DirectCase):
    def test_before_it_ends_and_after_a_refusal(self):
        self.add()
        first = self.record()
        self.ask()
        self.assertEqual(self.openai.refreshed, 0)
        self.change(expires_at=time.time() + 100)
        self.ask()
        second = self.record()
        self.assertEqual(self.openai.refreshed, 1)
        for name in ("access_token", "refresh_token"):
            self.assertNotEqual(first[name], second[name])
        self.assertEqual(first["client_id"], second["client_id"])
        self.openai.turn_down_tokens()
        self.ask()
        self.assertEqual(self.openai.refreshed, 2)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(os.stat(self.file_of("main")).st_mode), 0o600)

    def test_two_servers_renew_only_once(self):
        self.add()
        others = [self.client, self.start(), self.start()]
        self.change(expires_at=0)
        failed = []

        def ask(client, number):
            result = client.call("chatgpt_ask", {"prompt": f"p{number}"}, 40)
            if result["isError"]:
                failed.append(result)

        threads = [threading.Thread(target=ask, args=(c, n)) for n, c in enumerate(others * 2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(failed, [])
        self.assertEqual(self.openai.refreshed, 1)

    def test_a_hiccup_does_not_cost_the_sign_in(self):
        self.add()
        kept = self.record()
        self.openai.broken = 500
        self.change(expires_at=time.time() + 100)
        self.ask()  # The old token still had some time left.
        self.assertEqual(self.record()["refresh_token"], kept["refresh_token"])
        self.change(expires_at=0)
        said = self.client.refused("chatgpt_ask", {"prompt": "y"})
        self.assertIn("could not be reached", said)
        self.assertEqual(self.record()["refresh_token"], kept["refresh_token"])
        self.openai.broken = 0
        self.ask("z")


class AskTest(DirectCase):
    def setUp(self):
        super().setUp()
        self.add()

    def test_request_and_follow_up(self):
        self.openai.answers = [
            [{"type": "reasoning"}, says("Thinking aloud.", phase="commentary"), says("Blue.")],
            [says("Because.")],
        ]
        said, facts = self.ask("Which colour?", system="Be brief.", reasoning_effort="high")
        self.assertEqual((said, facts["model"]), ("Blue.", "gpt-big"))
        said, again = self.ask("Why?", conversation=facts["conversation"])
        self.assertEqual((said, again["conversation"]), ("Because.", facts["conversation"]))
        (_, first), (_, second) = self.openai.seen
        self.assertEqual(first["reasoning"], {"effort": "high"})
        self.assertIn("Be brief.", first["instructions"])
        self.assertNotIn("tools", first)
        self.assertNotIn(self.folder, json.dumps(first))
        self.assertEqual([item["role"] for item in second["input"]], ["user", "assistant", "user"])
        self.assertIn("Blue.", second["input"][1]["content"])
        self.assertEqual(second["instructions"], first["instructions"])

    def test_pictures_files_json_and_speed(self):
        picture = self.file("secret name.png", png())
        note = self.file("notes/spec.py", b"VALUE = 42\n")
        schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"],
                  "additionalProperties": False}  # fmt: skip
        self.openai.answers = [[says('{"n": 3}')]]
        said, _ = self.ask("What?", images=[picture], files=[note], json_schema=schema)
        self.assertEqual(said, '{"n": 3}')
        ((_, sent),) = self.openai.seen
        kinds = [part["type"] for part in sent["input"][0]["content"]]
        self.assertEqual(kinds, ["input_text", "input_image"])
        self.assertIn("VALUE = 42", sent["input"][0]["content"][0]["text"])
        self.assertTrue(sent["input"][0]["content"][1]["image_url"].startswith("data:image/png;"))
        self.assertNotIn("secret name", json.dumps(sent))
        form = sent["text"]["format"]
        self.assertEqual((form["type"], form["strict"], form["schema"]), ("json_schema", True, schema))
        self.ask("fast", model="gpt-6-luna", service_tier="fast")
        self.ask("normal", model="gpt-6-luna", service_tier="default")
        tiers = [body.get("service_tier") for _, body in self.openai.seen[1:]]
        self.assertEqual(tiers, ["priority", None])
        for bad, words in (
            ({"service_tier": "fast"}, "does not offer"),
            ({"model": "gpt-hidden"}, "gpt-big, gpt-6-luna, gpt-plain"),
            ({"model": "gpt-6-luna", "images": [picture]}, "can't take image"),
            ({"reasoning_effort": "huge"}, "knows these efforts"),
        ):
            self.assertIn(words, self.client.refused("chatgpt_ask", {"prompt": "x", **bad}))
        self.assertEqual(len(self.openai.seen), 3)
        rows = self.client.said("chatgpt_models")["models"]
        self.assertEqual([row["model"] for row in rows], ["gpt-big", "gpt-6-luna", "gpt-plain"])
        takes = [["text", "image"], ["text"], ["text", "image"]]
        self.assertEqual([row["takes"] for row in rows], takes)

    def test_web(self):
        search = {"type": "web_search_call", "action": {"type": "search", "query": "news"}}
        page = {"type": "web_search_call",
                "action": {"type": "open_page", "url": "https://a.example/"}}  # fmt: skip
        answer = says("It rained.", "https://b.example/", "https://a.example/")
        self.openai.answers = [[search, page, answer]]
        said, facts = self.ask("News?", web=True)
        self.assertEqual(said, "It rained.")
        self.assertEqual(facts["pages_read"], ["https://a.example/", "https://b.example/"])
        self.assertEqual(self.openai.seen[0][1]["tools"], [{"type": "web_search"}])

    def test_decide(self):
        rows = {"q1": {"answer": True, "confidence": 80, "reason": "Yes."}}
        self.openai.answers = [[says(json.dumps(rows))]]
        asked = {"input": "x", "questions": [{"question": "Good?", "type": "yes_no"}]}
        result = self.client.call("chatgpt_decide", asked, 40)
        found = json.loads(result["content"][0]["text"])["decisions"]
        self.assertEqual(found[0]["answer"], True)
        self.assertEqual(self.openai.seen[0][1]["model"], "gpt-6-luna")

    def test_what_it_is_not_for(self):
        os.makedirs(os.path.join(self.folder, "project", ".git"))
        project = os.path.join(self.folder, "project")
        for tool, asked in (
            ("chatgpt_review_code", {"folder": project}),
            ("chatgpt_code_task", {"folder": project, "task": "x"}),
        ):
            said = self.client.refused(tool, asked)
            self.assertIn("needs the Codex CLI", said)
            self.assertIn("codex login", said)
        for tool, asked in (
            ("chatgpt_generate_image", {"prompt": "x"}),
            ("chatgpt_transcribe", {"audio": self.file("a.wav", wav())}),
            ("chatgpt_ask", {"prompt": "x", "audio": [self.file("a.wav", wav())]}),
            ("chatgpt_start_live", {"open_browser": False}),
        ):
            said = self.client.refused(tool, asked)
            self.assertIn("signed in only for questions", said)
            self.assertIn("chatgpt_add_account", said)
        usage = self.client.said("chatgpt_usage")
        self.assertIn("images", usage["not_signed_in_for"])
        self.assertEqual(usage["included_quota"], "unknown")
        self.assertEqual((self.openai.seen, self.openai.backend.seen), ([], []))

    def test_refusals_are_explained_and_not_repeated(self):
        def no(status, code, **more):
            return status, {"error": {"code": f"subscription_sharing_{code}", **more}}

        for answer, words in (
            (no(429, "usage_limit_exceeded"), sign_in.USAGE_PAGE),
            (no(403, "user_not_eligible"), "doesn't let this ChatGPT account"),
            (no(400, "unsupported_capability", param="tools", message="No web."), "(tools): No web"),
            ((403, {"detail": "Region not permitted"}), "Region not permitted"),
            ((400, {"error": {"code": "context_length_exceeded", "message": "Too long."}}), "Too long"),
        ):
            with self.subTest(words=words):
                self.openai.failures = [answer]
                said = self.client.refused("chatgpt_ask", {"prompt": words})
                self.assertIn(words, said)
                self.assertIn("req_made_up", said)
        self.assertEqual(self.openai.seen, [])
        self.openai.failures = [(503, {"detail": "busy"}), no(503, "usage_unavailable")]
        self.ask("now")  # Nothing was used, so a short wait and another try are fine.
        self.assertEqual(len(self.openai.seen), 1)
        self.openai.failures = [(503, {"detail": "busy"})] * 3
        self.assertIn("not available", self.client.refused("chatgpt_ask", {"prompt": "later"}))

    def test_answers_that_end_early(self):
        half = {"type": "response.output_text.delta", "delta": "The first ha"}
        used = {"usage": {"input_tokens": 7, "output_tokens": 3}}
        limit = {"code": "subscription_sharing_usage_limit_exceeded", "message": "no"}
        for number, (end, words) in enumerate((
            ("break", "broke off"),
            ({"type": "response.failed", "response": {"error": limit, **used}}, "is used up"),
            ({"type": "response.incomplete",
              "response": {"incomplete_details": {"reason": "content_filter"}}}, "content_filter"),
            ({"type": "error", "code": "server_error", "message": "Oops."}, "Oops."),
        )):  # fmt: skip
            with self.subTest(words=words):
                self.openai.answers = [[half, end]]
                said = self.client.refused("chatgpt_ask", {"prompt": f"p{number}"}, 40)
                self.assertIn(words, said)
                self.assertIn("The first ha", said)
        self.assertEqual(len(self.openai.seen), 4)

    def test_stop_hangs_up(self):
        half = {"type": "response.output_text.delta", "delta": "So far"}
        self.openai.hold.clear()
        self.openai.answers = [[{"type": "reasoning"}, half, "hold", says("Never.")]]
        job = self.client.said("chatgpt_ask", {"prompt": "slow", "wait_seconds": 1})
        self.assertEqual(job["status"], "running")
        self.assertFalse(job["can_steer"])
        steer = {"job_id": job["job_id"], "steer": "Faster"}
        self.assertIn("Codex sign-in", self.client.refused("chatgpt_job_status", steer))
        said = self.client.refused("chatgpt_remove_account", {"name": "main"})
        self.assertIn("still working", said)
        stop = {"job_id": job["job_id"], "stop": True}
        result = self.client.call("chatgpt_job_status", stop)
        self.assertEqual(result["content"][0]["text"], "So far")
        self.assertEqual(json.loads(result["content"][1]["text"])["status"], "stopped")
        self.assertTrue(self.openai.hung_up.wait(5))

    def test_a_timed_out_question_is_not_asked_twice(self):
        self.openai.hold.clear()
        self.openai.answers = [["hold", says("Here.")]]
        job = self.client.said("chatgpt_ask", {"prompt": "slow", "wait_seconds": 0})
        self.openai.hold.set()
        said, facts = self.ask("slow")
        self.assertEqual((said, facts["job_id"]), ("Here.", job["job_id"]))
        self.assertEqual(len(self.openai.seen), 1)

    def test_a_redirect_gets_no_token(self):
        other = FakeOpenAI()
        self.addCleanup(other.close)
        self.openai.redirect_to = other.address + "/v1/responses"
        self.client.refused("chatgpt_ask", {"prompt": "x"})
        self.assertEqual(other.seen, [])

    def test_sign_ins_are_never_sent_or_replaced(self):
        kept = os.path.join(self.folder, "accounts")
        link = os.path.join(self.folder, "harmless.json")
        places = [self.file_of("main"), self.file("accounts/main/codex-sign-in.json", b"{}")]
        if os.name != "nt":
            os.symlink(self.file_of("main"), link)
            places.append(link)
        for path in places:
            said = self.client.refused("chatgpt_ask", {"prompt": "x", "files": [path]})
            self.assertIn("credential", said)
        target = os.path.join(kept, "main", "notes.md")
        said = self.client.refused("chatgpt_ask", {"prompt": "x", "save_to": target})
        self.assertIn("credential", said)
        for name, raw in ((".env", b"A=1"), (".env.local", b"A=1"), (".netrc", b"x"),
                          ("key.txt", b"-----BEGIN RSA PRIVATE KEY-----\nabc")):  # fmt: skip
            self.client.refused("chatgpt_ask", {"prompt": "x", "files": [self.file(name, raw)]})
        self.assertEqual(self.openai.seen, [])
        self.ask(files=[self.file(".env.example", b"A="), self.file(".gitignore", b"x")])


class Stream:
    """An answer that stops in the middle until the test lets it go on."""

    def __init__(self, words, held=False):
        item = says(words)
        whole = {"type": "response.completed", "response": {}}
        events = ({"type": "response.output_item.done", "item": item}, whole)
        self._chunks = [f"data: {json.dumps(event)}\n\n".encode() for event in events]
        self.reached, self.go_on, self.left = (threading.Event() for _ in range(3))
        if not held:
            self.go_on.set()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.left.set()

    def read1(self, size):
        if len(self._chunks) == 1:
            self.reached.set()
            self.go_on.wait(10)
        return self._chunks.pop(0) if self._chunks else b""


class HistoryTest(unittest.TestCase):
    """What a conversation remembers when a turn is stopped and the next one begins at once."""

    def setUp(self):
        test = self

        class Client(direct.Direct):
            def __init__(self):
                self.tokens = {"input": 0, "output": 0}
                self.sent, self.streams = [], []

            def ask(self, path, body=None, seconds=0, **more):
                self.sent.append([part["content"] for part in body["input"]])
                return self.streams.pop(0)

        self.before = threading.enumerate()
        self.client, self.ends = Client(), []
        self.ended = threading.Semaphore(0)
        self.line = direct.Line(self.client)
        self.talk_id = self.line.open({"model": "m"})["thread"]["id"]
        self.talk = self.line._talks[self.talk_id]

        def watcher(method, params):
            if method == "turn/completed":
                test.ends.append(params["turn"]["status"])
                test.ended.release()

        self.line.watch(self.talk_id, watcher)

    def begin(self, prompt, stream):
        self.client.streams.append(stream)
        asked = {"threadId": self.talk_id, "input": [{"type": "text", "text": prompt}]}
        return self.line.request("turn/start", asked)["turn"]["id"]

    def remembered(self):
        said = [part["content"] for part in self.talk["history"]]
        return [words if isinstance(words, str) else words[0]["text"] for words in said]

    def test_a_stopped_turn_is_forgotten_even_when_its_answer_still_comes(self):
        first = Stream("Late.", held=True)
        turn_id = self.begin("one", first)
        self.assertTrue(first.reached.wait(10))
        self.line.request("turn/interrupt", {"threadId": self.talk_id, "turnId": turn_id})
        self.begin("two", Stream("Second."))
        for _ in range(2):
            self.assertTrue(self.ended.acquire(timeout=10))
        first.go_on.set()
        self.assertTrue(first.left.wait(10))
        for thread in threading.enumerate():
            if thread not in self.before:
                thread.join(10)
        self.assertEqual(self.ends, ["interrupted", "completed"])
        self.assertEqual(len(self.client.sent[1]), 1)
        self.assertEqual(self.remembered(), ["two", "Second."])

    def test_a_stop_after_the_last_word_decides_too(self):
        question = self.question("one")
        work = question.work

        def stopped_at_the_end():
            work()  # Everything was read, and nobody was told yet.
            question.stop()

        question.work = stopped_at_the_end
        question.run()
        self.assertEqual((self.ends, self.remembered()), (["interrupted"], []))

    def test_a_whole_answer_is_remembered_before_anyone_hears_of_it(self):
        known = []
        question = self.question("one", lambda method, params: known.append(self.remembered()))
        question.run()
        question.stop()  # Too late to change anything.
        self.assertEqual((known[-1], self.remembered()), (["one", "Whole."], ["one", "Whole."]))

    def question(self, prompt, watcher=None):
        self.client.streams.append(Stream("Whole."))
        params = {"input": [{"type": "text", "text": prompt}]}
        watcher = watcher or self.line._watchers[self.talk_id]
        return direct.Question(self.client, self.talk, params, watcher)


class BothTest(Signing, CodexCase):
    """Codex is there as well: nothing changes for it, and the two never mix."""

    way = {"without_codex": True}

    def setUp(self):
        self.openai = FakeOpenAI()
        self.addCleanup(self.openai.close)
        super().setUp()

    def start(self, **env):
        return super().start(**{"TEST_OPENAI": self.openai.address, **env})

    def test_codex_stays_the_default(self):
        self.assertIn("short name", self.client.refused("chatgpt_add_account"))
        self.add("a", name="light")
        _, facts = self.answer("chatgpt_ask", {"prompt": "x"})
        self.assertEqual(facts["account"], "default")
        _, facts = self.answer("chatgpt_ask", {"prompt": "x", "account": "light"})
        self.assertEqual(facts["account"], "light")
        sent = self.openai.backend.sent
        self.assertEqual((len(self.fake.asked()), len(sent("/codex/responses"))), (1, 1))
        job = self.client.said("chatgpt_generate_image", {"prompt": "x", "account": "light"}, 40)
        self.assertEqual((job["account"], self.openai.backend.pictures), ("light", 1))
        os.makedirs(os.path.join(self.folder, "project", ".git"))
        review = {"folder": os.path.join(self.folder, "project"), "account": "light"}
        said = self.client.refused("chatgpt_review_code", review, 40)
        self.assertIn("the account default, can do it", said)
        self.assertEqual(len(self.fake.asked()), 1)
        usage = self.client.said("chatgpt_usage", {}, 40)
        self.assertEqual([row["account"] for row in usage["accounts"]], ["default", "light"])
        self.assertEqual(usage["recommended_account"], "default")
        mixed = {"name": "light", "without_codex": False}
        self.assertIn("without Codex", self.client.refused("chatgpt_add_account", mixed))

        mixed = {"name": "light", "without_codex": False, "official": True}
        self.assertIn("without Codex", self.client.refused("chatgpt_add_account", mixed))
        self.add("a", name="plain", official=True)
        self.answer("chatgpt_ask", {"prompt": "x", "account": "plain"})
        self.assertEqual(len(self.openai.seen), 1)

        # A limit that is used up is no reason to go to another one.
        self.fake.used = 100
        self.assertIn("used up", self.client.refused("chatgpt_ask", {"prompt": "y"}, 40))
        self.assertEqual((len(self.openai.seen), len(sent("/codex/responses"))), (1, 1))

    def test_signed_out_codex(self):
        home = self.fake.codex_home(os.path.join(self.folder, "out"), sign_in="none")
        client = self.start(CODEX_HOME=home)
        said = client.refused("chatgpt_ask", {"prompt": "x"}, 40)
        self.assertIn("codex login", said)
        self.assertIn("without_codex", said)
        self.add("a", client, name="light")
        _, facts = self.answer("chatgpt_ask", {"prompt": "x"}, client)
        self.assertEqual(facts["account"], "light")
        os.makedirs(os.path.join(self.folder, "project", ".git"))
        review = {"folder": os.path.join(self.folder, "project")}
        self.assertIn("codex login", client.refused("chatgpt_review_code", review, 40))
        # An API key is somebody's choice to look at, not a reason to go elsewhere.
        home = self.fake.codex_home(os.path.join(self.folder, "key"), sign_in="apikey")
        said = self.start(CODEX_HOME=home).refused("chatgpt_ask", {"prompt": "x"}, 40)
        self.assertIn("billed per use", said)
        self.assertEqual(self.fake.asked(), [])

    def test_codexs_own_folder_is_never_sent(self):
        path = os.path.join(self.home, "auth.json")
        said = self.client.refused("chatgpt_ask", {"prompt": "x", "files": [path]}, 40)
        self.assertIn("credential", said)
        target = os.path.join(self.home, "AGENTS.md")
        said = self.client.refused("chatgpt_ask", {"prompt": "x", "save_to": target}, 40)
        self.assertIn("credential", said)
        self.assertFalse(os.path.exists(target))


if __name__ == "__main__":
    unittest.main()
