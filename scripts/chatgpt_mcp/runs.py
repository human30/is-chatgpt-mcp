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
from concurrent.futures import Future
from concurrent.futures import wait as wait_for
from typing import Any, Callable, Optional, Union

from .codex import Codex, Connection, Measurement, RpcFailed
from .direct import Direct, Line
from .mcp_stdio import Call, ToolError

MAX_RUNNING = 4
KEEP_UNCLAIMED_S = 3600.0
KEEP_CONVERSATIONS = 20
_KEEP_RUNS = 50
_LIMIT_WORDS = ("usageLimitExceeded", "rateLimitReached")
_PHASES = {
    "reasoning": "thinking",
    "webSearch": "searching_web",
    "commandExecution": "running_command",
    "fileChange": "editing_files",
    "imageGeneration": "generating_image",
    "agentMessage": "responding",
    "enteredReviewMode": "reviewing",
    "exitedReviewMode": "responding",
}


Client = Union[Codex, Direct]


def fingerprint(*parts: Any) -> str:
    """A stable hash of plain values and bytes."""
    digest = hashlib.sha256()
    for part in parts:
        raw = part if isinstance(part, bytes) else json.dumps(part, sort_keys=True).encode()
        digest.update(str(len(raw)).encode() + b":" + raw)
    return digest.hexdigest()


class Conversation:
    """A thread that can be asked more than once while this server runs."""

    def __init__(self, client: Client, connection: Union[Connection, Line], started: Any):
        self.id = f"talk-{secrets.token_hex(4)}"
        self.client, self.connection = client, connection
        self.thread_id = started["thread"]["id"]
        self.model = str(started.get("model") or "")
        self.busy = False
        self.included_only = False


class Run:
    def __init__(
        self,
        kind: str,
        key: str,
        talk: Conversation,
        images: int,
        keep: Callable[["Run", str], None],
        about: dict[str, Any],
        measurement: Measurement,
        state: str = "",
        shape: Callable[[str], str] = lambda answer: answer,
    ):
        self.id = f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
        self.kind, self.key, self.talk, self.about = kind, key, talk, about
        self.state = state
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
        self.phase = "starting"
        self.steps = 0
        self.done = threading.Event()
        self._measurement = measurement
        self._steer_lock = threading.Lock()
        self._finishing = threading.Lock()
        self.quota: dict[str, Any] = {"status": "pending"}
        self._keep, self._shape = keep, shape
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
            self.phase = "thinking"
            if self._stopping and self.turn_id:
                threading.Thread(target=self.stop, daemon=True).start()
        elif method == "item/started":
            item = params.get("item")
            if isinstance(item, dict):
                phase = _PHASES.get(str(item.get("type") or ""))
                if phase:
                    self.phase = phase
                    self.steps += 1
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
        elif kind == "exitedReviewMode" and item.get("review"):
            self._said.append(("final_answer", str(item["review"])))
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

    @property
    def can_steer(self) -> bool:
        return (
            self.kind in ("ask", "code")
            and self.talk.connection.steers
            and bool(self.turn_id)
            and not self._stopping
            and not self._finishing.locked()
        )

    def steer(self, instruction: str) -> None:
        if not instruction.strip() or len(instruction) > 4000:
            raise ToolError("Give a non-empty instruction up to 4000 characters.")
        if not self.talk.connection.steers:
            raise ToolError("Only jobs of a Codex sign-in take instructions while they run.")
        with self._steer_lock:
            if not self.can_steer:
                raise ToolError("This job is not accepting instructions. No new turn was started.")
            try:
                self.talk.connection.request(
                    "turn/steer",
                    {
                        "threadId": self.talk.thread_id,
                        "expectedTurnId": self.turn_id,
                        "input": [{"type": "text", "text": instruction}],
                    },
                    timeout=10,
                )
            except (RpcFailed, ToolError):
                raise ToolError("Codex did not confirm the instruction. Check before retrying.") from None

    def stop(self) -> None:
        """Ask Codex to end the turn. What it already made is kept."""
        self._stopping = True
        if not self.turn_id:
            return
        try:
            self.talk.connection.request(
                "turn/interrupt", {"threadId": self.talk.thread_id, "turnId": self.turn_id}, 15
            )
        except (RpcFailed, ToolError):
            pass  # It ended by itself in the meantime.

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
            try:
                self.text = self._shape(self.text)
            except ToolError as exc:
                self._finish("failed", str(exc))
            else:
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
            self._keep(self, status)  # Results reach the disk even when nobody waits any more.
        except (OSError, ToolError) as exc:
            reason = f"{reason} The result could not be saved: {exc}".strip()
        self.finished_at = time.time()
        # The reader delivering turn/completed must be free to receive the RPC reply.
        threading.Thread(target=self._measure, args=(status, reason), daemon=True).start()

    def _measure(self, status: str, reason: str) -> None:
        try:
            self.quota = self._measurement.finish(self.talk.connection)
        finally:
            self.status, self.reason = status, reason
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
    def __init__(self) -> None:
        self._runs: OrderedDict[str, Run] = OrderedDict()
        self._talks: OrderedDict[str, Conversation] = OrderedDict()
        self._starting: dict[str, Future[Run]] = {}  # Jobs that have no run yet, by their key.
        self._lock = threading.RLock()

    # -- conversations --

    def open(self, client: Client, **options: Any) -> Conversation:
        connection = client.connect()
        talk = Conversation(client, connection, client.start_thread(connection, **options))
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
        if talk is None or talk.connection.closed.is_set():
            raise ToolError(
                f"The conversation {talk_id} is gone: they last only while this server runs. "
                "Start a new one and put what matters into the prompt."
            )
        return talk

    def forget(self, talk: Conversation) -> None:
        """Let go of a thread that nobody will ask again."""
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
        client: Client,
        images: int = 0,
        included_only: bool = False,
        continued: Optional[Conversation] = None,
        keep: Callable[[Run, str], None] = lambda run, status: None,
        shape: Callable[[str], str] = lambda answer: answer,
        state: str = "",
        call: Optional[Call] = None,
        **about: Any,
    ) -> Run:
        """Start one turn, or hand back the same request that is running or was never fetched.

        ``shape`` makes the final text of a whole answer, or refuses it with a ToolError. ``state``
        says what the request looks at; a finished job is handed back only while that is the same.
        """
        with self._lock:
            existing = self.unclaimed(key, state)
            if existing:
                return existing
            starting = self._starting.get(key)
            first = starting is None
            if starting is None:
                running = sum(1 for run in self._runs.values() if run.status == "running")
                if running + len(self._starting) >= MAX_RUNNING:
                    raise ToolError(
                        f"{MAX_RUNNING} ChatGPT jobs are already going. Wait for one to finish; "
                        "chatgpt_job_status lists them."
                    )
                if continued and continued.busy:
                    raise ToolError(
                        "That conversation is still answering. Wait for it to finish."
                    )
                starting = self._starting[key] = Future()
                if continued:
                    continued.busy = True
        if not first:  # Someone is starting this very job, so it ends the same way for both.
            while not wait_for([starting], 0.1).done:
                if call:
                    call.check()
            return starting.result()
        measurement: Optional[Measurement] = None
        try:
            measurement = Measurement(client, included_only)
            talk = continued or open_talk()
        except BaseException as exc:
            if measurement is not None:
                measurement.cancel()
            with self._lock:
                del self._starting[key]
                if continued:
                    continued.busy = False
            starting.set_exception(exc)
            raise
        with self._lock:
            run = Run(kind, key, talk, images, keep, about, measurement, state, shape)
            talk.included_only = included_only
            talk.busy = True
            self._runs[run.id] = run
            del self._starting[key]  # From here on ``unclaimed`` finds it.
            while len(self._runs) > _KEEP_RUNS:
                oldest = next((r.id for r in self._runs.values() if r.done.is_set()), None)
                if oldest is None:
                    break
                self._runs.pop(oldest)
        starting.set_result(run)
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

    def unclaimed(self, key: str, state: str = "") -> Optional[Run]:
        """The same request, if it still runs or if its result is fresh and was never fetched."""
        with self._lock:
            for run in reversed(self._runs.values()):
                if run.key != key or run.delivered:
                    continue
                fresh = run.state == state and time.time() - run.finished_at < KEEP_UNCLAIMED_S
                if run.status == "running" or fresh:
                    return run
        return None

    def find(self, run_id: str) -> Optional[Run]:
        with self._lock:
            return self._runs.get(run_id)

    def has_running(self) -> bool:
        with self._lock:
            return any(run.status == "running" for run in self._runs.values())

    def recent(self) -> list[Run]:
        with self._lock:
            return list(reversed(self._runs.values()))[:10]

    @staticmethod
    def wait(run: Run, seconds: float, call: Call) -> None:
        """Wait up to ``seconds``. When the client gives up, the turn goes on by itself."""
        deadline = time.monotonic() + seconds
        while not run.done.is_set():
            step = f", step {run.steps}" if run.steps else ""
            call.stage = f"ChatGPT {run.kind}: {run.phase}{step}"
            left = deadline - time.monotonic()
            if left <= 0:
                return
            call.sleep(min(0.1, left))
