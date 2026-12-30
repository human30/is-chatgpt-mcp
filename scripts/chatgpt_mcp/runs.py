"""Model turns as jobs: each goes on by itself when a call times out, and is never sent twice."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import secrets
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Optional

from .codex import Codex, Connection, Measurement, RpcFailed
from .mcp_stdio import Call, ToolError
from .statusline import Activity

MAX_RUNNING = 4
KEEP_UNCLAIMED_S = 3600.0
KEEP_CONVERSATIONS = 20
_KEEP_RUNS = 50
_LIMIT_WORDS = ("usageLimitExceeded", "rateLimitReached")


def fingerprint(*parts: Any) -> str:
    """A stable hash of plain values and bytes."""
    digest = hashlib.sha256()
    for part in parts:
        raw = part if isinstance(part, bytes) else json.dumps(part, sort_keys=True).encode()
        digest.update(str(len(raw)).encode() + b":" + raw)
    return digest.hexdigest()


class Conversation:
    """A Codex thread that can be asked more than once while this server runs."""

    def __init__(self, connection: Connection, thread_id: str, model: str):
        self.id = f"talk-{secrets.token_hex(4)}"
        self.connection, self.thread_id, self.model = connection, thread_id, model
        self.busy = False
        self.included_only = False
        self.can_continue = False


class Run:
    def __init__(
        self,
        kind: str,
        key: str,
        talk: Conversation,
        images: int,
        keep: Callable[["Run"], None],
        about: dict[str, Any],
        measurement: Measurement,
        *,
        track_activity: bool = True,
    ):
        self.id = f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(8)}"
        self.kind, self.key, self.talk, self.about = kind, key, talk, about
        self.created = time.time()
        self.model = talk.model
        self.wanted_images = images
        self.turn_id = ""
        self.status = "running"
        self.reason = ""
        self.text = ""
        self.images: list[bytes] = []
        self.pages: list[str] = []
        self.changed: list[str] = []
        self.files: list[str] = []
        self.tokens: dict[str, int] = {}
        self.delivered = False
        self.finished_at = 0.0
        self.done = threading.Event()
        self._measurement = measurement
        self._activity = Activity(about.get("origin")) if track_activity else None
        self._messages: list[dict[str, str]] = []
        self._partial_chunks: list[str] = []
        self._partial_len = 0
        self._message_lock = threading.Lock()
        self._steer_lock = threading.Lock()
        if about.get("message"):
            self._message("user", about.pop("message"))
        self._finishing = threading.Lock()
        self.quota: dict[str, Any] = {"status": "pending"}
        self._keep = keep
        self._said: list[tuple[str, str]] = []
        self._trouble = ""
        self._stopping = False

    # -- events, always from the connection's one reader thread --

    def watch(self, method: str, params: dict[str, Any]) -> None:
        if self._finishing.locked():
            return
        if method == "closed":
            self._finish("failed", "Codex stopped in the middle of it.")
        elif method == "turn/started":
            self.turn_id = str((params.get("turn") or {}).get("id") or self.turn_id)
            if self._stopping and self.turn_id:
                threading.Thread(target=self.stop, daemon=True).start()
        elif method == "item/agentMessage/delta":
            delta = str(params.get("delta") or "")
            if delta:
                with self._message_lock:
                    if self._partial_len <= 24000:
                        self._partial_chunks.append(delta)
                        self._partial_len += len(delta)
        elif method == "item/completed":
            item = params.get("item")
            if isinstance(item, dict):
                self._item(item)
        elif method == "error" and not params.get("willRetry"):
            self._trouble = _why(params.get("error")) or self._trouble
        elif method == "model/rerouted":
            self.model = str(params.get("toModel") or self.model)
        elif method == "thread/tokenUsage/updated":
            total = (params.get("tokenUsage") or {}).get("last") or {}
            for name, label in (("inputTokens", "input"), ("outputTokens", "output")):
                if isinstance(total.get(name), int):
                    self.tokens[label] = self.tokens.get(label, 0) + total[name]
        elif method == "turn/completed":
            self._completed(params.get("turn") or {})

    def _item(self, item: dict[str, Any]) -> None:
        kind = item.get("type")
        if kind == "agentMessage" and item.get("text"):
            self._said.append((str(item.get("phase") or ""), str(item["text"])))
            self._message("assistant", str(item["text"]))
        elif kind == "exitedReviewMode" and item.get("review"):
            self._said.append(("final_answer", str(item["review"])))
            self._message("assistant", str(item["review"]))
        elif kind == "webSearch":
            action = item.get("action")
            url = action.get("url") if isinstance(action, dict) else None
            if url and url not in self.pages:
                self.pages.append(str(url))
        elif kind == "fileChange" and item.get("status") == "completed":
            for change in item.get("changes") or []:
                path = change.get("path") if isinstance(change, dict) else None
                if path and path not in self.changed:
                    self.changed.append(str(path))
        elif kind == "imageGeneration":
            self._picture(item)

    def _picture(self, item: dict[str, Any]) -> None:
        raw = b""
        try:
            raw = base64.b64decode(str(item.get("result") or ""), validate=True)
        except (binascii.Error, ValueError):
            pass
        if not raw and item.get("savedPath"):
            try:
                with open(str(item["savedPath"]), "rb") as handle:
                    raw = handle.read()
            except OSError:
                pass
        if raw:
            self.images.append(raw)
        elif item.get("failure"):
            self._trouble = "The ChatGPT plan's limit for images is used up."
        else:
            self._trouble = "ChatGPT made no picture."
        if self.wanted_images and len(self.images) >= self.wanted_images:
            # Everything is here. Ending now saves the model's closing words and extra pictures.
            threading.Thread(target=self.stop, daemon=True).start()

    def _message(self, role: str, value: str) -> None:
        # Public utterances only: no tool arguments, reasoning, system text or media bytes.
        with self._message_lock:
            if role == "assistant":
                self._partial_chunks.clear()
                self._partial_len = 0
            self._messages.append({"role": role, "text": value[:24000] + ("…" if len(value) > 24000 else "")})
            if len(self._messages) > 60:
                self._messages.pop(0)

    def messages(self) -> list[dict[str, str]]:
        with self._message_lock:
            items = self._messages.copy()
            if self._partial_chunks:
                partial = "".join(self._partial_chunks)
                items.append({
                    "role": "assistant",
                    "text": partial[:24000] + ("…" if len(partial) > 24000 else ""),
                })
            return items

    @property
    def can_stop(self) -> bool:
        return not self._stopping and not self.done.is_set() and not self._finishing.locked()

    @property
    def can_steer(self) -> bool:
        return (self.kind in ("ask", "code", "workspace") and bool(self.turn_id)
                and not self._stopping and not self._finishing.locked())

    def steer(self, instruction: str) -> None:
        if not instruction.strip() or len(instruction) > 4000:
            raise ToolError("Give a non-empty instruction up to 4000 characters.")
        with self._steer_lock:
            if not self.can_steer:
                raise ToolError("This job is not accepting instructions. No new turn was started.")
            try:
                self.talk.connection.request("turn/steer", {
                    "threadId": self.talk.thread_id,
                    "expectedTurnId": self.turn_id,
                    "input": [{"type": "text", "text": instruction}],
                }, timeout=10)
            except (RpcFailed, ToolError):
                raise ToolError("Codex did not confirm the instruction. Check before retrying.") from None
            self._message("steer", instruction)

    def stop(self) -> None:
        """Ask Codex to end the turn. What it already made is kept."""
        self._stopping = True
        if self.turn_id:
            try:
                self.talk.connection.request(
                    "turn/interrupt", {"threadId": self.talk.thread_id, "turnId": self.turn_id}, 15
                )
            except (RpcFailed, ToolError):
                pass  # It ended by itself in the meantime.
        elif self.kind == "workspace":
            # Dedicated writer has no turn_id yet (startup or timed-out turn/start): close it.
            self._finish("stopped", "It was stopped on request.")

    def _completed(self, turn: dict[str, Any]) -> None:
        for item in turn.get("items") or []:
            if isinstance(item, dict) and item.get("type") == "agentMessage" and not self._said:
                self._item(item)
        final = [text for phase, text in self._said if phase != "commentary"]
        self.text = (final or [text for _, text in self._said] or [""])[-1].strip()
        status = turn.get("status")
        if self.images:
            self._finish("completed", "")
        elif status == "completed" and not self.wanted_images:
            self._finish("completed", "")
        elif status == "interrupted" and self._stopping:
            self._finish("stopped", "It was stopped on request.")
        else:
            why = _why(turn.get("error")) or self._trouble
            if not why and self.wanted_images:
                why = "ChatGPT finished without making a picture."
            self._finish("failed", why or "Codex gave no reason.")

    def _finish(self, status: str, reason: str) -> None:
        if not self._finishing.acquire(blocking=False):
            return
        try:
            self._keep(self)  # Results reach the disk even when nobody waits any more.
        except (OSError, ToolError) as exc:
            reason = f"{reason} The result could not be saved: {exc}".strip()
        self.finished_at = time.time()
        # The reader delivering turn/completed must be free to receive the RPC reply.
        threading.Thread(target=self._measure, args=(status, reason), daemon=True).start()

    def _measure(self, status: str, reason: str) -> None:
        try:
            self.quota = self._measurement.finish(self.talk.connection)
        finally:
            # A persistent thread must be released before another CLI process can resume it.
            if self.kind == "workspace":
                try:
                    self.talk.connection.close()
                except Exception:
                    pass
            self.status, self.reason = status, reason
            if self._activity is not None:
                self._activity.close()
            self.talk.busy = False
            self.done.set()


def _why(error: Any) -> str:
    if not isinstance(error, dict):
        return str(error or "")[:600]
    info = error.get("codexErrorInfo")
    if any(word in json.dumps(info) for word in _LIMIT_WORDS):
        return "The ChatGPT plan's limit is used up. chatgpt_usage shows when it resets."
    parts = (error.get("message"), error.get("additionalDetails"))
    return " ".join(str(part) for part in parts if part)[:600]


class Runs:
    def __init__(self, codex: Codex):
        self.codex = codex
        self._runs: OrderedDict[str, Run] = OrderedDict()
        self._workspace_runs: OrderedDict[str, Run] = OrderedDict()
        self._talks: OrderedDict[str, Conversation] = OrderedDict()
        self._starting = 0
        self._workspace_starting = 0
        self._lock = threading.RLock()

    # -- conversations --

    def open(self, **options: Any) -> Conversation:
        connection = self.codex.connect()
        started = self.codex.start_thread(connection, **options)
        talk = Conversation(connection, started["thread"]["id"], str(started.get("model") or ""))
        with self._lock:
            self._talks[talk.id] = talk
            idle = [t for t in self._talks.values() if not t.busy and t is not talk]
            for old in idle[: max(0, len(self._talks) - KEEP_CONVERSATIONS)]:
                self.forget(old)
        return talk

    def has_talk(self, talk_id: Any) -> bool:
        with self._lock:
            return talk_id in self._talks

    def talk(self, talk_id: str) -> Conversation:
        with self._lock:
            talk = self._talks.get(talk_id)
        if talk is None or not talk.can_continue or talk.connection.closed.is_set():
            raise ToolError(
                f"The conversation {talk_id} is gone: they last only while this server runs. "
                "Start a new one and put what matters into the prompt."
            )
        return talk

    def forget(self, talk: Conversation) -> None:
        """Let Codex unload a thread that nobody will ask again."""
        with self._lock:
            self._talks.pop(talk.id, None)
        talk.connection.watch(talk.thread_id, None)

        def leave() -> None:
            try:
                talk.connection.request("thread/unsubscribe", {"threadId": talk.thread_id}, 15)
            except (RpcFailed, ToolError):
                pass

        threading.Thread(target=leave, daemon=True).start()

    # -- turns --

    def start(
        self,
        kind: str,
        key: str,
        open_talk: Callable[[], Conversation],
        method: str,
        params: dict[str, Any],
        *,
        images: int = 0,
        included_only: bool = False,
        continued: Optional[Conversation] = None,
        keep: Callable[[Run], None] = lambda run: None,
        **about: Any,
    ) -> Run:
        """Start one turn, or hand back the same request that is running or was never fetched."""
        is_workspace = kind == "workspace"
        with self._lock:
            if not is_workspace:
                existing = self.unclaimed(key)
                if existing:
                    return existing
            bucket = self._workspace_runs if is_workspace else self._runs
            starting = self._workspace_starting if is_workspace else self._starting
            running = sum(1 for run in bucket.values() if run.status == "running")
            if running + starting >= MAX_RUNNING:
                if is_workspace:
                    raise ToolError(
                        f"{MAX_RUNNING} personal workspace turns are already running. "
                        "Wait for one to finish."
                    )
                raise ToolError(
                    f"{MAX_RUNNING} ChatGPT jobs are already going. Wait for one to finish; "
                    "chatgpt_job_status lists them."
                )
            if continued and continued.busy:
                raise ToolError("That conversation is still answering. Wait for it to finish.")
            if is_workspace:
                self._workspace_starting += 1
            else:
                self._starting += 1
            if continued:
                continued.busy = True
        measurement: Optional[Measurement] = None
        talk: Optional[Conversation] = None
        try:
            # Never hold self._lock across subprocess spawns or network RPCs.
            measurement = Measurement(self.codex, included_only)
            talk = continued or open_talk()
        except Exception:
            if measurement is not None:
                measurement.cancel()
            with self._lock:
                if is_workspace:
                    self._workspace_starting -= 1
                else:
                    self._starting -= 1
                if continued:
                    continued.busy = False
            raise
        with self._lock:
            if is_workspace:
                self._workspace_starting -= 1
            else:
                self._starting -= 1
            run = Run(
                kind, key, talk, images, keep, about, measurement,
                track_activity=not is_workspace,
            )
            talk.can_continue = kind == "ask"
            talk.included_only = included_only
            talk.busy = True
            bucket[run.id] = run
            while len(bucket) > _KEEP_RUNS:
                oldest = next((r.id for r in bucket.values() if r.done.is_set()), None)
                if oldest is None:
                    break
                bucket.pop(oldest)
        talk.connection.watch(talk.thread_id, run.watch)
        try:
            answer = talk.connection.request(method, {"threadId": talk.thread_id, **params}, 60)
        except RpcFailed as exc:
            run._finish("failed", str(exc))
        except ToolError as exc:
            # A slow answer doesn't mean that no turn started, so its events decide.
            if talk.connection.closed.is_set():
                run._finish("failed", str(exc))
        else:
            run.turn_id = run.turn_id or str((answer.get("turn") or {}).get("id") or "")
            if run._stopping and run.turn_id:
                threading.Thread(target=run.stop, daemon=True).start()
        return run

    def unclaimed(self, key: str) -> Optional[Run]:
        with self._lock:
            for run in reversed(self._runs.values()):
                if run.key != key or run.delivered:
                    continue
                fresh = time.time() - run.finished_at < KEEP_UNCLAIMED_S
                if run.status == "running" or fresh:
                    return run
        return None

    def find(self, run_id: str) -> Optional[Run]:
        with self._lock:
            return self._runs.get(run_id) or self._workspace_runs.get(run_id)

    def snapshot(self) -> list[Run]:
        with self._lock:
            return list(self._runs.values())

    def workspace_snapshot(self) -> list[Run]:
        with self._lock:
            legacy = [r for r in self._runs.values() if r.kind == "workspace"]
            return legacy + list(self._workspace_runs.values())

    def all_snapshot(self) -> list[Run]:
        with self._lock:
            return list(self._runs.values()) + list(self._workspace_runs.values())

    def recent(self) -> list[Run]:
        with self._lock:
            return list(reversed(self._runs.values()))[:10]

    @staticmethod
    def wait(run: Run, seconds: float, call: Call) -> None:
        """Wait up to ``seconds``. When the client gives up, the turn goes on by itself."""
        deadline = time.monotonic() + seconds
        call.stage = f"ChatGPT is working on {run.kind}"
        while not run.done.is_set():
            left = deadline - time.monotonic()
            if left <= 0:
                return
            call.sleep(min(0.1, left))
