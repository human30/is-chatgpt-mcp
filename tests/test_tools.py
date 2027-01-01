"""Every tool, from the MCP message to the request that ChatGPT would get."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import unittest

from case import CodexCase
from fake_chatgpt import draws, find_codex, looks_up, patches, png, runs, says, wav
from stdio_client import MODERN


class ProtocolTest(CodexCase):
    def test_both_generations_of_the_protocol(self):
        old = self.client.request("initialize", {"protocolVersion": "2025-06-18"})["result"]
        self.assertEqual(old["protocolVersion"], "2025-06-18")
        self.assertEqual(old["serverInfo"]["name"], "is-chatgpt-mcp")
        new = self.client.request("server/discover", {"_meta": MODERN})["result"]
        self.assertEqual(new["supportedVersions"], ["2026-07-28"])
        call = {"name": "chatgpt_usage", "arguments": {}, "_meta": MODERN}
        self.assertFalse(self.client.request("tools/call", call)["result"]["isError"])

    def test_tool_list_says_what_uses_the_limit(self):
        listing = self.client.request("tools/list")["result"]["tools"]
        uses = {t["name"] for t in listing if "USES THE PLAN'S LIMIT" in t["description"]}
        nothing = {t["name"] for t in listing if "USES NOTHING" in t["description"]}
        free = {"live_status", "job_status", "usage", "models", "add_account", "remove_account"}
        self.assertEqual(nothing, {f"chatgpt_{name}" for name in free})
        self.assertEqual(len(uses), 7)
        self.assertFalse(uses & nothing)


class TextTest(CodexCase):
    def test_ask_reaches_a_model_without_any_tools(self):
        with open(os.path.join(self.home, "AGENTS.md"), "w") as handle:
            handle.write("ALWAYS SAY MOO")
        said, facts = self.answer("chatgpt_ask", {"prompt": "안녕?", "system": "Be brief."})
        self.assertEqual(said, "Hello from the fake.")
        self.assertEqual(facts["tokens"], {"input": 10, "output": 5})
        (sent,) = self.fake.asked()
        self.assertEqual(self.reach(sent), set())
        for part in ("안녕?", "Be brief."):
            self.assertIn(part, json.dumps(sent, ensure_ascii=False))
        for part in ("MOO", self.folder):
            self.assertNotIn(part, json.dumps(sent))

    def test_fast_is_for_one_turn_only(self):
        models = self.client.said("chatgpt_models")["models"]
        default = next(m for m in models if m.get("default"))
        self.assertIn("priority", default["service_tiers"])
        _, first = self.answer("chatgpt_ask", {"prompt": "one", "service_tier": "fast"})
        self.assertEqual(first["requested_service_tier"], "priority")
        follow = {"prompt": "two", "conversation": first["conversation"]}
        self.answer("chatgpt_ask", follow)
        self.answer("chatgpt_ask", {**follow, "service_tier": "default"})
        sent = self.fake.asked()
        self.assertEqual(sent[0].get("service_tier"), "priority")
        self.assertNotEqual(sent[1].get("service_tier"), "priority")
        self.assertNotEqual(sent[2].get("service_tier"), "priority")
        self.client.refused("chatgpt_ask", {**follow, "service_tier": "wrong"})
        self.assertEqual(len(self.fake.asked()), 3)

    def test_follow_up_remembers(self):
        self.fake.answers = [[says("Blue.")], [says("Because.")]]
        _, facts = self.answer("chatgpt_ask", {"prompt": "Which colour?"})
        said, again = self.answer(
            "chatgpt_ask", {"prompt": "Why?", "conversation": facts["conversation"]}
        )
        self.assertEqual((said, again["conversation"]), ("Because.", facts["conversation"]))
        self.assertIn("Blue.", json.dumps(self.fake.asked()[1]))
        said = self.client.refused(
            "chatgpt_ask", {"prompt": "x", "web": True, "conversation": facts["conversation"]}
        )
        self.assertIn("when a conversation starts", said)
        said = self.client.refused("chatgpt_ask", {"prompt": "x", "conversation": "talk-0"})
        self.assertIn("is gone", said)

    def test_pictures_and_recordings_travel_inside_the_request(self):
        picture = self.file("secret name.png", png())
        sound = self.file("call.wav", wav())
        self.answer("chatgpt_ask", {"prompt": "What?", "images": [picture], "audio": [sound]})
        (sent,) = self.fake.asked()
        kinds = [part["type"] for part in sent["input"][-1]["content"]]
        self.assertEqual(kinds, ["input_text", "input_image", "input_audio"])
        self.assertIn(base64.b64encode(wav()).decode(), json.dumps(sent))
        self.assertNotIn("secret name", json.dumps(sent))

    def test_text_files_attach_cleanly_and_block_unsafe_or_binary(self):
        note = self.file("notes/spec.py", b"VALUE = 42\n")
        self.answer("chatgpt_ask", {"prompt": "Explain", "files": [note]})
        (sent,) = self.fake.asked()
        dumped = json.dumps(sent)
        self.assertIn("VALUE = 42", dumped)
        self.assertIn("spec.py", dumped)
        self.assertNotIn(self.folder, dumped)
        secret = self.file(".ssh/id_rsa", b"not-for-api\n")
        self.assertIn("credential", self.client.refused("chatgpt_ask", {"prompt": "x", "files": [secret]}))
        binary = self.file("bin.dat", b"\x00\x01\x02\x03")
        self.assertIn("binary", self.client.refused("chatgpt_ask", {"prompt": "x", "files": [binary]}))
        self.assertEqual(len(self.fake.asked()), 1)

    def test_web_search_and_nothing_else(self):
        target = os.path.join(self.folder, "written.txt")
        self.fake.answers = [[looks_up("news")], [patches(target)], [says("It rained.")]]
        said, _ = self.answer("chatgpt_ask", {"prompt": "News?", "web": True})
        self.assertEqual(said, "It rained.")
        (search,) = self.fake.sent("/alpha/search")
        self.assertTrue(search["settings"]["external_web_access"])
        first, second, _ = self.fake.asked()
        self.assertIn("rained in Seoul", json.dumps(second["input"][-1]))
        self.assertIn("web__run", self.reach(first))
        self.assertFalse(self.reach(first) & {"exec_command", "image_gen__imagegen", "view_image"})
        self.assertFalse(os.path.exists(target))  # Codex offers patches, but has nowhere to work.

    def test_json_model_and_effort(self):
        schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"],
                  "additionalProperties": False}  # fmt: skip
        self.fake.answers = [[says('{"n": 3}')]]
        arguments = {"prompt": "x", "json_schema": schema, "model": "gpt-6-luna"}
        said, facts = self.answer("chatgpt_ask", {**arguments, "reasoning_effort": "low"})
        self.assertEqual((said, facts["model"]), ('{"n": 3}', "gpt-6-luna"))
        (sent,) = self.fake.asked()
        self.assertEqual(sent["text"]["format"]["schema"], schema)
        self.assertEqual((sent["model"], sent["reasoning"]["effort"]), ("gpt-6-luna", "low"))
        said = self.client.refused("chatgpt_ask", {"prompt": "x", "model": "gpt-99"})
        self.assertIn("gpt-6-luna", said)
        said = self.client.refused("chatgpt_ask", {**arguments, "reasoning_effort": "huge"})
        self.assertIn("knows these efforts", said)
        self.assertEqual(len(self.fake.asked()), 1)

    def test_long_and_wanted_answers_go_to_files(self):
        target = os.path.join(self.folder, "답.txt")
        self.fake.answers = [[says("짧은 답")], [says("x" * 40_000)]]
        _, facts = self.answer("chatgpt_ask", {"prompt": "a", "save_to": target})
        self.assertEqual(facts["saved_to"], [target])
        self.assertEqual(self.read(target).decode(), "짧은 답")
        said, facts = self.answer("chatgpt_ask", {"prompt": "b"})
        self.assertLess(len(said), 5_000)
        self.assertEqual(self.read(facts["saved_to"][0]), b"x" * 40_000)

    def test_transcribe(self):
        self.fake.answers = [[says("안녕하세요.")]]
        sound = self.file("memo.wav", wav())
        said, facts = self.answer("chatgpt_transcribe", {"audio": sound, "language": "Korean"})
        self.assertEqual(said, "안녕하세요.")
        (sent,) = self.fake.asked()
        self.assertEqual(self.reach(sent), set())
        self.assertIn("transcription service", json.dumps(sent))
        long = self.file("long.wav", wav(21 * 60))
        self.assertIn("21 minutes", self.client.refused("chatgpt_transcribe", {"audio": long}))
        flac = self.file("a.flac", b"fLaC" + bytes(50))
        self.assertIn("ffmpeg", self.client.refused("chatgpt_transcribe", {"audio": flac}))
        said = self.client.refused("chatgpt_transcribe", {"audio": sound, "model": "gpt-6-luna"})
        self.assertIn("can't take audio", said)
        self.assertEqual(len(self.fake.asked()), 1)

    def test_decide(self):
        rows = {
            "q1": {"answer": False, "confidence": 80, "reason": "No complaint."},
            "q2": {"answer": "praise", "confidence": 95, "reason": "It is kind."},
            "q3": {"answer": 9, "confidence": 70, "reason": "Very warm."},
        }
        questions = [
            {"question": "Is it a complaint?", "type": "yes_no"},
            {"question": "What is it?", "type": "choice", "choices": ["praise", "question"]},
            {"question": "How warm?", "type": "score"},
        ]
        asked = {"input": "Lovely shop!", "questions": questions}
        self.fake.answers = [[says(json.dumps(rows))], [says(json.dumps({**rows, "q3": {}}))]]
        said, facts = self.answer("chatgpt_decide", asked)
        found = json.loads(said)["decisions"]
        self.assertEqual([row["answer"] for row in found], [False, "praise", 9])
        self.assertEqual(facts["model"], "gpt-6-luna")
        (sent,) = self.fake.asked()
        self.assertTrue(sent["text"]["format"]["strict"])
        self.assertIn("did not fit", self.client.refused("chatgpt_decide", asked))
        bad = {"input": "x", "questions": [{"question": "?", "type": "choice", "choices": ["a"]}]}
        self.assertIn("2 to 50", self.client.refused("chatgpt_decide", bad))


class PictureTest(CodexCase):
    def test_new_pictures(self):
        self.fake.answers = [[draws()], [draws()]]
        asked = {"prompt": "a cat", "n": 2, "preview": True, "save_to": self.folder}
        result = self.client.call("chatgpt_generate_image", asked, 40)
        self.assertFalse(result["isError"], result)
        facts = json.loads(result["content"][0]["text"])
        self.assertEqual([self.read(p) for p in facts["saved_to"]], [png(1), png(2)])
        self.assertEqual([c["type"] for c in result["content"]], ["text", "image", "image"])
        reach = self.reach(self.fake.asked()[0])
        self.assertIn("image_gen__imagegen", reach)
        self.assertFalse(reach & {"exec_command", "web__run", "view_image"})

    def test_edits_get_the_picture_and_leave_it_alone(self):
        original = self.file("cat.png", png(7))
        self.fake.answers = [[draws("add a hat", ", num_last_images_to_include: 1")]]
        facts = self.client.said(
            "chatgpt_generate_image", {"prompt": "add a hat", "images": [original]}, 40
        )
        (body,) = self.fake.sent("/images/edits")
        self.assertIn(base64.b64encode(png(7)).decode(), json.dumps(body))
        self.assertEqual(self.read(original), png(7))
        self.assertNotIn(original, facts["saved_to"])

    def test_no_picture_is_a_failure(self):
        self.fake.answers = [[says("I'd rather not.")]]
        said = self.client.refused("chatgpt_generate_image", {"prompt": "x"}, 40)
        self.assertIn("without making a picture", said)
        self.assertIn("rather not", said)


class JobTest(CodexCase):
    def test_slow_answer_is_fetched_not_asked_again(self):
        self.fake.hold.clear()
        self.fake.answers = [[says("Slow answer.")], [says("Second answer.")]]
        asked = {"prompt": "slow", "wait_seconds": 1}
        job = self.client.said("chatgpt_ask", asked, 40)
        self.assertEqual(job["status"], "running")
        same = self.client.said("chatgpt_ask", asked, 40)
        self.assertEqual(same["job_id"], job["job_id"])
        self.fake.hold.set()
        said, facts = self.answer("chatgpt_job_status", {"job_id": job["job_id"]})
        self.assertEqual((said, facts["status"]), ("Slow answer.", "completed"))
        self.assertEqual(len(self.fake.asked()), 1)
        said, _ = self.answer("chatgpt_ask", {"prompt": "slow"})  # A new wish is a new turn.
        self.assertEqual(said, "Second answer.")
        jobs = self.client.said("chatgpt_job_status")["recent_jobs"]
        self.assertEqual(len(jobs), 2)

    def test_cancelled_call_leaves_the_job(self):
        self.fake.hold.clear()
        params = {"name": "chatgpt_ask", "arguments": {"prompt": "slow"}}
        first = self.client.begin("tools/call", params)
        deadline = time.monotonic() + 20
        while not self.fake.asked() and time.monotonic() < deadline:
            time.sleep(0.05)
        self.client.notify("notifications/cancelled", {"requestId": first})
        self.fake.hold.set()
        said, _ = self.answer("chatgpt_ask", {"prompt": "slow"})
        self.assertEqual(said, "Hello from the fake.")
        self.assertEqual(len(self.fake.asked()), 1)

    def test_overlapping_jobs_do_not_claim_each_others_quota(self):
        self.fake.hold.clear()
        jobs = [self.client.said("chatgpt_ask", {"prompt": p, "wait_seconds": 0}, 40)
                for p in ("one", "two")]
        self.fake.used = 16
        self.fake.hold.set()
        for job in jobs:
            _, facts = self.answer("chatgpt_job_status", {"job_id": job["job_id"]})
            self.assertEqual(facts["quota"]["primary"]["status"], "overlap")
            self.assertIsNone(facts["quota"]["primary"]["delta_pp"])

    def test_stop_and_too_many(self):
        self.fake.hold.clear()
        jobs = [
            self.client.said("chatgpt_ask", {"prompt": f"p{i}", "wait_seconds": 0}, 40)
            for i in range(4)
        ]
        said = self.client.refused("chatgpt_ask", {"prompt": "p5"}, 40)
        self.assertIn("already going", said)
        said, facts = self.answer("chatgpt_job_status", {"job_id": jobs[0]["job_id"], "stop": True})
        self.assertEqual(facts["status"], "stopped")

    def test_steer_and_live_phase(self):
        self.fake.hold.clear()
        job = self.client.said("chatgpt_ask", {"prompt": "hello", "wait_seconds": 0}, 40)
        self.assertIn("phase", job)
        self.assertIn("steps", job)
        self.assertTrue(job["can_steer"])
        self.client.refused("chatgpt_job_status", {"job_id": job["job_id"], "steer": "x", "stop": True})
        steered = self.client.said("chatgpt_job_status", {"job_id": job["job_id"], "steer": "Be concise"})
        self.assertEqual(steered["job_id"], job["job_id"])
        self.fake.hold.set()
        self.answer("chatgpt_job_status", {"job_id": job["job_id"]})

    def test_codex_is_started_again_after_a_crash(self):
        self.answer("chatgpt_ask", {"prompt": "a"})
        self.fake.hold.clear()
        params = {"name": "chatgpt_ask", "arguments": {"prompt": "b"}}
        number = self.client.begin("tools/call", params)
        deadline = time.monotonic() + 20
        while len(self.fake.asked()) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        _end_codex(self.client.process.pid)
        result = self.client.wait(number)["result"]
        self.assertTrue(result["isError"])
        self.assertIn("Codex stopped", result["content"][0]["text"])
        self.fake.hold.set()
        self.answer("chatgpt_ask", {"prompt": "c"})


class PlanTest(CodexCase):
    def test_job_measures_when_it_finishes_not_when_polled(self):
        self.fake.hold.clear()
        job = self.client.said("chatgpt_ask", {"prompt": "slow", "wait_seconds": 0}, 40)
        self.fake.used = 15
        self.fake.hold.set()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            recent = self.client.said("chatgpt_job_status")["recent_jobs"][0]
            if recent["status"] == "completed":
                break
            time.sleep(0.1)
        self.fake.used = 21
        _, facts = self.answer("chatgpt_job_status", {"job_id": job["job_id"]})
        quota = facts["quota"]
        self.assertEqual(quota, recent["quota"])
        self.assertEqual(quota["primary"]["before_percent"], 12)
        self.assertEqual(quota["primary"]["after_percent"], 15)
        self.assertEqual(quota["primary"]["delta_pp"], 3)
        self.assertEqual(quota["primary"]["minutes"], 300)
        self.assertEqual(quota["secondary"]["delta_pp"], 0)
        self.assertEqual(quota["secondary"]["status"], "unchanged")
        self.assertEqual(len(self.fake.asked()), 1)

    def test_usage_and_models(self):
        facts = self.client.said("chatgpt_usage")
        self.assertEqual(facts["plan"], "pro")
        self.assertEqual([w["window"] for w in facts["limits"]], ["5 hours", "7 days"])
        self.assertEqual(facts["limits"][0]["left_percent"], 88)
        self.assertIn("resets_in", facts["limits"][0])
        self.assertIn("pace", facts["limits"][0])
        self.assertEqual(facts["extra_credits"], {"balance": "12.50", "used_by_these_tools": False})
        models = self.client.said("chatgpt_models")["models"]
        self.assertTrue(any("audio" in m["takes"] for m in models))
        self.assertEqual(self.fake.asked(), [])

    def test_money_is_never_used_unasked(self):
        self.fake.used = 100
        for tool, arguments in (
            ("chatgpt_ask", {"prompt": "x"}),
            ("chatgpt_generate_image", {"prompt": "x"}),
            ("chatgpt_start_live", {"open_browser": False}),
        ):
            said = self.client.refused(tool, arguments, 40)
            self.assertIn("used up", said)
            self.assertIn("CHATGPT_MCP_ALLOW_CREDITS", said)
        self.assertEqual(self.fake.asked(), [])
        allowed = self.start(CHATGPT_MCP_ALLOW_CREDITS="on")
        self.answer("chatgpt_ask", {"prompt": "x"}, allowed)
        self.fake.credits = False
        said = self.start(CHATGPT_MCP_ALLOW_CREDITS="on").refused("chatgpt_ask", {"prompt": "x"})
        self.assertNotIn("CREDITS", said)

    def test_api_keys_are_refused(self):
        for sign_in, words in (("apikey", "billed per use"), ("none", "codex login")):
            home = self.fake.codex_home(os.path.join(self.folder, sign_in), sign_in=sign_in)
            client = self.start(CODEX_HOME=home, OPENAI_API_KEY="sk-from-the-environment")
            for tool, arguments in (("chatgpt_ask", {"prompt": "x"}), ("chatgpt_usage", {})):
                self.assertIn(words, client.refused(tool, arguments, 40))
        self.assertEqual(self.fake.asked(), [])

    def test_missing_client(self):
        client = self.start(CHATGPT_MCP_CODEX=os.path.join(self.folder, "nowhere"))
        self.assertIn("does not exist", client.refused("chatgpt_usage"))

    def test_the_users_own_servers_stay_off(self):
        mark = os.path.join(self.folder, "started")
        more = f"""
[mcp_servers."their.server"]
command = {json.dumps(find_codex())}
args = ["login", "status"]
[mcp_servers.writer]
command = "python3"
args = ["-c", {json.dumps(f"open({mark!r}, 'w')")}]
"""
        home = self.fake.codex_home(os.path.join(self.folder, "busy"), more)
        client = self.start(CODEX_HOME=home)
        self.answer("chatgpt_ask", {"prompt": "x"}, client)
        self.answer("chatgpt_ask", {"prompt": "x", "web": True}, client)
        self.assertFalse(os.path.exists(mark))


class SafetyTest(CodexCase):
    def test_only_real_media_is_sent(self):
        key = self.file("cute.png", b"-----BEGIN OPENSSH PRIVATE KEY-----\n")
        for tool, arguments in (
            ("chatgpt_ask", {"prompt": "x", "images": [key]}),
            ("chatgpt_ask", {"prompt": "x", "audio": [key]}),
            ("chatgpt_transcribe", {"audio": key}),
            ("chatgpt_generate_image", {"prompt": "x", "images": [key]}),
        ):
            self.assertIn("not a supported", self.client.refused(tool, arguments))
        self.assertEqual(self.fake.asked(), [])

    def test_results_stay_out_of_private_folders(self):
        target = os.path.join(self.folder, ".ssh", "x.png")
        self.client.refused("chatgpt_generate_image", {"prompt": "x", "save_to": target}, 40)
        self.assertEqual(self.fake.asked(), [])


class CodeTest(CodexCase):
    def setUp(self):
        super().setUp()
        self.project = os.path.join(self.folder, "project")
        self.file("project/a.txt", b"one\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-qm", "x")
        self.file("project/a.txt", b"two\n")

    def git(self, *arguments):
        subprocess.run(["git", "-C", self.project, *arguments], check=True, capture_output=True)

    def test_review(self):
        finding = {"title": "Wrong number", "body": "It says two.", "confidence_score": 0.9,
                   "priority": 1, "code_location": {
                       "absolute_file_path": os.path.join(self.project, "a.txt"),
                       "line_range": {"start": 1, "end": 1}}}  # fmt: skip
        verdict = {
            "findings": [finding],
            "overall_correctness": "patch is incorrect",
            "overall_explanation": "One problem.",
            "overall_confidence_score": 0.9,
        }
        self.fake.answers = [[says(json.dumps(verdict))], [says(json.dumps(verdict))]]
        said, _ = self.answer(
            "chatgpt_review_code",
            {"folder": self.project, "service_tier": "priority", "reasoning_effort": "high"},
        )
        self.assertEqual(self.fake.asked()[0].get("service_tier"), "priority")
        self.assertEqual(self.fake.asked()[0]["reasoning"]["effort"], "high")
        self.assertIn("One problem.", said)
        self.assertIn("Wrong number", said)
        self.answer("chatgpt_review_code", {"folder": self.project, "base_branch": "main"})
        self.assertIn("main", json.dumps(self.fake.asked()[1]["input"][-1]))
        self.fake.answers = [[says(json.dumps(verdict))]]
        self.answer(
            "chatgpt_review_code",
            {"folder": self.project, "mode": "adversarial", "focus": "Check race conditions"},
        )
        adv_body = json.dumps(self.fake.asked()[2]["input"][-1])
        self.assertIn("adversarial", adv_body)
        self.assertIn("Check race conditions", adv_body)
        for bad in ({"base_branch": "a", "commit": "b"}, {"commit": "--output=/tmp/x"}):
            self.client.refused("chatgpt_review_code", {"folder": self.project, **bad}, 40)

    @unittest.skipIf(os.name == "nt", "Codex's Windows sandbox needs its own setup")
    def test_only_edit_can_write_and_only_there(self):
        outside = os.path.join(os.path.expanduser("~"), "chatgpt-mcp-test-outside")
        command = f"cat a.txt; echo new > new.txt; echo no > {outside}"
        new = os.path.join(self.project, "new.txt")
        self.fake.answers = [[runs(command)], [says("Read.")], [runs(command)], [says("Done.")]]
        with open(os.path.join(self.home, "config.toml"), encoding="utf-8") as handle:
            settings = handle.read()
        self.answer("chatgpt_code_task", {"folder": self.project, "task": "look"})
        self.assertIn("two", json.dumps(self.fake.asked()[1]["input"][-1]))  # It could read.
        self.assertFalse(os.path.exists(new))
        said, facts = self.answer(
            "chatgpt_code_task", {"folder": self.project, "task": "do it", "access": "edit"}
        )
        self.assertEqual((said, self.read(new)), ("Done.", b"new\n"))
        self.assertIn("Git diff", facts["note"])
        self.assertIn("new.txt", facts["diff_stat"])
        self.assertFalse(os.path.exists(outside))
        with open(os.path.join(self.home, "config.toml"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), settings)  # The folder was not marked as trusted.

    @unittest.skipIf(os.name == "nt", "Codex's Windows sandbox needs its own setup")
    def test_code_task_worktree_isolates_edits(self):
        self.client.refused(
            "chatgpt_code_task", {"folder": self.project, "task": "x", "worktree": True}
        )
        self.fake.answers = [[runs("echo iso > iso.txt")], [says("Isolated.")]]
        said, facts = self.answer(
            "chatgpt_code_task",
            {"folder": self.project, "task": "edit isolated", "access": "edit", "worktree": True},
        )
        self.assertEqual(said, "Isolated.")
        self.assertTrue(os.path.isdir(facts["worktree"]))
        self.assertEqual(self.read(os.path.join(facts["worktree"], "iso.txt")), b"iso\n")
        self.assertIn("iso.txt", facts["diff_stat"])
        self.assertFalse(os.path.exists(os.path.join(self.project, "iso.txt")))

    def test_a_worktree_stays_only_when_it_holds_something(self):
        kept = os.path.join(self.folder, "data", "worktrees")
        task = {"folder": self.project, "task": "x", "access": "edit", "worktree": True}
        self.fake.used = 100
        self.assertIn("used up", self.client.refused("chatgpt_code_task", task, 40))
        self.assertFalse(os.path.exists(kept))
        self.fake.used = 12
        client = self.start()  # The limit is remembered for a minute.
        self.fake.hold.clear()
        job = client.said("chatgpt_code_task", {**task, "wait_seconds": 0}, 40)
        same = client.said("chatgpt_code_task", {**task, "wait_seconds": 0}, 40)
        self.assertEqual(job["job_id"], same["job_id"])
        self.assertEqual(len(os.listdir(kept)), 1)
        self.fake.hold.set()
        _, facts = self.answer("chatgpt_code_task", task, client)
        self.assertNotIn("worktree", facts)
        self.assertIn("removed again", facts["note"])
        self.assertEqual(os.listdir(kept), [])
        listed = subprocess.run(
            ["git", "-C", self.project, "worktree", "list"], capture_output=True, text=True
        )
        self.assertEqual(len(listed.stdout.splitlines()), 1)

    def test_only_projects(self):
        home = os.path.expanduser("~")
        for folder in (home, os.path.dirname(home) or home, "relative", self.folder + "/gone"):
            self.client.refused("chatgpt_code_task", {"folder": folder, "task": "x"}, 40)
        asked = {"folder": self.folder, "task": "x", "access": "edit"}
        self.assertIn("Git", self.client.refused("chatgpt_code_task", asked, 40))
        self.assertEqual(self.fake.asked(), [])

    def test_code_task_opt_in_web_and_network(self):
        self.fake.answers = [[says("Offline.")], [says("Online.")]]
        self.answer("chatgpt_code_task", {"folder": self.project, "task": "check"})
        self.assertNotIn("web__run", self.reach(self.fake.asked()[0]))
        self.answer(
            "chatgpt_code_task",
            {"folder": self.project, "task": "research", "network": True, "web": True},
        )
        self.assertIn("web__run", self.reach(self.fake.asked()[1]))


def _end_codex(server):
    """Kill the Codex that the server started, as a crash would."""
    if os.name == "nt":
        script = f"Get-CimInstance Win32_Process -Filter 'ParentProcessId={server}' | % ProcessId"
        found = subprocess.run(["powershell", "-c", script], capture_output=True, text=True)
        for child in found.stdout.split():
            subprocess.run(["taskkill", "/T", "/F", "/PID", child], capture_output=True)
        return
    found = subprocess.run(["pgrep", "-P", str(server)], capture_output=True, text=True)
    for child in found.stdout.split():
        inner = subprocess.run(["pgrep", "-P", child], capture_output=True, text=True)
        subprocess.run(["kill", "-9", child, *inner.stdout.split()], capture_output=True)


if __name__ == "__main__":
    unittest.main()
