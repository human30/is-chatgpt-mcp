"""Personal threads live in Codex, not the ephemeral delegated-job registry.

Use the official app-server RPCs only. One short-lived writer owns a thread during a
turn. Releasing it on completion lets a separate CLI process pick up exactly that UUID.
"""
from __future__ import annotations

import threading
from contextlib import closing
from collections import OrderedDict
from uuid import UUID

from . import codex
from .accounts import DEFAULT
from .mcp_stdio import ToolError
from .runs import Conversation, fingerprint


def _id(value):
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise ToolError("A valid UUID is required.") from None


def _row(thread, run=None):
    active = bool(run or (thread.get("status") or {}).get("type") == "active")
    preview = (thread.get("preview") or "")[:160]
    return {
        "id": thread["id"], "title": thread.get("name") or preview[:70] or "New chat",
        "preview": preview, "updated_at": thread.get("updatedAt"),
        "parent_id": thread.get("forkedFromId") or thread.get("parentThreadId"),
        "job_id": run.id if run else None, "status": "running" if active else "idle",
        "can_send": not active and thread.get("canAcceptDirectInput") is not False,
    }


def _visible(turn):
    for item in turn.get("items") or []:
        if item.get("type") == "userMessage":
            parts = []
            for part in item.get("content") or []:
                if part.get("type") == "text":
                    parts.append(part.get("text", ""))
                elif part.get("type") in ("image", "localImage"):
                    parts.append("[Image]")
            if parts:
                yield {"role": "user", "text": "\n".join(parts)}
        elif item.get("type") == "agentMessage" and item.get("text"):
            yield {"role": "assistant", "text": item["text"]}
    if turn.get("status") == "failed":
        yield {"role": "error", "text": "응답 실패 · 계정 한도와 연결 상태를 확인하세요."}
    elif turn.get("status") == "interrupted":
        yield {"role": "error", "text": "응답이 중단되었습니다."}


class Workspace:
    def __init__(self, box, base, rules, web_rules, tier):
        self.box, self.base, self.rules = box, base, rules
        self.web_rules, self.tier = web_rules, tier
        self.lock = threading.Lock()
        self.receipts = OrderedDict()
        self.parents = {}

    def close(self):
        for account in self.box.accounts.opened():
            for job in self._active(account).values():
                job.talk.connection.close()

    @staticmethod
    def _active(account):
        return {job.talk.thread_id: job for job in account.runs.snapshot()
                if job.kind == "workspace" and not job.done.is_set()}

    @staticmethod
    def _page(account, **options):
        # Enforce account membership even on direct-ID actions, never accept a path.
        return account.codex.ask("thread/list", {
            "currentAccountOnly": True, "archived": False, "limit": 40,
            "modelProviders": [codex.PROVIDER], "sourceKinds": ["cli", "vscode", "appServer", "exec"],
            **options,
        })

    def _lookup(self, account, tid):
        result = self._page(account, includedThreadIds=[tid])
        for thread in result["data"]:
            if thread["id"] == tid and not thread.get("ephemeral"):
                return thread
        raise ToolError("No such unarchived thread for this local account.")

    def handle(self, args, call):
        action = args["action"]
        if not self.box.settings.workspace:
            if action == "list":
                return {"enabled": False, "accounts": [], "threads": [], "next_cursor": None}
            raise ToolError("Personal CLI history is not enabled for this server.")
        if action not in ("list", "send") and not args.get("thread_id"):
            raise ToolError(f"thread_id is required for {action}.")
        if action == "control":
            if not args.get("account") or not args.get("job_id"):
                raise ToolError("Control requires account, thread_id and job_id.")
            operation = "stop" if args.get("stop") is True else "steer"
            if set(args) != {"action", "account", "thread_id", "job_id", operation}:
                raise ToolError("Control accepts only stop: true or a steer instruction, not both.")
        elif {"job_id", "steer", "stop"}.intersection(args):
            raise ToolError("job_id, steer and stop are only valid for control.")
        names = self.box.accounts.names()
        alias = args.get("account", DEFAULT)
        if alias not in names:
            raise ToolError("Select a registered account.")
        account = self.box.accounts.get(alias)
        account.codex.account()
        if action == "list":
            page = self._page(account, cursor=args.get("cursor"), searchTerm=args.get("search") or None)
            active = self._active(account)
            rows = [_row(th, active.get(th["id"])) for th in page["data"] if not th.get("ephemeral")]
            for row in rows:
                row["parent_id"] = row["parent_id"] or self.parents.get((alias, row["id"]))
            # The first turn may still be waiting for Codex to publish its history to disk.
            if not args.get("cursor") and not args.get("search"):
                seen = {row["id"] for row in rows}
                for key, run in active.items():
                    if key not in seen:
                        rows.insert(0, _row(run.about["workspace_thread"], run))
            return {"enabled": True, "accounts": names, "account": alias,
                    "threads": rows, "next_cursor": page.get("nextCursor")}
        tid = _id(args["thread_id"]) if "thread_id" in args else None
        if action == "read":
            return self._read(account, tid, args.get("cursor"))
        with self.lock:
            call.check()
            if action == "send":
                return self._send(account, tid, args)
            if action == "control":
                run = self._active(account).get(tid)
                if not run or run.id != args["job_id"] or not run.can_steer:
                    raise ToolError("This job is not the current controllable turn for this thread.")
                if args.get("stop"):
                    run.stop()
                else:
                    run.steer(args["steer"])
                return {"job_id": run.id, "status": run.status}
            if tid in self._active(account) or not _row(self._lookup(account, tid))["can_send"]:
                raise ToolError("Wait for this thread to finish first.")
            if action == "rename":
                title = args.get("title", "").strip()
                if not 1 <= len(title) <= 120:
                    raise ToolError("Choose a title of 1 to 120 characters.")
                account.codex.ask("thread/name/set", {"threadId": tid, "name": title})
            elif action == "archive":
                account.codex.ask("thread/archive", {"threadId": tid})
            elif action == "fork":
                with closing(self._writer(account)) as writer:
                    writer.account()
                    fork = writer.ask("thread/fork", dict(self._options(writer, False),
                                      threadId=tid, ephemeral=False, excludeTurns=True,
                                      deferGoalContinuation=True))
                    self.parents[alias, fork["thread"]["id"]] = tid
                    tid = fork["thread"]["id"]
            return {"thread_id": tid}

    def _read(self, account, tid, cursor):
        run = self._active(account).get(tid)
        if run:
            thread = run.about["workspace_thread"]
        else:
            self._lookup(account, tid)
            thread = account.codex.ask("thread/read", {"threadId": tid, "includeTurns": False})["thread"]
            if thread.get("forkedFromId"):
                self.parents[account.name, tid] = thread["forkedFromId"]
        page = {"data": []}
        if not run or not run.about["first_turn"]:
            page = account.codex.ask("thread/turns/list", {
                "threadId": tid, "itemsView": "full", "limit": 16, "deferImages": True,
                "sortDirection": "desc", "cursor": cursor,
            })
        messages, turn_ids = [], []
        for turn in reversed(page["data"]):
            if not run or turn["id"] != run.turn_id:
                for message in _visible(turn):
                    messages.append(message)
                    turn_ids.append(turn["id"])
        if run and not cursor:
            live = run.messages()
            messages.extend(live)
            turn_ids.extend([run.turn_id or run.id] * len(live))
        return {**_row(thread, run), "messages": messages, "message_turn_ids": turn_ids,
                "previous_cursor": page.get("nextCursor")}

    def _options(self, writer, web):
        config = writer.locked()
        if web:
            config["web_search"] = "live"
        return dict(cwd=self.box.settings.empty_dir, sandbox="read-only", approvalPolicy="never",
                    modelProvider=codex.PROVIDER, config=config, baseInstructions=self.base,
                    developerInstructions=self.rules + ("\n" + self.web_rules if web else ""))

    def _writer(self, account):
        return codex.Codex(self.box.settings, account.name, account.codex.home)

    def _send(self, account, tid, args):
        request = _id(args.get("request_id"))
        key = fingerprint("workspace", account.name, request)
        if key in self.receipts:
            return self.receipts[key]
        prompt = args.get("prompt", "").strip()
        if not prompt:
            raise ToolError("Type a message.")
        if tid and (tid in self._active(account) or not _row(self._lookup(account, tid))["can_send"]):
            raise ToolError("This thread is busy. Finish the current turn first.")
        media, _ = self.box._media(args)
        model = self.box._model(account, args.get("model"), ("image",) if media else ())
        turn = {"input": [{"type": "text", "text": prompt}, *media], "environments": [],
                "model": model["model"], **self.box._effort(model, args.get("reasoning_effort"))}
        tier = self.tier(model, args)
        if tier:
            turn["serviceTierForTurn"] = tier

        metadata = {}

        def open_thread():
            writer = self._writer(account)
            try:
                writer.account()
                connection = writer.connect()
                web = bool(args.get("web"))
                options = self._options(writer, web)
                options["model"] = model["model"]
                if tid:
                    opened = writer.ask("thread/resume", dict(options, threadId=tid, excludeTurns=True))
                else:
                    opened = writer.start_thread(connection, **options, ephemeral=False,
                                                 environments=[])
                actual = opened["thread"]["id"]
                if tid and actual != tid:
                    raise ToolError("Codex did not restore the requested thread.")
                metadata.update(id=actual, preview=opened["thread"].get("preview") or prompt[:70],
                                name=opened["thread"].get("name"),
                                updatedAt=opened["thread"].get("updatedAt"),
                                forkedFromId=opened["thread"].get("forkedFromId"))
                return Conversation(connection, actual, model["model"])
            except Exception:
                writer.close()
                raise

        run = account.runs.start("workspace", key, open_thread, "turn/start", turn,
                                 included_only=True, message=prompt, requested_service_tier=tier,
                                 first_turn=not tid, workspace_thread=metadata)
        result = {"thread_id": run.talk.thread_id, "job_id": run.id}
        self.receipts[key] = result
        if len(self.receipts) > 256:
            self.receipts.popitem(last=False)
        return result
