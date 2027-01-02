"""Asks ChatGPT the way OpenAI documents for other apps: its Responses API, paid by the plan.

The user has to choose this way, because OpenAI lists what it can't do at
https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations: no image
making, sound, hosted code tools or stored conversations. So every request carries its whole
conversation. ``sign_in.py`` has the permission for it, and ``backend.py`` builds on this file for
the way that can do the rest.

``Direct`` takes the place of ``codex.Codex`` and ``Line`` that of ``codex.Connection``. They
speak the few messages of Codex's app server that ``runs.py`` needs, so a job is a job whichever
way it goes.
"""

from __future__ import annotations

import json
import secrets
import socket
import threading
import time
from http.client import HTTPException
from typing import Any, Callable, Iterator, Optional

from . import sign_in
from .codex import RpcFailed, Settings
from .mcp_stdio import ToolError
from .sign_in import USAGE_PAGE, Keeper, PlanKeeper, Refused, Unreachable

API = "https://api.openai.com/v1"
_ANSWERS_IN_S = 120  # Until the first line of an answer.
_SILENCE_S = 600  # After that: a model that thinks hard can be quiet for minutes.
_PAUSES = (1.0, 3.0)  # Before asking again when OpenAI turned a request away unread.
_PHASE = {"reasoning": "reasoning", "web_search_call": "webSearch", "message": "agentMessage"}
_NO_PERMISSION = (
    "OpenAI did not accept this app's permission to use the plan. If that stays, remove the "
    "account and add it again; the user has to allow the use of their plan there."
)
_REASONS = {
    "subscription_sharing_usage_limit_exceeded": "The ChatGPT plan's limit, or the limit the "
    f"user set for this app, is used up. {USAGE_PAGE} shows which one and when it resets.",
    "subscription_sharing_user_not_eligible": "OpenAI doesn't let this ChatGPT account or "
    "workspace use its plan here. Signing in again doesn't change that.",
    "subscription_sharing_usage_unavailable": "OpenAI could not check the plan's limit just now. "
    "Try again in a few minutes.",
    "subscription_sharing_user_unavailable": "OpenAI could not look the account up just now. Try "
    "again in a few minutes.",
    "subscription_sharing_invalid_user": _NO_PERMISSION,
    "subscription_sharing_route_not_supported": _NO_PERMISSION,
    "chatpass_v2_scope_not_authorized": _NO_PERMISSION,
    "chatpass_v2_invalid_authorization_context": _NO_PERMISSION,
}

Watcher = Callable[[str, dict[str, Any]], None]


class Direct:
    """One account that signed in this way."""

    keeps: type[Keeper] = PlanKeeper
    answers, catalogue = "/responses", "/models"
    hears = False  # Whether recordings can be part of a question.
    search: dict[str, Any] = {"type": "web_search"}

    def __init__(self, settings: Settings, name: str, folder: str):
        self.settings, self.name = settings, name
        self.keeper = self.keeps(folder, name)
        self.version = ""
        self.tokens = {"input": 0, "output": 0}  # Since this server started.
        self.measure_lock = threading.Lock()
        self.measuring: set[Any] = set()
        self._line = Line(self)

    # -- what runs.py and tools.py ask of an account --

    def connect(self) -> Line:
        return self._line

    def close(self) -> None:
        self._line.close()

    def signed_in(self) -> bool:
        return bool(self.keeper.read().get("refresh_token"))

    def account(self) -> dict[str, Any]:
        record = self.keeper.read()
        if not record.get("refresh_token"):
            raise self.keeper.over()
        return {"type": "chatgpt", "email": record.get("email")}

    def require_plan(self, included_only: bool = False) -> dict[str, Any]:
        """Make sure of the sign-in. OpenAI shows this way no limit to check beforehand."""
        try:
            self.keeper.token()
        except ToolError as exc:
            raise ToolError(f"Nothing was started. {exc}") from None
        return {}

    def locked(self, cwd: Optional[str] = None, **features: bool) -> dict[str, Any]:
        return {"web_search": "disabled"}

    def start_thread(self, line: Line, **options: Any) -> dict[str, Any]:
        return line.open(options)

    def turn(self, talk: dict[str, Any], params: dict[str, Any], watcher: Watcher) -> Turn:
        return Question(self, talk, params, watcher)

    def limits(self, fresh: bool = False) -> dict[str, Any]:
        raise RpcFailed("OpenAI shows this way no limits.")

    def models(self) -> list[dict[str, Any]]:
        """The account's own list, in Codex's words. OpenAI documents the first three fields."""
        with self.ask(self.catalogue) as answer:
            try:
                listed = json.loads(answer.read()).get("models")
            except (ValueError, AttributeError, OSError, HTTPException):
                raise ToolError("OpenAI's list of models could not be read. Try again.") from None
        found = []
        for raw in listed if isinstance(listed, list) else ():
            if not isinstance(raw, dict) or raw.get("visibility") != "list" or not raw.get("slug"):
                continue
            takes = raw.get("input_modalities") or ["text", "image"]
            efforts = raw.get("supported_reasoning_levels") or []
            found.append({
                "model": str(raw["slug"]),
                "displayName": raw.get("display_name"),
                "description": raw.get("description") or raw.get("display_name"),
                "inputModalities": [kind for kind in takes if kind != "audio" or self.hears],
                "supportedReasoningEfforts": [
                    {"reasoningEffort": e["effort"]}
                    for e in efforts
                    if isinstance(e, dict) and e.get("effort")
                ],
                "serviceTiers": raw.get("service_tiers") or [],
                "additionalSpeedTiers": raw.get("additional_speed_tiers") or [],
                "defaultServiceTier": raw.get("default_service_tier"),
                "isDefault": not found,  # OpenAI's own order; Codex does the same.
            })  # fmt: skip
        if not found:
            raise ToolError("OpenAI lists no model for this ChatGPT account.")
        return found

    # -- requests --

    def url(self, path: str) -> str:
        return API + path

    def identity(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def conversation(self, rules: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        """What was said so far and the rules for it, as they go into a request."""
        return {"instructions": rules, "input": messages}

    def as_said(self, words: str) -> Any:
        """An earlier answer, as it goes back into the next request."""
        return words

    def explain(self, code: str, said: str, param: str, refused: Optional[Refused] = None) -> str:
        return _why(code, said, param, refused)

    def ask(self, path: str, body: Any = None, seconds: float = _ANSWERS_IN_S, **more: str) -> Any:
        """Send one request. It is repeated only when OpenAI turned it away without reading it.

        ``body`` is JSON, or bytes whose Content-Type is in ``more``. Without one it is a GET.
        """
        token, renewed, pauses = self.keeper.token(), False, list(_PAUSES)
        kind = {} if body is None else {"Content-Type": "application/json", "Accept": "*/*"}
        if not (body is None or isinstance(body, bytes)):
            body = json.dumps(body, ensure_ascii=False).encode()
        while True:
            headers = {**self.identity(token), **kind, **more}
            try:
                return sign_in.send(self.url(path), data=body, headers=headers, timeout=seconds)
            except Refused as exc:
                if exc.status == 401 and not renewed:
                    token, renewed = self.keeper.token(turned_down=token), True
                elif exc.status == 503 and pauses:
                    time.sleep(pauses.pop(0))
                else:
                    raise ToolError(self.explain(exc.code, exc.said, exc.param, exc)) from None
            except Unreachable as exc:
                raise ToolError(f"OpenAI could not be reached: {exc}.") from None


def _why(code: str, said: str, param: str, refused: Optional[Refused] = None) -> str:
    """What went wrong and what helps, in plain words."""
    status = refused.status if refused else 0
    if code == "subscription_sharing_unsupported_capability":
        what = f" ({param})" if param else ""
        words = f"OpenAI doesn't allow something in this request for this sign-in{what}: {said}"
    elif code in _REASONS:
        words = _REASONS[code]
    elif status == 401:
        words = _NO_PERMISSION
    elif status == 403:
        words = f"OpenAI refused this: {said or 'no reason given'}. The workspace's rules or the "
        words += "country can be the reason."
    elif status == 503:
        words = "OpenAI's service is not available just now. Try again in a few minutes."
    else:
        words = said or code or "OpenAI gave no reason."
    about = [part for part in (str(refused or "") or code, refused and refused.request_id) if part]
    return f"{words} [{', '.join(about)}]" if about else words


class Line:
    """Conversations and their turns, told in the messages of Codex's app server."""

    steers = False  # A request can't be changed once it is sent.

    def __init__(self, direct: Direct):
        self._direct = direct
        self._talks: dict[str, dict[str, Any]] = {}
        self._watchers: dict[str, Watcher] = {}
        self._turns: dict[str, Turn] = {}
        self._lock = threading.Lock()
        self.closed = threading.Event()

    def open(self, options: dict[str, Any]) -> dict[str, Any]:
        rules = (options.get("baseInstructions"), options.get("developerInstructions"))
        talk = {
            "model": options["model"],
            "instructions": "\n\n".join(part for part in rules if part),
            "web": (options.get("config") or {}).get("web_search") == "live",
            "history": [],
        }
        talk_id = f"direct-{secrets.token_hex(8)}"
        with self._lock:
            self._talks[talk_id] = talk
        return {"thread": {"id": talk_id}, "model": options["model"]}

    def watch(self, talk_id: str, watcher: Optional[Watcher]) -> None:
        with self._lock:
            if watcher is None:
                self._watchers.pop(talk_id, None)
            else:
                self._watchers[talk_id] = watcher

    def request(self, method: str, params: Any = None, timeout: float = 60.0) -> dict[str, Any]:
        talk_id = str((params or {}).get("threadId") or "")
        with self._lock:
            talk, watcher = self._talks.get(talk_id), self._watchers.get(talk_id)
        if method == "turn/start" and talk is not None and watcher is not None:
            turn = self._direct.turn(talk, params, watcher)
            with self._lock:
                self._turns[talk_id] = turn
            threading.Thread(target=turn.run, daemon=True).start()
            return {"turn": {"id": turn.id}}
        if method == "turn/interrupt":
            turn = self._turns.get(talk_id)
            if turn is not None and turn.id == params.get("turnId"):
                turn.stop()
            return {}
        if method == "thread/unsubscribe":
            with self._lock:
                self._talks.pop(talk_id, None)
                self._turns.pop(talk_id, None)
            return {}
        if method == "account/rateLimits/read":
            return self._direct.limits(fresh=True)
        raise RpcFailed(f"{method} needs Codex.")

    def close(self) -> None:
        self.closed.set()
        with self._lock:
            turns = list(self._turns.values())
        for turn in turns:
            turn.stop()


class Turn:
    """One piece of work in a conversation. What it does is up to ``work``."""

    def __init__(self, direct: Direct, watcher: Watcher):
        self.id = f"turn-{secrets.token_hex(8)}"
        self._direct, self._watcher = direct, watcher
        self._half = ""  # What came of a message that is not whole yet.
        self._answer: Any = None
        self._over = threading.Lock()

    def work(self) -> None:
        raise NotImplementedError

    def remember(self) -> None:
        """Called once when the work is whole, before anyone hears of it. Never after a stop."""

    def tell(self, method: str, **params: Any) -> None:
        if not self._over.locked():
            self._watcher(method, params)

    def run(self) -> None:
        self.tell("turn/started", turn={"id": self.id})
        try:
            self.work()
        except ToolError as exc:
            self._end("failed", str(exc))
        except (OSError, HTTPException, ValueError) as exc:
            self._end("failed", f"The connection to OpenAI broke off: {str(exc)[:200]}")
        except Exception as exc:  # The job has to end, whatever went wrong here.
            self._end("failed", f"Unexpected {type(exc).__name__}: {exc}")
        else:
            self._end("completed")

    def stop(self) -> None:
        self._end("interrupted")
        # Hanging up is what makes OpenAI stop, and this thread can't wait for the other one.
        # Without a line, the reading thread hangs up by itself at its next look.
        line = _line(self._answer)
        if line:
            try:
                line.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # It is over already.

    def _end(self, status: str, reason: str = "") -> None:
        if not self._over.acquire(blocking=False):
            return  # Whoever comes first decides how it ended, and with that what is remembered.
        if status == "completed":
            self.remember()
        if self._half and status != "completed":
            self._watcher("item/completed", {"item": {"type": "agentMessage", "text": self._half}})
        turn = {"id": self.id, "status": status, "error": {"message": reason} if reason else None}
        self._watcher("turn/completed", {"turn": turn})


class Question(Turn):
    """One question and its streamed answer."""

    def __init__(
        self, direct: Direct, talk: dict[str, Any], params: dict[str, Any], watcher: Watcher
    ):
        super().__init__(direct, watcher)
        self._talk = talk
        self._question = {
            "type": "message",
            "role": "user",
            "content": [_part(p, direct.hears) for p in params["input"]],
        }
        self._body: dict[str, Any] = {
            "model": talk["model"],
            **direct.conversation(talk["instructions"], [*talk["history"], self._question]),
            "store": False,
            "stream": True,
        }
        if talk["web"]:
            self._body["tools"] = [direct.search]
        if params.get("effort"):
            self._body["reasoning"] = {"effort": params["effort"]}
        if params.get("outputSchema"):
            form = {"type": "json_schema", "name": "answer", "strict": True}
            self._body["text"] = {"format": {**form, "schema": params["outputSchema"]}}
        if params.get("serviceTierForTurn") == "priority":
            self._body["service_tier"] = "priority"
        self._said: list[str] = []

    def remember(self) -> None:
        content = self._direct.as_said("\n\n".join(self._said))
        reply = {"type": "message", "role": "assistant", "content": content}
        self._talk["history"] += [self._question, reply]

    def work(self) -> None:
        events = {"Accept": "text/event-stream"}
        with self._direct.ask(self._direct.answers, self._body, **events) as self._answer:
            line = _line(self._answer)
            if line:
                line.settimeout(_SILENCE_S)
            for event in _events(self._answer):
                if self._over.locked():
                    return
                if self._take(event):
                    return
        raise ToolError("The answer broke off before it was finished.")

    def _take(self, event: dict[str, Any]) -> bool:
        """Pass one event on. True once the answer is whole."""
        kind, item = event.get("type"), event.get("item")
        item = item if isinstance(item, dict) else {}
        if kind == "response.output_item.added":
            self.tell("item/started", item={"type": _PHASE.get(str(item.get("type")), "")})
        elif kind == "response.output_text.delta":
            self._half += str(event.get("delta") or "")
        elif kind == "response.output_item.done":
            self._item(item)
        elif kind in ("response.completed", "response.failed", "response.incomplete"):
            response = event.get("response")
            response = response if isinstance(response, dict) else {}
            self._count(response.get("usage"))
            if kind == "response.completed":
                return True
            error = response.get("error") or {}
            if kind == "response.incomplete":
                why = (response.get("incomplete_details") or {}).get("reason") or "no reason given"
                raise ToolError(f"ChatGPT stopped before the answer was finished: {why}.")
            raise self._problem(error)
        elif kind == "error":
            error = event["error"] if isinstance(event.get("error"), dict) else event
            raise self._problem(error)
        return False

    def _problem(self, error: dict[str, Any]) -> ToolError:
        told = (str(error.get(name) or "") for name in ("code", "message", "param"))
        return ToolError(self._direct.explain(*told))

    def _item(self, item: dict[str, Any]) -> None:
        if item.get("type") == "web_search_call":
            action = item.get("action")
            if isinstance(action, dict):
                self.tell("item/completed", item={"type": "webSearch", "action": action})
        if item.get("type") != "message":
            return
        parts = [p for p in item.get("content") or [] if isinstance(p, dict)]
        for note in (note for part in parts for note in part.get("annotations") or []):
            if isinstance(note, dict) and note.get("type") == "url_citation":
                page = {"type": "webSearch", "action": {"url": note.get("url")}}
                self.tell("item/completed", item=page)
        words = "".join(str(part.get("text") or part.get("refusal") or "") for part in parts)
        self._half = ""
        if words:
            self._said.append(words)
            about = {"type": "agentMessage", "text": words, "phase": item.get("phase")}
            self.tell("item/completed", item=about)

    def _count(self, usage: Any) -> None:
        if not isinstance(usage, dict):
            return
        last = {}
        for name in ("input", "output"):
            number = usage.get(f"{name}_tokens")
            if isinstance(number, int):
                last[f"{name}Tokens"] = number
                self._direct.tokens[name] += number
        self.tell("thread/tokenUsage/updated", tokenUsage={"last": last})


def _line(answer: Any) -> Any:
    """The socket under an answer. Python has no public way to it, so it may be missing."""
    try:
        return answer.fp.raw._sock
    except AttributeError:
        return None


def _part(part: dict[str, Any], hears: bool) -> dict[str, Any]:
    if part["type"] == "image":
        return {"type": "input_image", "image_url": part["url"]}
    if part["type"] == "text":
        return {"type": "input_text", "text": part["text"]}
    if part["type"] == "audio" and hears:
        return {"type": "input_audio", "audio_url": part["url"]}
    raise RpcFailed(f"Input of the type {part['type']} doesn't go this way.")


def _events(answer: Any) -> Iterator[dict[str, Any]]:
    """The events of a server-sent stream (text/event-stream)."""
    waiting, data = b"", []
    while chunk := answer.read1(65536):
        *lines, waiting = (waiting + chunk).split(b"\n")
        for line in lines:
            line = line.rstrip(b"\r")
            if line.startswith(b"data:"):
                data.append(line[5:].strip())
            elif not line and data:
                raw, data = b"\n".join(data), []
                if raw != b"[DONE]":
                    event = json.loads(raw)
                    if isinstance(event, dict):
                        yield event
