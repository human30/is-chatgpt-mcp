"""Personal threads live in Codex, not the ephemeral delegated-job registry.

Use the official app-server RPCs only. One short-lived writer owns a thread during a
turn. Releasing it on completion lets a separate CLI process pick up exactly that UUID.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from contextlib import closing, contextmanager
from uuid import UUID

from . import codex
from .accounts import DEFAULT
from .mcp_stdio import ToolError
from .runs import Conversation, fingerprint

_MAX_READ_CHARS = 96_000
_MAX_MSG_CHARS = 24_000
_MAX_PARENTS = 1024


def _id(value):
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise ToolError("A valid UUID is required.") from None


def _row(thread, run=None, parent_id=None):
    active = bool(run or (thread.get("status") or {}).get("type") == "active")
    preview = (thread.get("preview") or "")[:160]
    return {
        "id": thread["id"], "title": thread.get("name") or preview[:70] or "New chat",
        "preview": preview, "updated_at": thread.get("updatedAt"),
        "parent_id": thread.get("forkedFromId") or thread.get("parentThreadId") or parent_id,
        "job_id": run.id if run else None, "status": "running" if active else "idle",
        "can_send": not active and thread.get("canAcceptDirectInput") is not False,
        "can_steer": bool(run and run.can_steer),
        "can_stop": bool(run and run.can_stop),
    }


def _clip(value):
    text = str(value or "")
    return text[:_MAX_MSG_CHARS] + ("…" if len(text) > _MAX_MSG_CHARS else "")


def _visible(turn):
    for item in turn.get("items") or []:
        if item.get("type") == "userMessage":
            parts = []
            for part in item.get("content") or []:
                if part.get("type") == "text":
                    parts.append(part.get("text") or "")
                elif part.get("type") in ("image", "localImage"):
                    parts.append("[Image]")
            if parts:
                yield {"role": "user", "text": _clip("\n".join(parts))}
        elif item.get("type") == "agentMessage" and item.get("text"):
            yield {"role": "assistant", "text": _clip(item["text"])}
    if turn.get("status") == "failed":
        yield {"role": "error", "text": "Turn failed. Check account limits and connection."}
    elif turn.get("status") == "interrupted":
        yield {"role": "error", "text": "Turn was interrupted."}


class Workspace:
    def __init__(self, box, base, rules, web_rules, tier):
        self.box, self.base, self.rules = box, base, rules
        self.web_rules, self.tier = web_rules, tier
        # Short in-memory lock only; never held across subprocess spawns or network RPCs.
        self.lock = threading.Lock()
        self.receipts = OrderedDict()
        self.parents = OrderedDict()
        self._busy_threads = set()
        self._pending_sends = {}

    def close(self):
        for account in self.box.accounts.opened():
            for job in self._active(account).values():
                job.talk.connection.close()

    @staticmethod
    def _active(account):
        return {job.talk.thread_id: job for job in account.runs.workspace_snapshot()
                if not job.done.is_set()}

    def _remember_parent(self, alias, tid, parent_id):
        if not parent_id:
            return
        with self.lock:
            self.parents[alias, tid] = parent_id
            self.parents.move_to_end((alias, tid))
            while len(self.parents) > _MAX_PARENTS:
                self.parents.popitem(last=False)

    def _forget_account(self, alias):
        with self.lock:
            for key in [k for k in self.parents if k[0] == alias]:
                self.parents.pop(key, None)

    @contextmanager
    def _reserve_thread(self, alias, tid):
        if not tid:
            yield
            return
        slot = (alias, tid)
        with self.lock:
            if slot in self._busy_threads:
                raise ToolError("Wait for this thread to finish first.")
            self._busy_threads.add(slot)
        try:
            yield
        finally:
            with self.lock:
                self._busy_threads.discard(slot)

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
        requested = (args.get("account") or DEFAULT).strip() or DEFAULT
        try:
            account = self.box.accounts.get(requested)
        except ToolError:
            raise ToolError("Select a registered account.") from None
        alias = account.name
        if action == "list":
            account.codex.account()
            page = self._page(account, cursor=args.get("cursor"), searchTerm=args.get("search") or None)
            active = self._active(account)
            with self.lock:
                parents = dict(self.parents)
            rows = [
                _row(th, active.get(th["id"]), parents.get((alias, th["id"])))
                for th in page["data"] if not th.get("ephemeral")
            ]
            # The first turn may still be waiting for Codex to publish its history to disk.
            if not args.get("cursor") and not args.get("search"):
                seen = {row["id"] for row in rows}
                for key, run in active.items():
                    if key not in seen:
                        rows.insert(0, _row(run.about["workspace_thread"], run, parents.get((alias, key))))
            return {"enabled": True, "accounts": names, "account": alias,
                    "threads": rows, "next_cursor": page.get("nextCursor")}
        tid = _id(args["thread_id"]) if "thread_id" in args else None
        if action == "read":
            account.codex.account()
            return self._read(account, tid, args.get("cursor"))
        call.check()
        if action == "control":
            # Never block stop/steer behind slow send/fork subprocess startups.
            run = self._active(account).get(tid)
            if not run or run.id != args["job_id"]:
                raise ToolError("This job is not the current controllable turn for this thread.")
            if args.get("stop"):
                if not run.can_stop:
                    raise ToolError("This job is not the current controllable turn for this thread.")
                run.stop()
            else:
                if not run.can_steer:
                    raise ToolError("This job is not the current controllable turn for this thread.")
                run.steer(args["steer"])
            return {"job_id": run.id, "status": run.status}
        account.codex.account()
        if action == "send":
            return self._send(account, tid, args, call)
        with self._reserve_thread(alias, tid):
            call.check()
            if tid in self._active(account) or not _row(self._lookup(account, tid))["can_send"]:
                raise ToolError("Wait for this thread to finish first.")
            if action == "rename":
                title = args.get("title", "").strip()
                if not 1 <= len(title) <= 120:
                    raise ToolError("Choose a title of 1 to 120 characters.")
                account.codex.ask("thread/name/set", {"threadId": tid, "name": title})
            elif action == "archive":
                account.codex.ask("thread/archive", {"threadId": tid})
                with self.lock:
                    self.parents.pop((alias, tid), None)
            elif action == "fork":
                with closing(self._writer(account)) as writer:
                    writer.account()
                    fork = writer.ask("thread/fork", dict(self._options(writer, False),
                                      threadId=tid, ephemeral=False, excludeTurns=True,
                                      deferGoalContinuation=True))
                    new_tid = fork["thread"]["id"]
                    self._remember_parent(alias, new_tid, tid)
                    tid = new_tid
            return {"thread_id": tid}

    def _read(self, account, tid, cursor):
        run = self._active(account).get(tid)
        if run:
            thread = run.about["workspace_thread"]
        else:
            self._lookup(account, tid)
            thread = account.codex.ask("thread/read", {"threadId": tid, "includeTurns": False})["thread"]
            if thread.get("forkedFromId"):
                self._remember_parent(account.name, tid, thread["forkedFromId"])
        page = {"data": []}
        if not run or not run.about["first_turn"]:
            page = account.codex.ask("thread/turns/list", {
                "threadId": tid, "itemsView": "full", "limit": 16, "deferImages": True,
                "sortDirection": "desc", "cursor": cursor,
            })
        pairs = []
        for turn in reversed(page["data"]):
            if run and (turn["id"] == run.turn_id
                        or (not run.turn_id and turn.get("status") == "inProgress")):
                continue
            for message in _visible(turn):
                pairs.append((message, turn["id"]))
        if run and not cursor:
            live_tid = run.turn_id or run.id
            for message in run.messages():
                pairs.append((message, live_tid))
        kept, remaining, truncated = [], _MAX_READ_CHARS, False
        for message, turn_id in reversed(pairs):
            size = len(message["text"])
            if kept and size > remaining:
                truncated = True
                break
            kept.append((message, turn_id))
            remaining -= size
        kept.reverse()
        with self.lock:
            parent_id = self.parents.get((account.name, tid))
        result = {
            **_row(thread, run, parent_id),
            "messages": [m for m, _ in kept],
            "message_turn_ids": [t for _, t in kept],
            "previous_cursor": page.get("nextCursor"),
        }
        if truncated:
            result["truncated"] = True
        return result

    def _options(self, writer, web):
        config = writer.locked()
        if web:
            config["web_search"] = "live"
        return dict(cwd=self.box.settings.empty_dir, sandbox="read-only", approvalPolicy="never",
                    modelProvider=codex.PROVIDER, config=config, baseInstructions=self.base,
                    developerInstructions=self.rules + ("\n" + self.web_rules if web else ""))

    def _writer(self, account):
        return codex.Codex(self.box.settings, account.name, account.codex.home)

    def _send(self, account, tid, args, call):
        request = _id(args.get("request_id"))
        prompt = args.get("prompt", "").strip()
        if not prompt:
            raise ToolError("Type a message.")
        key = fingerprint("workspace", account.name, request)
        digest = fingerprint(tid or "", prompt, args.get("images") or [], bool(args.get("web")),
                             args.get("model") or "", args.get("reasoning_effort") or "",
                             args.get("service_tier") or "")
        waiter = None
        while True:
            with self.lock:
                cached = self.receipts.get(key)
                if cached is not None:
                    saved_digest, saved_result = cached
                    if saved_digest != digest:
                        raise ToolError("This request_id was already used for a different message.")
                    return saved_result
                waiter = self._pending_sends.get(key)
                if waiter is None:
                    waiter = threading.Event()
                    self._pending_sends[key] = waiter
                    break
            while not waiter.wait(0.1):
                call.check()
        try:
            with self._reserve_thread(account.name, tid):
                call.check()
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
                                         included_only=False, message=prompt,
                                         requested_service_tier=tier,
                                         first_turn=not tid, workspace_thread=metadata)
                result = {"thread_id": run.talk.thread_id, "job_id": run.id}
                with self.lock:
                    self.receipts[key] = (digest, result)
                    if len(self.receipts) > 256:
                        self.receipts.popitem(last=False)
                return result
        finally:
            with self.lock:
                self._pending_sends.pop(key, None)
            waiter.set()
