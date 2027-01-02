"""The usual sign-in without Codex, and everything it is enough for."""

from __future__ import annotations

import json
import os
import socket
import stat
import threading
import time
import unittest
from urllib.parse import parse_qs, urlparse

from fake_chatgpt import ANSWER_SDP, png, wav
from fake_openai import says
from test_direct import DirectCase
from test_live import OFFER, heard, turn, visit

KIND = "codex-sign-in.json"
LIMIT = {"error": {"type": "usage_limit_reached", "message": "no"}}


class BackendCase(DirectCase):
    way = {}

    def setUp(self):
        super().setUp()
        self.backend = self.openai.backend

    def draw(self, prompt="a cat", client=None, **asked):
        asked = {"prompt": prompt, **asked}
        return (client or self.client).said("chatgpt_generate_image", asked, 40)

    def sent(self):
        """Questions so far: how many this way, and how many the documented one."""
        return len(self.backend.sent("/codex/responses")), len(self.openai.seen)


class OneSignInTest(BackendCase):
    def test_one_page_is_enough_for_everything(self):
        asked = {"open_browser": False, "wait_seconds": 0}
        facts = self.client.said("chatgpt_add_account", asked)
        self.assertIn("calls itself Codex", facts["next"])
        page = facts["page"]
        self.assertTrue(page.startswith(self.openai.address + "/oauth/authorize?"))
        self.assertEqual(self.page(), page)  # Asking again goes on waiting for the same page.
        status, shown = self.openai.approve(page, "a", "ko-KR")
        self.assertEqual(status, 200)
        self.assertIn("이제 ChatGPT 구독을 써요", shown)
        facts = self.client.said("chatgpt_add_account")
        self.assertEqual((facts["account"], facts["status"]), ("main", "registered"))
        self.assertEqual((facts["email"], facts["plan"]), ("a-…@example.com", "pro"))
        self.assertIn("everything here but code", facts["works_with"])
        self.assertNotIn("not_included", facts)
        record = self.record(kind=KIND)
        self.assertNotIn("id_token", record)
        self.assertGreater(record["expires_at"], time.time() + 800000)  # As the token itself says.
        self.assertFalse(os.path.exists(self.file_of("main")))
        if os.name != "nt":
            mode = os.stat(self.file_of("main", KIND)).st_mode
            self.assertEqual(stat.S_IMODE(mode), 0o600)
        self.ask()
        self.draw()
        self.client.said("chatgpt_usage")
        self.ask(client=self.start())
        self.assertEqual((self.sent(), self.backend.pictures), ((2, 0), 1))
        self.assertEqual(self.client.said("chatgpt_add_account")["status"], "already registered")

    def test_what_the_user_or_openai_refuses_leaves_nothing(self):
        self.backend.refuses = True
        self.assertEqual(self.openai.approve(self.page(), "a")[0], 400)
        said = self.client.refused("chatgpt_add_account")
        self.assertIn("main was not registered", said)
        self.assertIn("The user said no.", said)
        self.assertFalse(os.path.exists(os.path.dirname(self.file_of("main"))))
        self.backend.refuses = False
        self.add()

    def test_strangers_change_nothing(self):
        asked = parse_qs(urlparse(self.page()).query)
        back = asked["redirect_uri"][0]
        for query in ("code=x", "code=x&state=guess", f"state={asked['state'][0]}&iss=evil"):
            status, shown = self.openai.visit(f"{back}?{query}")
            self.assertEqual(status, 400)
            self.assertIn("another sign-in", shown)
        self.assertFalse(os.path.exists(self.file_of("main", KIND)))

    def test_when_codex_signs_in_at_the_same_time(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            client = self.start(TEST_PORTS=str(taken.getsockname()[1]))
            self.assertIn("ports 1455 and 1457", client.refused("chatgpt_add_account"))
            self.add(client=client, official=True)  # OpenAI lets that one have any other port.

    def test_several(self):
        self.add("a")
        self.add("b", name="work")
        self.assertIn("same e-mail", self.add("a", name="again")["note"])
        _, facts = self.ask()
        self.assertEqual(facts["account"], "main")
        _, facts = self.ask(account="work")
        self.assertEqual(facts["account"], "work")
        self.assertEqual([who for _, _, who in self.backend.seen], ["a", "b"])
        order = {"prompt": "x", "account_order": ["main", "work"]}
        self.assertIn("through Codex", self.client.refused("chatgpt_ask", order))

    def test_renewing_and_signing_out(self):
        self.add()
        first = self.record(kind=KIND)
        self.draw("one")
        self.assertEqual(self.backend.refreshed, 0)
        self.change(kind=KIND, expires_at=time.time() + 100)
        self.draw("two")
        self.backend.turn_down_tokens()
        self.draw("three")
        self.assertEqual(self.backend.refreshed, 2)
        second = self.record(kind=KIND)
        self.assertNotEqual(first["refresh_token"], second["refresh_token"])
        self.assertEqual((first["email"], first["plan"]), (second["email"], second["plan"]))
        others = [self.start(), self.start()]
        self.change(kind=KIND, expires_at=0)
        threads = [
            threading.Thread(target=self.draw, args=(f"p{n}", c)) for n, c in enumerate(others)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual((self.backend.refreshed, self.backend.pictures), (3, 5))

        self.backend.sign_everyone_out()
        for prompt in ("x", "y"):
            said = self.client.refused("chatgpt_ask", {"prompt": prompt})
            self.assertIn("main is not signed in any more", said)
        self.openai.approve(self.page(), "b")  # Somebody else is signed in to the browser.
        said = self.client.refused("chatgpt_add_account")
        self.assertIn("main was not signed in", said)
        self.assertIn("another ChatGPT account", said)
        self.assertEqual(len(self.backend.revoked), 1)  # What isn't kept is handed back.
        self.add()
        self.draw("four")
        token = self.record(kind=KIND)["refresh_token"]
        facts = self.client.said("chatgpt_remove_account", {"name": "main"})
        self.assertNotIn("warning", facts)
        self.assertEqual(self.backend.revoked[1:], [token])


class BothSignInsTest(BackendCase):
    """The documented sign-in next to the usual one."""

    def test_an_account_from_before(self):
        self.add(official=True)  # As version 0.10.0 left it.
        before = self.record()
        self.ask()
        page = self.page()
        self.assertIn("/oauth/authorize?", page)
        self.assertNotIn("person", page)  # The agent sees this address.
        self.assertEqual(self.openai.approve(page, "b")[0], 400)
        self.assertIn("another ChatGPT account", self.client.refused("chatgpt_add_account"))
        self.ask()
        self.assertIn("everything here but code", self.add()["works_with"])
        self.assertEqual(self.record(), before)
        self.draw()
        self.ask()
        self.assertEqual(self.sent(), (0, 3))  # Questions stay where they were.
        rows = self.client.said("chatgpt_models")["models"]
        self.assertEqual(rows[0]["takes"], ["text", "image", "audio"])
        usage = self.client.said("chatgpt_usage")
        self.assertIn("settings/usage", usage["questions"])
        self.assertEqual(usage["included_quota"], "available")
        self.assertEqual(usage["tokens_since_this_server_started"], {"input": 30, "output": 15})
        sound = self.file("a.wav", wav())
        _, facts = self.ask("What is this?", audio=[sound])
        self.assertEqual(self.sent(), (1, 3))
        self.ask("And now?", conversation=facts["conversation"])
        self.assertEqual(self.sent(), (2, 3))  # A conversation doesn't change its way.
        _, facts = self.ask("Just words")
        asked = {"prompt": "x", "audio": [sound], "conversation": facts["conversation"]}
        self.assertIn("without a recording", self.client.refused("chatgpt_ask", asked))
        tokens = [self.record(kind=KIND)["refresh_token"], self.record()["refresh_token"]]
        self.client.said("chatgpt_remove_account", {"name": "main"})
        self.assertEqual([*self.backend.revoked[1:], *self.openai.revoked], tokens)
        self.assertFalse(os.path.exists(os.path.dirname(self.file_of("main"))))

    def test_when_the_usual_way_is_closed(self):
        self.add()
        self.ask()
        gone = (404, {"detail": "Not Found"})
        self.backend.failures = [("/codex/responses", *gone)]
        said = self.client.refused("chatgpt_ask", {"prompt": "x"})
        self.assertIn("name=main and official=true", said)
        self.assertEqual(self.openai.approve(self.page(official=True), "b")[0], 400)
        self.assertIn("another ChatGPT account", self.client.refused("chatgpt_add_account"))
        self.add(official=True)
        again = self.client.said("chatgpt_add_account", {"official": True})
        self.assertEqual(again["status"], "already registered")
        self.backend.failures = [("/wham/usage", *gone), ("/codex/models", *gone)]
        usage = self.client.said("chatgpt_usage")
        self.assertEqual(usage["included_quota"], "unknown")
        self.assertIn("could not be read", usage["limits"])
        self.assertIn("settings/usage", usage["limits"])
        rows = self.client.said("chatgpt_models")["models"]
        self.assertEqual(rows[0]["takes"], ["text", "image"])
        self.ask()
        self.assertEqual(self.sent(), (1, 1))
        self.openai.sign_everyone_out()  # And if that sign-in ends, the usual one is still there.
        self.openai.turn_down_tokens()
        said = self.client.refused("chatgpt_ask", {"prompt": "x"})
        self.assertIn("official=true", said)
        self.ask()
        self.assertEqual(self.sent(), (2, 1))

    def test_only_one_page_at_a_time(self):
        usual = self.page()
        documented = self.page(official=True)
        self.assertIn("/api/accounts/authorize?", documented)
        self.assertEqual(self.page(), documented)  # Left out, it is the page that is open now.
        self.assertNotEqual(self.page(official=False), usual)
        self.add()


class QuestionTest(BackendCase):
    def setUp(self):
        super().setUp()
        self.add()

    def test_request_and_follow_up(self):
        self.backend.answers = [
            [{"type": "reasoning"}, says("Thinking aloud.", phase="commentary"), says("Blue.")],
            [says("Because.")],
        ]
        said, facts = self.ask("Which colour?", system="Be brief.", reasoning_effort="high")
        self.assertEqual((said, facts["model"]), ("Blue.", "gpt-big"))
        self.assertEqual(facts["quota"]["primary"]["before_percent"], 12)
        said, _ = self.ask("Why?", conversation=facts["conversation"])
        self.assertEqual(said, "Because.")
        first, second = self.backend.sent("/codex/responses")
        self.assertEqual(first["reasoning"], {"effort": "high"})
        self.assertIn("Be brief.", first["input"][0]["content"][0]["text"])
        self.assertNotIn("tools", first)
        self.assertEqual(second["input"][:2], first["input"])
        roles = ["developer", "user", "assistant", "user"]
        self.assertEqual([item["role"] for item in second["input"]], roles)

    def test_pictures_json_web_and_decisions(self):
        schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"],
                  "additionalProperties": False}  # fmt: skip
        page = {"type": "web_search_call",
                "action": {"type": "open_page", "url": "https://a.example/"}}  # fmt: skip
        rows = {"q1": {"answer": True, "confidence": 80, "reason": "Yes."}}
        self.backend.answers = [
            [says('{"n": 3}')],
            [page, says("It rained.")],
            [says(json.dumps(rows))],
        ]
        said, _ = self.ask("What?", images=[self.file("a.png", png())], json_schema=schema)
        self.assertEqual(said, '{"n": 3}')
        _, facts = self.ask("News?", web=True)
        self.assertEqual(facts["pages_read"], ["https://a.example/"])
        asked = {"input": "x", "questions": [{"question": "Good?", "type": "yes_no"}]}
        result = self.client.call("chatgpt_decide", asked, 40)
        self.assertEqual(json.loads(result["content"][0]["text"])["decisions"][0]["answer"], True)
        first, second, third = self.backend.sent("/codex/responses")
        kinds = [part["type"] for part in first["input"][1]["content"]]
        self.assertEqual(kinds, ["input_text", "input_image"])
        self.assertEqual(first["text"]["format"]["schema"], schema)
        self.assertEqual(len(second["tools"]), 1)
        self.assertEqual(third["model"], "gpt-6-luna")

    def test_refusals_and_answers_that_end_early(self):
        half = {"type": "response.output_text.delta", "delta": "The first ha"}
        limit = {"code": "usage_limit_reached", "message": "no"}
        failed = {"type": "response.failed", "response": {"error": limit}}
        for number, (status, answer, words) in enumerate((
            (429, LIMIT, "limit is used up"),
            (400, {"detail": "The model is not supported."}, "The model is not supported."),
            (0, [half, failed], "limit is used up"),
            (0, [half, "break"], "broke off"),
        )):  # fmt: skip
            with self.subTest(words=words, status=status):
                if status:
                    self.backend.failures = [("/codex/responses", status, answer)]
                else:
                    self.backend.answers = [answer]
                said = self.client.refused("chatgpt_ask", {"prompt": f"p{number}"}, 40)
                self.assertIn(words, said)
        self.assertIn("The first ha", said)


class PictureTest(BackendCase):
    def setUp(self):
        super().setUp()
        self.add()

    def test_new_ones(self):
        target = os.path.join(self.folder, "cat.png")
        facts = self.draw("고양이 한 마리", n=2, transparent=True, save_to=target)
        self.assertEqual(facts["status"], "completed")
        pictures = []
        for path in facts["saved_to"]:
            with open(path, "rb") as handle:
                pictures.append(handle.read())
        self.assertEqual(sorted(pictures), sorted([png(1), png(2)]))
        wanted = {"prompt": "고양이 한 마리", "background": "transparent", "model": "gpt-image-2",
                  "quality": "auto", "size": "auto"}  # fmt: skip
        self.assertEqual(self.backend.sent("/images/generations"), [wanted, wanted])
        self.assertEqual(facts["quota"]["primary"]["before_percent"], 12)
        self.assertEqual(self.openai.seen, [])  # No model is asked to pass it on.

    def test_changed_ones(self):
        one, two = self.file("my secret.png", png()), self.file("b.png", png(9))
        self.draw("Put them together", images=[one, two])
        (body,) = self.backend.sent("/images/edits")
        self.assertEqual(body["background"], "opaque")
        self.assertEqual(len(body["images"]), 2)
        self.assertTrue(body["images"][0]["image_url"].startswith("data:image/png;base64,"))
        self.assertNotIn("secret", json.dumps(body))
        with open(one, "rb") as handle:
            self.assertEqual(handle.read(), png())

    def test_refusals_are_told_as_they_are(self):
        policy = {"error": {"code": "moderation_blocked", "message": "Not this picture."}}
        for number, (status, body, words) in enumerate((
            (429, LIMIT, "limit is used up"),
            (429, {"detail": "Slow down"}, "no more of these just now: Slow down"),
            (400, policy, "Not this picture."),
            (403, b"<html>Just a moment</html>", "refused this"),
            (404, {"detail": "Not Found"}, "don't know this request any more"),
            (500, {}, "HTTP 500"),
        )):  # fmt: skip
            with self.subTest(words=words):
                self.backend.failures = [("/codex/images", status, body)]
                said = self.client.refused("chatgpt_generate_image", {"prompt": f"p{number}"}, 40)
                self.assertIn(words, said)
        self.backend.failures = [("/codex/images", 401, {})] * 2  # Also the renewed token.
        said = self.client.refused("chatgpt_generate_image", {"prompt": "who"}, 40)
        self.assertIn("remove the account and add it again", said)
        self.backend.failures = [("/codex/images", 503, {})]  # Turned away unread: one more try.
        self.draw("now")
        self.assertEqual(self.backend.pictures, 1)
        asked = {"prompt": "x", "service_tier": "fast"}
        said = self.client.refused("chatgpt_generate_image", asked)
        self.assertIn("does not offer", said)

    def test_only_within_the_plan(self):
        self.backend.used, self.backend.credits = 100, True
        sound = self.file("a.wav", wav())
        for tool, asked in (
            ("chatgpt_generate_image", {"prompt": "x"}),
            ("chatgpt_transcribe", {"audio": sound}),
            ("chatgpt_ask", {"prompt": "x"}),
            ("chatgpt_start_live", {"open_browser": False}),
        ):
            said = self.client.refused(tool, asked)
            self.assertIn("Nothing was started", said)
            self.assertIn("CHATGPT_MCP_ALLOW_CREDITS=on", said)
        self.assertEqual((self.backend.seen, self.backend.sounds), ([], []))
        self.assertEqual(self.client.said("chatgpt_usage")["included_quota"], "exhausted")
        self.draw(client=self.start(CHATGPT_MCP_ALLOW_CREDITS="on"))
        self.backend.failures = [("/wham/usage", 500, {})]
        said = self.client.refused("chatgpt_generate_image", {"prompt": "x"})
        self.assertIn("Nothing was started", said)
        self.assertEqual(self.backend.pictures, 1)

    def test_waiting_and_stopping(self):
        self.openai.hold.clear()
        job = self.draw("slow", n=3, wait_seconds=0)
        self.assertEqual(job["status"], "running")
        stop = {"job_id": job["job_id"], "stop": True}
        result = self.client.call("chatgpt_job_status", stop)
        self.assertEqual(json.loads(result["content"][1]["text"])["status"], "stopped")
        self.openai.hold.set()
        job = self.draw("again", wait_seconds=0)
        self.assertEqual(self.draw("again")["job_id"], job["job_id"])
        time.sleep(0.3)
        self.assertEqual(len(self.backend.sent("/images/")), 2)  # The other two never went out.


class SoundTest(BackendCase):
    def setUp(self):
        super().setUp()
        self.add()
        self.sound = self.file("my secret.wav", wav())

    def transcribe(self, **asked):
        result = self.client.call("chatgpt_transcribe", {"audio": self.sound, **asked}, 40)
        self.assertFalse(result["isError"], result)
        return result["content"][0]["text"], json.loads(result["content"][1]["text"])

    def test_dictation(self):
        said, facts = self.transcribe()
        self.assertEqual((said, facts["model"]), ("Good morning.", "dictation"))
        ((head, raw),) = self.backend.sounds
        self.assertEqual(raw, wav())
        disposition = 'Content-Disposition: form-data; name="file"; filename="audio.wav"'
        self.assertEqual(head, f"{disposition}\r\nContent-Type: audio/wav")
        self.backend.hears = " "
        target = os.path.join(self.folder, "text.txt")
        said, facts = self.transcribe(save_to=target)
        self.assertEqual((said, facts["saved_to"]), ("[no speech]", [target]))
        self.assertEqual(self.openai.seen, [])

    def test_with_wishes_a_model_listens(self):
        self.backend.answers = [[says("Speaker 1: 안녕")]]
        said, facts = self.transcribe(language="Korean", speakers=True)
        self.assertEqual((said, facts["model"]), ("Speaker 1: 안녕", "gpt-big"))
        (body,) = self.backend.sent("/codex/responses")
        words, sound = body["input"][1]["content"]
        self.assertIn("Korean", words["text"])
        self.assertEqual(sound["type"], "input_audio")
        self.assertTrue(sound["audio_url"].startswith("data:audio/wav;base64,"))
        asked = {"audio": self.sound, "model": "gpt-6-luna"}
        said = self.client.refused("chatgpt_transcribe", asked)
        self.assertIn("can't take audio. These can: gpt-big", said)
        self.assertEqual(self.backend.sounds, [])

    def test_questions_about_a_recording(self):
        self.backend.answers = [[says("A bell.")], [says("In C.")]]
        said, facts = self.ask("What is this?", audio=[self.sound])
        self.assertEqual(said, "A bell.")
        said, _ = self.ask("Which note?", conversation=facts["conversation"])
        self.assertEqual(said, "In C.")
        _, second = self.backend.sent("/codex/responses")
        self.assertEqual(len(second["input"]), 4)
        self.ask("And this?", audio=[self.sound], conversation=facts["conversation"])


class UsageTest(BackendCase):
    def test_numbers_and_models(self):
        self.add()
        self.backend.credits = True
        usage = self.client.said("chatgpt_usage")
        self.assertEqual([w["used_percent"] for w in usage["limits"]], [12, 40])
        self.assertEqual([w["window"] for w in usage["limits"]], ["5 hours", "7 days"])
        self.assertEqual((usage["plan"], usage["included_quota"]), ("pro", "available"))
        self.assertEqual(usage["extra_credits"], {"balance": "12.50", "used_by_these_tools": False})
        self.assertIn("GPT-Spark", usage["other_limits"])
        self.assertNotIn("questions", usage)
        rows = self.client.said("chatgpt_models")["models"]
        takes = [["text", "image", "audio"], ["text", "image"]]
        self.assertEqual([row["takes"] for row in rows], takes)
        for status, body in ((404, {}), (500, {})):
            self.backend.failures = [("/wham/usage", status, body)]
            usage = self.client.said("chatgpt_usage")
            self.assertEqual(usage["included_quota"], "unknown")
            self.assertIn("could not be read", usage["limits"])


class LiveTest(BackendCase):
    def setUp(self):
        super().setUp()
        self.add()

    def test_a_whole_conversation(self):
        asked = {"open_browser": False, "instructions": "Weather", "web": True}
        page = self.client.said("chatgpt_start_live", asked)["page"]
        self.assertTrue(json.loads(visit(page, "state")[1])["relays"])
        self.assertEqual(json.loads(visit(page, "heard", "POST", "[]")[1]), [])
        status, raw = visit(page, "offer", "POST", OFFER)
        self.assertEqual((status, json.loads(raw)), (200, {"sdp": ANSWER_SDP}))
        (call,) = self.backend.sent("/realtime/calls")
        self.assertEqual(call["sdp"], OFFER)
        session = call["session"]
        self.assertEqual(set(session), {"model", "instructions", "delegation"})
        self.assertIn("Weather", session["instructions"])

        def tell(*events):
            status, raw = visit(page, "heard", "POST", json.dumps(events))
            self.assertEqual(status, 200)
            return json.loads(raw)

        ask = {"type": "delegation", "target": "client", "id": "d1",
               "content": [{"type": "input_text", "text": "Look up the weather"}]}  # fmt: skip
        self.backend.answers = [[says("비가 와요. " * 60)], [says("Tomorrow too.")]]
        self.assertEqual(
            tell(
                {"type": "session.started", "session": {"id": "s1"}},
                heard("user", "안녕"),
                heard("user", "하세요"),
                heard("assistant", "반가"),
                turn("user", "안녕하세요."),
                turn("assistant", "반가워요."),
                {"type": "delegation.created", "item": ask},
                {"type": "delegation.created", "item": {**ask, "id": "d2"}},
                {"type": "delegation.created", "item": {**ask, "target": "server"}},
                heard("assistant", "잠시만"),
                "nonsense",
            ),
            [],
        )
        said, facts = self.status()
        words = "User: 안녕하세요.\nChatGPT: 반가워요.\nChatGPT: 잠시만"
        self.assertEqual((said, facts["status"]), (words, "talking"))
        answers, deadline = [], time.monotonic() + 20
        while not any(a["delegation_item_id"] == "d2" for a in answers):
            self.assertLess(time.monotonic(), deadline)
            answers += tell()
            time.sleep(0.05)
        first = [a for a in answers if a["delegation_item_id"] == "d1"]
        self.assertGreater(len(first), 1)  # One message on a call may carry 500 bytes.
        self.assertTrue(all(len(a["content"][0]["text"].encode()) <= 500 for a in first))
        self.assertEqual("".join(a["content"][0]["text"] for a in first), "비가 와요. " * 60)
        self.assertEqual(
            (first[0]["type"], first[0]["channel"]), ("delegation.context.append", "speakable")
        )
        one, two = self.backend.sent("/codex/responses")
        self.assertEqual(one["tools"][0]["type"], "web_search")
        self.assertIn("Look up the weather", one["input"][1]["content"][0]["text"])
        self.assertIn("User: 안녕하세요.", one["input"][1]["content"][0]["text"])
        self.assertEqual(len(two["input"]), 4)  # It remembers what it was asked before.

        self.backend.used = 16
        self.assertEqual(json.loads(visit(page, "end", "POST")[1])["status"], "ended")
        said, facts = self.status()
        self.assertEqual((said, facts["status"]), (words, "ended"))
        self.assertEqual(facts["quota"]["primary"]["delta_pp"], 4)
        self.assertEqual(visit(page, "heard", "POST", "{")[0], 400)

    def status(self):
        said, facts = self.client.call("chatgpt_live_status", {})["content"]
        return said["text"], json.loads(facts["text"])

    def start_call(self):
        page = self.client.said("chatgpt_start_live", {"open_browser": False})["page"]
        return page, visit(page, "offer", "POST", OFFER)

    def test_refused_call(self):
        self.backend.pick_up = lambda offer: None
        _, (status, raw) = self.start_call()
        self.assertEqual(status, 502)
        self.assertIn("No voice on this plan", json.loads(raw)["error"])
        self.backend.pick_up = lambda offer: "<html>"
        _, (status, raw) = self.start_call()
        self.assertEqual(status, 502)
        self.assertEqual(self.status()[1]["status"], "ended")

    def test_with_the_documented_sign_in_too(self):
        self.add(official=True)
        self.openai.answers = [[says("Sunny.")]]
        page, (status, _) = self.start_call()
        self.assertEqual(status, 200)
        ask = {"type": "delegation", "target": "client", "id": "d1", "content": []}
        event = {"type": "delegation.created", "item": ask}
        answers, deadline = [], time.monotonic() + 20
        visit(page, "heard", "POST", json.dumps([event]))
        while not answers and time.monotonic() < deadline:
            answers = json.loads(visit(page, "heard", "POST", "[]")[1])
            time.sleep(0.05)
        self.assertEqual(answers[0]["content"][0]["text"], "Sunny.")
        self.assertEqual(self.sent(), (0, 1))  # A question like any other.
        self.assertEqual(len(self.backend.sent("/realtime/calls")), 1)

    def test_trouble_during_a_call(self):
        page, (status, _) = self.start_call()
        self.assertEqual(status, 200)
        ask = {"type": "delegation", "target": "client", "id": "d1", "content": []}
        self.backend.failures = [("/codex/responses", 403, {"detail": "Region not permitted"})]
        event = {"type": "delegation.created", "item": ask}
        answers, deadline = [], time.monotonic() + 20
        visit(page, "heard", "POST", json.dumps([event]))
        while not answers and time.monotonic() < deadline:
            answers = json.loads(visit(page, "heard", "POST", "[]")[1])
            time.sleep(0.05)
        self.assertIn("Region not permitted", answers[0]["content"][0]["text"])
        event = {"type": "error", "error": {"message": "The voice limit is reached."}}
        visit(page, "heard", "POST", json.dumps([event]))
        while self.status()[1]["status"] != "ended" and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertIn("The voice limit is reached.", self.status()[1]["reason"])


if __name__ == "__main__":
    unittest.main()
