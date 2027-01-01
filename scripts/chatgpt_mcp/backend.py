"""Pictures, recordings and live voice without Codex: the servers that Codex itself talks to.

OpenAI documents none of this. What is sent here follows the public source of the Codex CLI
(https://github.com/openai/codex), and the README says what that means for the user. It is kept
in this one file, so that questions, which go the documented way of ``direct.py``, work on their
own if OpenAI ever closes it.

It needs a sign-in of its own, the one Codex uses. That one is made here, in the browser, and never
taken from a Codex on this computer. Every request says who is asking: is-chatgpt-mcp.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from typing import Any, Callable, Optional
from urllib.parse import urlencode

from . import sign_in
from .codex import Settings, check_plan
from .direct import Direct, Line, Question, Turn
from .mcp_stdio import ToolError
from .sign_in import APP, Keeper, Refused, Step, claims_in, tokens_in

SITE = "https://chatgpt.com/backend-api"
CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"  # Codex's public one; this sign-in knows no other.
IMAGE_MODEL = "gpt-image-2"  # What Codex asks for. ChatGPT picks the quality and the size.
VOICE_MODEL = "gpt-live-1.1-codex"
DICTATION = "dictation"
FILE = "codex-sign-in.json"
WHAT = "images, transcription and live voice"

_SCOPES = "openid profile email offline_access"  # Codex also asks for the user's connectors.
_ABOUT = "https://api.openai.com/auth"  # Where a token says which account it is for.
_PICTURE_S = 600.0
_DICTATION_S = 600.0
_LIMITS_FOR_S = 60.0
_MAX_PICTURE = 96 * 1024 * 1024
_MAX_ANSWER_SDP = 256 * 1024
_MAX_WORDS_BYTES = 500  # What one message on a call may carry.
_ENDINGS = {
    "audio/wav": "wav", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/webm": "webm",
    "audio/ogg": "ogg",
}  # fmt: skip

Watcher = Callable[[str, dict[str, Any]], None]


# --- the sign-in -------------------------------------------------------------------------


class BackendKeeper(Keeper):
    file, lock = FILE, ".codex-lock"

    def over(self) -> sign_in.SignedOut:
        return sign_in.SignedOut(
            f"The account {self.name} is not signed in for {WHAT}. chatgpt_add_account with the "
            "same name opens OpenAI's sign-in page for it. Questions work without that."
        )

    def exchange(self, form: dict[str, str]) -> dict[str, Any]:
        if form["grant_type"] == "refresh_token":
            raw, kind = json.dumps(form), "application/json"
        else:
            raw, kind = urlencode(form), "application/x-www-form-urlencoded"
        headers = {"Content-Type": kind, "Accept": "application/json"}
        return sign_in.read_json(
            f"{sign_in.ISSUER}/oauth/token", data=raw.encode(), headers=headers
        )

    def revoke(self, form: dict[str, str]) -> None:
        raw, kind = json.dumps(form).encode(), {"Content-Type": "application/json"}
        url = f"{sign_in.ISSUER}/oauth/revoke"
        with sign_in.send(url, data=raw, headers=kind, timeout=10):
            pass


class BackendStep(Step):
    """The sign-in that Codex has too. OpenAI's page calls it Codex."""

    what, any_port = WHAT, False

    def __init__(self, keeper: BackendKeeper, email: Callable[[], str], alone: bool):
        super().__init__(keeper)
        self._email = email  # Known only once the step before this one is done.
        self._alone = alone

    def address(self, asked: dict[str, str]) -> str:
        asked = {
            **asked,
            "client_id": CLIENT_ID,
            "scope": _SCOPES,
            "id_token_add_organizations": "true",
            "codex_cli_simplified_flow": "true",
            "originator": APP,
        }
        if self._alone:
            # Without this the page goes on with whoever is signed in to the browser. After the
            # first step that is the right account.
            asked["prompt"] = "select_account"
        return f"{sign_in.ISSUER}/oauth/authorize?{urlencode(asked)}"

    def record(self, given: dict[str, str]) -> dict[str, Any]:
        if not given.get("code"):
            raise ToolError("OpenAI's page sent nothing to sign in with. Try again.")
        answer = self.trade(CLIENT_ID, given["code"])
        tokens = tokens_in(answer)
        # This token came straight from OpenAI over TLS, which vouches for it as a signature would
        # (OpenID Connect Core, 3.1.3.7).
        who = claims_in(str(answer.get("id_token") or ""))
        email, wanted = str(who.get("email") or ""), self._email()
        about = who.get(_ABOUT) if isinstance(who.get(_ABOUT), dict) else {}
        try:
            if wanted and email and email.lower() != wanted.lower():
                raise ToolError(
                    "That was another ChatGPT account than the one registered under this name. "
                    "Choose the same account on both pages."
                )
            if not about.get("chatgpt_account_id"):
                raise ToolError("OpenAI named no ChatGPT account for this sign-in. Try again.")
        except ToolError:
            self.keeper.end({**tokens, "client_id": CLIENT_ID})
            raise
        return {
            "about": "A ChatGPT sign-in. Never share this file.",
            "email": email,
            "plan": str(about.get("chatgpt_plan_type") or ""),
            "client_id": CLIENT_ID,
            "registered_at": time.time(),
            **tokens,
        }


# --- the account's second client ---------------------------------------------------------


class Backend(Direct):
    """What an account without Codex does besides answering questions."""

    keeps = BackendKeeper
    answers = "/codex/responses"
    # The number is Codex's, and servers hide newer models from older ones. This asks for all.
    catalogue = "/codex/models?client_version=99.0.0"
    hears = True

    def __init__(self, settings: Settings, name: str, folder: str):
        super().__init__(settings, name, folder)
        self._limits: tuple[float, dict[str, Any]] = (0.0, {})

    def signed_in(self) -> bool:
        return bool(self.keeper.read().get("refresh_token"))

    def account(self) -> dict[str, Any]:
        found, plan = super().account(), self.keeper.read().get("plan")
        return {**found, "planType": plan} if plan else found

    def turn(self, talk: dict[str, Any], params: dict[str, Any], watcher: Watcher) -> Turn:
        if "pictures" in params:
            return Pictures(self, params, watcher)
        if "recording" in params:
            return Dictation(self, params, watcher)
        return Question(self, talk, params, watcher)

    # -- requests --

    def url(self, path: str) -> str:
        return SITE + path

    def identity(self, token: str) -> dict[str, str]:
        """Which account the token is for, and honestly who asks."""
        about = claims_in(token).get(_ABOUT)
        about = about if isinstance(about, dict) else {}
        region = about.get("chatgpt_data_residency") or about.get("chatgpt_compute_residency")
        return {
            **super().identity(token),
            "originator": APP,
            "ChatGPT-Account-ID": str(about.get("chatgpt_account_id") or ""),
            **({"x-openai-internal-codex-residency": str(region)} if region else {}),
        }

    def as_said(self, words: str) -> Any:
        return [{"type": "output_text", "text": words}]

    def explain(self, code: str, said: str, param: str, refused: Optional[Refused] = None) -> str:
        status = refused.status if refused else 0
        if "usage_limit" in code:
            words = "The ChatGPT plan's limit is used up. chatgpt_usage shows when it resets."
        elif status == 429:
            words = f"ChatGPT takes no more of these just now: {said or 'no reason given'}."
        elif status == 401:
            words = "ChatGPT's servers did not accept this sign-in. If that stays, remove the "
            words += "account and add it again."
        elif status == 404:
            words = f"ChatGPT's servers don't know this request any more: {said or 'no reason'}."
        elif status == 403:
            words = f"ChatGPT's servers refused this: {said or 'no reason given'}."
        else:
            words = said or code or "ChatGPT's servers gave no reason."
        about = [part for part in (code, f"HTTP {status}" if status else "") if part]
        return f"{words} [{', '.join(about)}]" if about else words

    # -- limits --

    def limits(self, fresh: bool = False) -> dict[str, Any]:
        """The plan's limits, in the words of Codex's app server. Uses nothing."""
        read_at, limits = self._limits
        if fresh or not limits or time.monotonic() - read_at > _LIMITS_FOR_S:
            with self.ask("/wham/usage", seconds=30) as answer:
                try:
                    limits = _limits_in(json.loads(answer.read()))
                except (ValueError, AttributeError, TypeError):
                    raise ToolError("ChatGPT's answer about the limits can't be read.") from None
            self._limits = (time.monotonic(), limits)
        return limits

    def require_plan(self, included_only: bool = False) -> dict[str, Any]:
        """Refuse to start anything that would be paid with money or credits."""
        try:
            limits = self.limits(fresh=True)
        except ToolError as exc:
            raise ToolError(f"Nothing was started. {exc}") from None
        whose = f"the limit of the account {self.name}"
        return check_plan(limits, whose, self.settings.allow_credits, included_only)

    # -- a call --

    def call(self, offer: str, instructions: str) -> str:
        """Hand over a browser's WebRTC offer and return ChatGPT's answer."""
        session = {
            "model": VOICE_MODEL,
            "instructions": instructions,
            "delegation": {"type": "client"},
        }
        number = str(uuid.uuid4())
        names = {name: number for name in ("session-id", "thread-id", "x-session-id")}
        where = "/codex/realtime/calls?intent=quicksilver&architecture=avas"
        body = {"sdp": offer, "session": session}
        with self.ask(where, body, 40, **names, **{"OpenAI-Alpha": "quicksilver=v2"}) as answer:
            words = answer.read(_MAX_ANSWER_SDP).decode("utf-8", "replace")
        if not words.startswith("v=0"):
            raise ToolError("ChatGPT answered the call with something else than a call.")
        return words


def _limits_in(found: dict[str, Any]) -> dict[str, Any]:
    plan, reached = found.get("plan_type"), found.get("rate_limit_reached_type") or {}
    spending, money = found.get("spend_control") or {}, found.get("credits")
    own = spending.get("individual_limit")
    main = {
        "limitId": "codex",
        **_windows_in(found.get("rate_limit")),
        "planType": plan,
        "rateLimitReachedType": reached.get("type"),
        "spendControlReached": spending.get("reached"),
    }
    if isinstance(money, dict):
        main["credits"] = {
            "hasCredits": money.get("has_credits"),
            "unlimited": money.get("unlimited"),
            "balance": money.get("balance"),
        }
    if isinstance(own, dict):
        main["individualLimit"] = {
            "limit": own.get("limit"),
            "used": own.get("used"),
            "unit": own.get("unit"),
            "remainingPercent": own.get("remaining_percent"),
            "resetsAt": own.get("reset_at"),
        }
    others = {
        str(extra.get("metered_feature")): {
            "limitId": extra.get("metered_feature"),
            "limitName": extra.get("limit_name"),
            **_windows_in(extra.get("rate_limit")),
        }
        for extra in found.get("additional_rate_limits") or []
    }
    resets = (found.get("rate_limit_reset_credits") or {}).get("available_count")
    return {
        "rateLimits": main,
        "rateLimitsByLimitId": {"codex": main, **others},
        "accountId": found.get("account_id"),
        "ordinaryUsageAllowed": (found.get("rate_limit") or {}).get("allowed"),
        "rateLimitResetCredits": {"availableCount": resets},
    }


def _windows_in(limit: Any) -> dict[str, Any]:
    windows = {}
    for name in ("primary", "secondary"):
        raw = (limit or {}).get(f"{name}_window")
        if isinstance(raw, dict):
            seconds = raw.get("limit_window_seconds")
            windows[name] = {
                "usedPercent": raw.get("used_percent"),
                "windowDurationMins": seconds / 60 if isinstance(seconds, (int, float)) else None,
                "resetsAt": raw.get("reset_at"),
            }
    return windows


# --- jobs --------------------------------------------------------------------------------


class Pictures(Turn):
    """New pictures, or the given ones changed, one request for each."""

    def __init__(self, backend: Backend, params: dict[str, Any], watcher: Watcher):
        super().__init__(backend, watcher)
        parts, asked = params["input"], params["pictures"]
        self._count = asked["count"]
        self._body: dict[str, Any] = {
            "prompt": "\n".join(p["text"] for p in parts if p["type"] == "text"),
            "background": "transparent" if asked["transparent"] else "opaque",
            "model": IMAGE_MODEL,
            "quality": "auto",
            "size": "auto",
        }
        originals = [{"image_url": p["url"]} for p in parts if p["type"] == "image"]
        if originals:
            self._body["images"] = originals
        self._path = "/codex/images/edits" if originals else "/codex/images/generations"

    def work(self) -> None:
        for _ in range(self._count):
            if self._over.locked():
                return
            self.tell("item/started", item={"type": "imageGeneration"})
            about = {"x-codex-image-turn-id": str(uuid.uuid4())}
            with self._direct.ask(self._path, self._body, _PICTURE_S, **about) as self._answer:
                found = json.loads(self._answer.read(_MAX_PICTURE))
            data = found.get("data") if isinstance(found, dict) else None
            first = data[0] if isinstance(data, list) and data else None
            picture = first.get("b64_json") if isinstance(first, dict) else None
            self.tell("item/completed", item={"type": "imageGeneration", "result": picture})


class Dictation(Turn):
    """A recording as text, from the service behind ChatGPT's own dictation."""

    def __init__(self, backend: Backend, params: dict[str, Any], watcher: Watcher):
        super().__init__(backend, watcher)
        self._raw, self._mime = params["recording"]

    def work(self) -> None:
        self.tell("item/started", item={"type": "agentMessage"})
        edge = uuid.uuid4().hex
        name = f'name="file"; filename="audio.{_ENDINGS[self._mime]}"'
        head = f"--{edge}\r\nContent-Disposition: form-data; {name}\r\n"
        head += f"Content-Type: {self._mime}\r\n\r\n"
        body = head.encode() + self._raw + f"\r\n--{edge}--\r\n".encode()
        kind = {"Content-Type": f"multipart/form-data; boundary={edge}"}
        with self._direct.ask("/transcribe", body, _DICTATION_S, **kind) as self._answer:
            found = json.loads(self._answer.read())
        words = found.get("text") if isinstance(found, dict) else None
        if not isinstance(words, str):
            raise ToolError("ChatGPT's answer held no transcript.")
        self.tell(
            "item/completed", item={"type": "agentMessage", "text": words.strip() or "[no speech]"}
        )


# --- live voice --------------------------------------------------------------------------


class Voice:
    """A call whose events come through the user's page, told as Codex would tell them.

    Codex listens to a call on a line of its own. Here the page passes on what it hears on the
    call's data channel. When the voice wants something looked up or thought through, it hands that
    over as a delegation, and the account's ordinary questions answer it.
    """

    def __init__(self, backend: Backend, mind: Line):
        self._backend, self._mind = backend, mind
        self._watcher: Optional[Watcher] = None
        self._talk_id = ""
        self._said: list[str] = []
        self._wanted: list[tuple[str, str]] = []  # Delegations that wait for their turn.
        self._working_on, self._reply = "", ""
        self._for_page: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    # -- what live.py asks of a connection --

    def watch(self, talk_id: str, watcher: Optional[Watcher]) -> None:
        self._talk_id, self._watcher = talk_id, watcher
        self._mind.watch(talk_id, self._mind_said if watcher else None)

    def request(self, method: str, params: Any = None, timeout: float = 60.0) -> dict[str, Any]:
        if method == "thread/realtime/start":
            answer = self._backend.call(params["transport"]["sdp"], params["prompt"])
            self._tell("thread/realtime/sdp", sdp=answer)
            return {}
        if method == "thread/realtime/stop":
            with self._lock:
                self._wanted.clear()
            return {}  # The page hangs up.
        if method == "account/rateLimits/read":
            return self._backend.limits(fresh=True)
        return self._mind.request(method, params, timeout)

    def _tell(self, method: str, **params: Any) -> None:
        watcher = self._watcher
        if watcher:
            watcher(method, params)

    # -- the page --

    def heard(self, events: list[Any]) -> list[dict[str, Any]]:
        """Take the call's events from the page and return what it should say on the call."""
        for event in events:
            if isinstance(event, dict):
                self._event(event)
        with self._lock:
            out, self._for_page = self._for_page, []
        return out

    def _event(self, event: dict[str, Any]) -> None:
        kind, item = event.get("type"), event.get("item")
        item = item if isinstance(item, dict) else {}
        if kind in ("input_transcript.added", "output_transcript.added"):
            role = "user" if kind.startswith("input") else "assistant"
            delta = str(item.get("text") or "")
            self._tell("thread/realtime/transcript/delta", role=role, delta=delta)
        elif kind == "turn.done":
            turn = event.get("turn") if isinstance(event.get("turn"), dict) else {}
            role, words = turn.get("role"), str(turn.get("transcript") or "")
            if role in ("user", "assistant"):
                self._said.append(f"{'User' if role == 'user' else 'You'}: {words}")
                del self._said[:-12]
                self._tell("thread/realtime/transcript/done", role=role, text=words)
        elif kind == "delegation.created" and item.get("target") == "client" and item.get("id"):
            parts = item.get("content") if isinstance(item.get("content"), list) else []
            words = " ".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
            with self._lock:
                self._wanted.append((str(item["id"]), words.strip()))
            self._next()
        elif kind == "error":
            error = event.get("error")
            said = error.get("message") if isinstance(error, dict) else error
            self._tell("thread/realtime/error", message=str(said or event.get("message") or ""))

    # -- what the voice hands over --

    def _next(self) -> None:
        with self._lock:
            if self._working_on or not self._wanted:
                return
            self._working_on, wish = self._wanted.pop(0)
            self._reply = ""
        so_far = "\n".join(self._said)
        order = (
            f"You are the thinking part of a voice conversation. What was said last:\n{so_far}\n\n"
            f"The voice asks you for: {wish or 'what the user asked for last'}\n\n"
            "Answer so that it can be read aloud: short, plain sentences, no lists, no Markdown."
        )
        asked = {"threadId": self._talk_id, "input": [{"type": "text", "text": order}]}
        try:
            self._mind.request("turn/start", asked)
        except Exception as exc:  # The voice waits for an answer, whatever it is.
            self._answer(f"That didn't work: {exc}")

    def _mind_said(self, method: str, params: dict[str, Any]) -> None:
        item = params.get("item")
        if method == "item/completed" and isinstance(item, dict):
            if item.get("type") == "agentMessage" and item.get("text"):
                self._reply = str(item["text"])
        if method in ("turn/started", "turn/completed"):
            self._tell(method, **params)
        if method == "turn/completed":
            error = (params.get("turn") or {}).get("error") or {}
            why = f"That didn't work: {error.get('message') or 'it was stopped'}"
            # The next question waits for this turn's thread to let go of the conversation.
            words = self._reply if not error and self._reply else why
            threading.Thread(target=self._answer, args=(words,), daemon=True).start()

    def _answer(self, words: str) -> None:
        with self._lock:
            for piece in _pieces(words):
                self._for_page.append({
                    "type": "delegation.context.append",
                    "delegation_item_id": self._working_on,
                    "channel": "speakable",
                    "content": [{"type": "input_text", "text": piece}],
                })  # fmt: skip
            self._working_on = ""
        self._next()


def _pieces(words: str) -> list[str]:
    """Cut a text so that no piece is too long for one message, at spaces where there are any."""
    found, piece = [], ""
    for part in re.findall(r"\S*\s*", words):
        while len((piece + part).encode()) > _MAX_WORDS_BYTES:
            if piece:
                found.append(piece)
                piece = ""
                continue
            cut = part.encode()[:_MAX_WORDS_BYTES].decode("utf-8", "ignore")
            found.append(cut)
            part = part[len(cut):]
        piece += part
    return [*found, piece] if piece else found
