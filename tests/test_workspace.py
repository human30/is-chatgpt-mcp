"""The official CLI and the workspace must see the same real, account-local threads."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from case import CodexCase
from fake_chatgpt import find_codex, patches, says
from stdio_client import ROOT

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp.mcp_stdio import Call, Cancelled, ToolError, check_arguments
from chatgpt_mcp.runs import Conversation, Run, Runs
from chatgpt_mcp.tools import Toolbox, build


class WorkspaceUnitTest(unittest.TestCase):
    def setUp(self):
        accounts = Mock()
        accounts.settings.workspace = True
        self.owner = SimpleNamespace(name="default", codex=Mock(), runs=Runs(Mock()))
        other = SimpleNamespace(name="other", codex=Mock(), runs=Runs(Mock()))
        for owner in (self.owner, other):
            owner.codex.ask.return_value = {"data": []}
        accounts.names.return_value = ["default", "other"]
        accounts.opened.return_value = [self.owner, other]
        accounts.get.side_effect = {"default": self.owner, "other": other}.__getitem__
        self.box = Toolbox(accounts)
        self.tool = next(tool for tool in build(self.box) if tool.name == "chatgpt_workspace")
        self.tid = str(uuid4())
        self.job = self.add_run("workspace")
        self.job.about.update(workspace_thread={"id": self.tid}, first_turn=True)

    def add_run(self, kind):
        talk = Conversation(Mock(), self.tid, "test")
        with patch("chatgpt_mcp.runs.Activity"):
            job = Run(kind, "key", talk, 0, Mock(), {}, Mock())
        job.turn_id = str(uuid4())
        self.owner.runs._runs[job.id] = job
        return job

    def test_personal_status_is_read_only_even_on_cancellation(self):
        args = dict(job_id=self.job.id, monitor_only=True, wait_seconds=0)
        self.assertEqual(self.box.job_status(args, Call()), {"job_id": self.job.id, "status": "running"})
        cancelled = Call()
        cancelled.cancelled.set()
        with self.assertRaises(Cancelled):
            self.box.job_status(dict(args, wait_seconds=1), cancelled)
        for extra in ({"monitor_only": False}, {"steer": "change it"}, {"stop": True}):
            with self.subTest(extra=extra), self.assertRaises(ToolError):
                self.box.job_status({**args, **extra}, Call())
        self.job.talk.connection.request.assert_not_called()
        self.assertTrue(self.job.can_steer)
        self.assertFalse(self.job.delivered)

    def test_recent_jobs_limit_applies_after_excluding_personal_runs(self):
        delegated = [self.add_run("ask") for _ in range(11)]
        for i, job in enumerate(delegated):
            job.created = i
        for _ in range(10):
            self.add_run("workspace")
        jobs = self.box.job_status({}, Call())
        self.assertIsInstance(jobs, dict)
        self.assertEqual([row["job_id"] for row in jobs["recent_jobs"]],
                         [job.id for job in delegated[:0:-1]])

    def test_read_pairs_visible_messages_with_turn_ids(self):
        args = dict(action="read", thread_id=self.tid)
        self.job._message("user", "again")
        self.job.watch("item/agentMessage/delta", {"delta": "partial"})
        first = self.tool.handler(args, Call())
        self.assertEqual(first["message_turn_ids"], [self.job.turn_id] * 2)
        self.job.about["first_turn"] = False
        items = [{"type": "userMessage", "content": [{"type": "text", "text": "again"}]},
                 {"type": "reasoning"}, {"type": "agentMessage", "text": "ok"}]
        self.owner.codex.ask.return_value = {"data": [
            {"id": self.job.turn_id, "items": items}, {"id": "b", "items": items},
            {"id": "a", "items": items},
        ]}
        page = self.tool.handler(args, Call())
        self.assertEqual(page["message_turn_ids"], ["a", "a", "b", "b", self.job.turn_id, self.job.turn_id])
        self.assertEqual(page["messages"], [{"role": "user", "text": "again"},
                                           {"role": "assistant", "text": "ok"}] * 2 + first["messages"])
        older = self.tool.handler(dict(args, cursor="previous"), Call())
        self.assertEqual(older["message_turn_ids"], ["a", "a", "b", "b"])

    def test_thread_required(self):
        for action in ("read", "rename", "archive", "fork"):
            with self.subTest(action=action), self.assertRaisesRegex(ToolError, "thread_id"):
                self.tool.handler({"action": action}, Call())
        self.owner.codex.account.assert_not_called()

    def test_app_controls_current_personal_run_only(self):
        self.assertTrue(self.tool.app_only)
        base = dict(action="control", account="default", thread_id=self.tid, job_id=self.job.id)
        delegated = self.add_run("ask")
        for extra in ({}, {"stop": False}, {"steer": " "}, {"stop": True, "steer": "both"},
                      {"stop": True, "prompt": "new"}, {"stop": True, "account": "other"},
                      {"stop": True, "thread_id": str(uuid4())}, {"stop": True, "job_id": delegated.id},
                      {"stop": True, "job_id": self.job.id + " "}, {"stop": True, "action": "list"}):
            with self.subTest(extra=extra), self.assertRaises(ToolError):
                self.tool.handler({**base, **extra}, Call())
        for field in ("account", "thread_id", "job_id"):
            args = dict(base, stop=True)
            del args[field]
            with self.subTest(field=field), self.assertRaisesRegex(ToolError, field):
                self.tool.handler(args, Call())
        request = self.job.talk.connection.request
        request.assert_not_called()
        delegated.talk.connection.request.assert_not_called()
        args = check_arguments(self.tool.schema, dict(base, steer="shorter"))
        result = self.tool.handler(args, Call())
        self.assertEqual(result, {"job_id": self.job.id, "status": "running"})
        request.assert_called_once_with("turn/steer", {
            "threadId": self.tid, "expectedTurnId": self.job.turn_id,
            "input": [{"type": "text", "text": "shorter"}],
        }, timeout=10)
        stop = check_arguments(self.tool.schema, dict(base, stop=True))
        self.tool.handler(stop, Call())
        request.assert_called_with("turn/interrupt", {"threadId": self.tid, "turnId": self.job.turn_id}, 15)
        with self.assertRaises(ToolError):
            self.tool.handler(stop, Call())
        self.job.done.set()
        newer = self.add_run("workspace")
        with self.assertRaises(ToolError):
            self.tool.handler(stop, Call())
        newer.talk.connection.request.assert_not_called()
        self.assertEqual(request.call_count, 2)

    def test_stop_before_turn_id_and_read_null_text_and_budget(self):
        # Stop must work even before turn_id arrives (e.g. startup or turn/start timeout).
        early = self.add_run("workspace")
        early.turn_id = ""
        early.about.update(workspace_thread={"id": self.tid}, first_turn=True)
        self.owner.runs._runs.pop(self.job.id, None)
        base = dict(action="control", account="default", thread_id=self.tid, job_id=early.id)
        with self.assertRaises(ToolError):
            self.tool.handler({**base, "steer": "too early"}, Call())
        stopped = self.tool.handler({**base, "stop": True}, Call())
        self.assertEqual(stopped["job_id"], early.id)
        self.assertTrue(early.done.wait(5))
        self.assertEqual(early.status, "stopped")
        early.talk.connection.close.assert_called()
        # Null text parts and oversized pages must not crash or exceed read budget.
        self.owner.runs._runs.clear()
        self.owner.codex.ask.side_effect = [
            {"data": [{"id": self.tid}]},
            {"thread": {"id": self.tid}},
            {"data": [
                {"id": f"t{i}", "items": [
                    {"type": "userMessage", "content": [{"type": "text", "text": None}, {"type": "text", "text": "x" * 20000}]},
                    {"type": "agentMessage", "text": "y" * 20000},
                ]}
                for i in range(5)
            ]},
        ]
        page = self.tool.handler({"action": "read", "thread_id": self.tid}, Call())
        self.assertTrue(page.get("truncated"))
        self.assertLessEqual(sum(len(m["text"]) for m in page["messages"]), 96000)

    def test_delta_buffering_head_truncation(self):
        self.job.watch("item/agentMessage/delta", {"delta": "A" * 15000})
        self.job.watch("item/agentMessage/delta", {"delta": "B" * 15000})
        text = self.job.messages()[-1]["text"]
        self.assertEqual(len(text), 24001)
        self.assertTrue(text.startswith("A" * 15000 + "B" * 9000))
        self.assertTrue(text.endswith("…"))


@unittest.skipUnless(shutil.which("node"), "needs Node for the monitor script")
class WorkspaceMonitorTest(unittest.TestCase):
    def check_script(self, signature, test):
        # Exercise the actual view handler with a fake host, without a browser or CLI.
        html = (Path(ROOT) / "scripts/chatgpt_mcp/monitor.html").read_text(encoding="utf-8")
        start = html.index(signature)
        handler = html[start:html.index("\n}", start) + 2]
        script = "'use strict'; const assert = require('node:assert/strict');\n" + handler + test
        subprocess.run(["node", "-"], input=script, encoding="utf-8", check=True)

    def test_controls_route_by_view(self):
        self.check_script("async function control(", """
            const connected = true, account = 'other', busyJobs = new Set(), requests = [];
            const draft = {mode:'steer',body:'shorter'}, jobControls = () => ({job_id:'run',can_steer:true});
            const armedJob = 'run', disarm = () => {}, notify = disarm, renderView = disarm;
            const refresh = disarm, clearSent = disarm;
            const call = (name,args) => { requests.push([name,args]); return {job_id:'run',status:'running'}; };
            const workspace = (action,args) => call('chatgpt_workspace',{action,...args});
            let view = {type:'thread',id:'tid'};
            (async () => {
              await control(false); await control(true);
              view = {type:'job',job:{}};
              await control(false); await control(true);
              const personal = {action:'control',account,thread_id:'tid',job_id:'run'};
              const delegated = {job_id:'run',wait_seconds:0,monitor_only:true};
              assert.deepEqual(requests, [
                ['chatgpt_workspace',{...personal,steer:'shorter'}], ['chatgpt_workspace',{...personal,stop:true}],
                ['chatgpt_job_status',{...delegated,steer:'shorter'}], ['chatgpt_job_status',{...delegated,stop:true}]
              ]);
            })();
        """)

    def test_sliding_page_preserves_repeated_turns(self):
        self.check_script("function readSelected(", """
            const account = 'default', view = {type:'thread',id:'tid',recent:[],history:[]};
            const roles = {user:true,assistant:true}, $ = () => ({}), isRunning = () => false;
            const text = () => {}, renderMessages = text, renderView = text;
            const load = (lane,force,request,apply) => apply(request());
            let data;
            const workspace = () => data;
            function page(start, end, cursor, older=false, partial=false) {
              data = {messages:[],message_turn_ids:[],previous_cursor:cursor};
              for (let i=start; i<=end; i++) {
                data.messages.push({role:'user',text:'again'},
                  {role:'assistant',text:partial && i===end ? 'partial' : String(i)});
                data.message_turn_ids.push('turn'+i,'turn'+i);
              }
              readSelected(true,older);
            }
            page(17,32,'older');
            page(2,16,'oldest',true);
            page(18,33,'new',false,true);
            page(18,33,'new');
            assert.equal(view.cursor,'oldest');
            assert.equal(view.history.length + view.recent.length, 64);
            page(1,2,null,true); // overlapping boundary
            page(19,34,'next');
            const shown = view.history.concat(view.recent);
            assert.deepEqual(shown.map(m=>m.text), Array.from({length:34},(_,i)=>['again',String(i+1)]).flat());
            assert.equal(view.cursor,null);
        """)

    def test_theme_applies_host_style_variables_and_inline_resize(self):
        self.check_script("function theme(", """
            const props = {}, sent = [], appEl = {style:{}};
            const document = {
              documentElement: {style: {colorScheme:'', setProperty(k,v){ props[k]=v; }}},
              getElementById: () => appEl,
            };
            const send = m => sent.push(m);
            theme({
              theme: 'dark',
              styles: {variables: {'--color-background-primary': '#111', '--font-sans': 'Inter', 'bad': 'no'}},
              containerDimensions: {maxHeight: 520},
            });
            assert.equal(document.documentElement.style.colorScheme, 'dark');
            assert.equal(props['--color-background-primary'], '#111');
            assert.equal(props['--font-sans'], 'Inter');
            assert.equal('bad' in props, false);
            assert.equal(appEl.style.height, '520px');
            assert.deepEqual(sent, [{method:'ui/notifications/size-changed', params:{height:520}}]);
        """)

    def test_job_controls_uses_detail_can_steer_without_workspace_id(self):
        self.check_script("function jobControls(", """
            let running = () => true;
            let view = {type:'thread', detail:{job_id:'ws-1', can_steer:false, can_stop:true}};
            assert.deepEqual(jobControls(), {job_id:'ws-1', can_steer:false, can_stop:true});
            view.detail.can_steer = true;
            assert.deepEqual(jobControls(), {job_id:'ws-1', can_steer:true, can_stop:true});
        """)


class WorkspaceTest(CodexCase):
    def setUp(self):
        super().setUp()
        self.gui = self.start(CHATGPT_MCP_WORKSPACE="1")

    def workspace(self, action, **args):
        return self.gui.said("chatgpt_workspace", {"action": action, **args}, 45)

    def finish(self, job):
        result = self.gui.said("chatgpt_job_status", {
            "job_id": job["job_id"], "monitor_only": True, "wait_seconds": 30,
        }, 45)
        self.assertEqual(result["status"], "completed")

    def cli(self, prompt, thread=None):
        # A different OS process, not a mocked app-server method. Give it only the fake home.
        keep = ("PATH", "HOME", "USERPROFILE", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "LANG")
        env = {k: os.environ[k] for k in keep if k in os.environ}
        env["CODEX_HOME"] = self.home
        command = [find_codex(), "exec"]
        if thread:
            command.append("resume")
        command += ["--skip-git-repo-check", "--json"]
        if thread:
            command.append(thread)
        cli = subprocess.run([*command, prompt], stdin=subprocess.DEVNULL, capture_output=True,
                             cwd=self.folder, env=env, timeout=40)
        self.assertEqual(cli.returncode, 0)
        return next(json.loads(line)["thread_id"] for line in cli.stdout.splitlines()
                    if json.loads(line).get("type") == "thread.started")

    def test_private_by_default(self):
        self.assertFalse(self.client.said("chatgpt_workspace", {"action": "list"})["enabled"])
        self.client.refused("chatgpt_workspace", {"action": "send", "prompt": "oops"})
        self.assertFalse(self.fake.asked())

    def test_workspace_never_writes_project_files(self):
        target = os.path.join(self.folder, "no.txt")
        self.fake.answers = [[patches(target)], [says("ok")], [patches(target)], [says("again")]]
        job = self.workspace("send", prompt="one", request_id=str(uuid4()))
        self.finish(job)
        self.finish(self.workspace("send", prompt="two", thread_id=job["thread_id"], request_id=str(uuid4())))
        self.assertFalse(os.path.exists(target))

    def test_manage_and_fork(self):
        first = self.workspace("send", prompt="Main thread", request_id=str(uuid4()))
        self.finish(first)
        tid = first["thread_id"]
        self.workspace("rename", thread_id=tid, title="my label")
        self.assertEqual(self.workspace("list")["threads"][0]["title"], "my label")
        branch = self.workspace("fork", thread_id=tid)["thread_id"]
        self.assertNotEqual(branch, tid)
        row = self.workspace("read", thread_id=branch)
        self.assertEqual(row["parent_id"], tid)
        self.assertEqual(row["messages"][0]["text"], "Main thread")
        self.workspace("archive", thread_id=branch)
        self.assertEqual([t["id"] for t in self.workspace("list")["threads"]], [tid])
        self.gui.refused("chatgpt_workspace", {"action": "read", "thread_id": branch})

    def test_active_and_delegated_are_distinct(self):
        self.fake.hold.clear()
        request = dict(prompt="Personal", request_id=str(uuid4()))
        job = self.workspace("send", **request)
        self.assertEqual(self.workspace("send", **request), job)
        detail = self.workspace("read", thread_id=job["thread_id"])
        self.assertEqual(detail["status"], "running")
        self.assertEqual(detail["messages"], [{"role": "user", "text": "Personal"}])
        self.assertFalse(detail["can_send"])
        self.assertFalse(self.gui.said("chatgpt_monitor")["jobs"])
        self.gui.refused("chatgpt_monitor", {"job_id": job["job_id"]})
        self.gui.refused("chatgpt_workspace", {"action": "send", "thread_id": job["thread_id"],
                         "request_id": str(uuid4()), "prompt": "collision"})
        self.fake.hold.set()
        self.finish(job)
        self.answer("chatgpt_ask", {"prompt": "Other"}, self.gui)
        self.assertEqual(len(self.workspace("list")["threads"]), 1)

    def test_import_cli_thread_and_preserve_followups(self):
        tid = self.cli("From terminal")
        row = next(item for item in self.workspace("list")["threads"] if item["id"] == tid)
        self.assertIn("From terminal", row["preview"])
        job = self.workspace("send", thread_id=tid, prompt="From GUI", request_id=str(uuid4()))
        self.finish(job)
        self.assertEqual(self.cli("Back at terminal", tid), tid)
        self.assertIn("From GUI", json.dumps(self.fake.asked()[-1]))
        messages = self.workspace("read", thread_id=tid)["messages"]
        self.assertEqual([m["text"] for m in messages if m["role"] == "user"],
                         ["From terminal", "From GUI", "Back at terminal"])

    def test_rejected_turn_is_reported(self):
        self.fake.answers = [429]
        result = self.workspace("send", prompt="Test failure", request_id=str(uuid4()))
        job = self.gui.said("chatgpt_job_status", {
            "job_id": result["job_id"], "monitor_only": True, "wait_seconds": 30,
        }, 45)
        self.assertEqual(job["status"], "failed")
        data = self.workspace("read", thread_id=result["thread_id"])
        self.assertTrue(any(m["role"] == "error" for m in data["messages"]))

    def test_cli_roundtrip(self):
        self.fake.answers = [[says("First answer")], [says("CLI answer")], [says("After CLI")]]
        args = dict(prompt="From Workspace", request_id=str(uuid4()), service_tier="fast")
        first = self.workspace("send", **args)
        self.finish(first)
        self.assertEqual(self.workspace("send", **args), first)
        self.assertFalse(self.reach(self.fake.asked()[0]) & {"exec_command", "view_image", "web__run"})
        self.assertEqual(self.fake.asked()[0]["service_tier"], "priority")
        thread = first["thread_id"]
        listing = self.workspace("list")
        self.assertEqual(listing["threads"][0]["id"], thread)
        self.assertNotIn("First answer", str(listing))

        self.assertEqual(self.cli("From CLI", thread), thread)
        self.assertIn("From Workspace", json.dumps(self.fake.asked()[1]))
        self.gui = self.start(CHATGPT_MCP_WORKSPACE="1")
        result = self.workspace("read", thread_id=thread)
        self.assertEqual([m["text"] for m in result["messages"]],
                         ["From Workspace", "First answer", "From CLI", "CLI answer"])
        follow = self.workspace("send", thread_id=thread, prompt="Continue", request_id=str(uuid4()))
        self.assertEqual(follow["thread_id"], thread)
        self.finish(follow)
        self.assertIn("CLI answer", json.dumps(self.fake.asked()[2]))
        self.assertFalse(self.reach(self.fake.asked()[2]) & {"exec_command", "web__run", "view_image"})
        self.assertEqual(self.workspace("read", thread_id=thread)["messages"][-1]["text"], "After CLI")

    def test_workspace_web_followup_and_credits_and_request_id_mismatch(self):
        self.fake.answers = [[says("Turn 1")], [says("Turn 2")]]
        req = str(uuid4())
        first = self.workspace("send", prompt="Search first", web=True, request_id=req)
        self.finish(first)
        self.assertIn("web__run", self.reach(self.fake.asked()[0]))
        self.gui.refused("chatgpt_workspace", {"action": "send", "prompt": "Different", "request_id": req})
        second = self.workspace(
            "send", thread_id=first["thread_id"], prompt="Search again", web=True, request_id=str(uuid4())
        )
        self.finish(second)
        self.assertIn("web__run", self.reach(self.fake.asked()[1]))
        # Workspace respects CHATGPT_MCP_ALLOW_CREDITS=on when included quota is exhausted.
        self.fake.used = 100
        credits_gui = self.start(CHATGPT_MCP_WORKSPACE="1", CHATGPT_MCP_ALLOW_CREDITS="on")
        allowed = credits_gui.said(
            "chatgpt_workspace",
            {"action": "send", "prompt": "On credits", "request_id": str(uuid4())},
            45,
        )
        self.assertTrue(allowed["job_id"])
        done = credits_gui.said(
            "chatgpt_job_status",
            {"job_id": allowed["job_id"], "monitor_only": True, "wait_seconds": 30},
            45,
        )
        self.assertEqual(done["status"], "completed")

    @unittest.skipUnless(os.name == "posix", "uses POSIX advisory locks")
    def test_workspace_does_not_pollute_statusline_activity(self):
        home = Path(self.folder) / "ws-home"
        folder = home / ".gemini/antigravity-cli/chatgpt-jobs"
        folder.mkdir(parents=True, mode=0o700)
        gui = self.start(CHATGPT_MCP_WORKSPACE="1", HOME=str(home))
        self.fake.hold.clear()
        job = gui.said("chatgpt_workspace", {"action": "send", "prompt": "Quiet", "request_id": str(uuid4())}, 45)
        self.assertEqual(list(folder.glob("job-*")), [])
        self.fake.hold.set()
        gui.said("chatgpt_job_status", {"job_id": job["job_id"], "monitor_only": True, "wait_seconds": 30}, 45)
