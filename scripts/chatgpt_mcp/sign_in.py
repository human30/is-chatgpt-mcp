"""Signs in to ChatGPT in the browser without Codex, and keeps that sign-in working.

This is OpenAI's Sign in with ChatGPT for open-source apps on the user's own computer, written
from https://developers.openai.com/siwc/token-sharing-open-source. The user signs in and allows
the use of their plan on OpenAI's page, so no password ever comes here. What does come here are
tokens. They stay in files that only the user can read, they go to OpenAI and nowhere else, and
nothing in this file prints, logs or returns one to an agent.

``Keeper`` holds one sign-in of one account, and ``BrowserSignIn`` walks the user through one or
more of them in a single visit. ``backend.py`` adds the second one.
"""

from __future__ import annotations

import base64
import binascii
import errno
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import ssl
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Iterator, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    OpenerDirector,
    Request,
    build_opener,
)  # fmt: skip

from . import __version__
from .mcp_stdio import ToolError

ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
APP = "is-chatgpt-mcp"  # Shown on OpenAI's page; the user can change it there.
PLAN_USE = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN_USE}"
USAGE_PAGE = "https://chatgpt.com/settings/usage"
FILE = "sign-in.json"

_FIRST_TIME = "dynamic_agent_client"  # Only asks for an ID of our own; never saved as one.
_PORTS = (1455, 1457)  # OpenAI's example has the first, and Codex falls back to the second.
_RENEW_BEFORE_S = 300
_PAGE_FOR_S = 1800.0  # How long a sign-in page may stay open.
_LOCK_WAIT_S = 90.0
_MAX_ANSWER = 1024 * 1024
# After these, only a new sign-in helps.
_OVER = frozenset({
    "invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
    "refresh_token_invalidated", "refresh_token_reused",
})  # fmt: skip


# --- talking to OpenAI -------------------------------------------------------------------


class Refused(Exception):
    """OpenAI answered with an error."""

    def __init__(self, status: int, raw: bytes, request_id: str = ""):
        self.status, self.request_id = status, request_id
        self.code, self.said, self.param = _error_in(raw)
        super().__init__(f"HTTP {status} {self.code}".strip())


class Unreachable(Exception):
    """OpenAI could not be reached, or stopped in the middle of an answer."""


class SignedOut(ToolError):
    """Nothing but a new sign-in helps."""


def _error_in(raw: bytes) -> tuple[str, str, str]:
    """``(code, message, field)`` from the shapes OpenAI uses for errors."""
    try:
        body = json.loads(raw)
    except ValueError:
        return "", "", ""
    body = body if isinstance(body, dict) else {}
    error = body.get("error")
    if isinstance(error, str):
        return error, str(body.get("error_description") or "")[:400], ""
    if not isinstance(error, dict):
        error = {"message": body.get("detail") or body.get("message")}
    values = (error.get("code") or error.get("type"), error.get("message"), error.get("param"))
    code, said, param = (str(value or "")[:400] for value in values)
    return code, said, param


class _StayHere(HTTPRedirectHandler):
    def redirect_request(self, *args: Any) -> None:
        return None  # A redirect would carry the token to an address nobody checked.


_opener: Optional[OpenerDirector] = None


def send(url: str, *, data: Any = None, headers: Any = None, timeout: float = 30) -> Any:
    """Open ``url`` and return the answer, whose body the caller reads and closes."""
    global _opener
    if _opener is None:
        context = ssl.create_default_context()
        if sys.platform == "darwin" and os.path.isfile("/etc/ssl/cert.pem"):
            # Python from python.org knows no certificates until its own script was run.
            context.load_verify_locations("/etc/ssl/cert.pem")
        _opener = build_opener(HTTPSHandler(context=context), _StayHere())
    about = {"User-Agent": f"{APP}/{__version__}", **(headers or {})}
    try:
        return _opener.open(Request(url, data=data, headers=about), timeout=timeout)
    except HTTPError as exc:
        with exc:
            try:
                raw = exc.read(_MAX_ANSWER)
            except (OSError, HTTPException):
                raw = b""
            raise Refused(exc.code, raw, str(exc.headers.get("x-request-id") or "")) from None
    except (URLError, OSError, HTTPException) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise Unreachable(str(reason)[:300]) from None


def read_json(url: str, *, data: Any = None, headers: Any = None) -> dict[str, Any]:
    try:
        with send(url, data=data, headers=headers) as answer:
            found = json.loads(answer.read(_MAX_ANSWER * 8))
    except ValueError:
        raise Unreachable("the answer was not JSON") from None
    except (OSError, HTTPException) as exc:
        raise Unreachable(str(exc)[:300]) from None
    return found if isinstance(found, dict) else {}


def _post(url: str, form: dict[str, str]) -> dict[str, Any]:
    kind = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    return read_json(url, data=urlencode(form).encode(), headers=kind)


def _place(name: str) -> str:
    """An address from OpenAI's published list, which must be OpenAI's own."""
    url = str(read_json(f"{ISSUER}/.well-known/openid-configuration").get(name) or "")
    if not url.startswith(f"{ISSUER}/"):
        raise Unreachable(f"OpenAI published no usable {name}")
    return url


# --- the ID token ------------------------------------------------------------------------


def _decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def claims_in(token: str) -> dict[str, Any]:
    """What a token says about itself. Nobody has checked that yet."""
    try:
        found = json.loads(_decode(token.split(".")[1]))
    except (ValueError, IndexError):
        return {}
    return found if isinstance(found, dict) else {}


def verified(token: str, client_id: str, nonce: str) -> dict[str, Any]:
    """What an ID token says, once its signature, issuer, receiver, age and nonce are right."""
    try:
        head, body, signature = token.split(".")
        about, claims = json.loads(_decode(head)), json.loads(_decode(body))
        sealed = _decode(signature)
        keys = read_json(_place("jwks_uri")).get("keys") or []
        key = next(k for k in keys if k.get("kty") == "RSA" and k.get("kid") == about.get("kid"))
        modulus, exponent = (int.from_bytes(_decode(key[part]), "big") for part in ("n", "e"))
        if about.get("alg") != "RS256" or modulus.bit_length() < 2048:
            raise ValueError("signature")
        if not _signed(f"{head}.{body}".encode(), sealed, modulus, exponent):
            raise ValueError("signature")
        receivers = claims.get("aud")
        receivers = receivers if isinstance(receivers, list) else [receivers]
        if claims.get("iss") != ISSUER or client_id not in receivers or not claims.get("sub"):
            raise ValueError("issuer or receiver")
        if not float(claims["exp"]) > time.time() - 120:
            raise ValueError("age")
        if not hmac.compare_digest(str(claims.get("nonce") or "").encode(), nonce.encode()):
            raise ValueError("nonce")
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration, binascii.Error):
        raise ToolError("OpenAI's answer could not be verified, so nothing was saved.") from None
    return claims


def _signed(message: bytes, signature: bytes, modulus: int, exponent: int) -> bool:
    """RSASSA-PKCS1-v1_5 with SHA-256 (RFC 8017, 8.2.2), by comparing the whole block."""
    size = (modulus.bit_length() + 7) // 8
    number = int.from_bytes(signature, "big")
    if len(signature) != size or number >= modulus:
        return False
    digest = bytes.fromhex("3031300d060960864801650304020105000420")
    digest += hashlib.sha256(message).digest()
    wanted = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    return hmac.compare_digest(pow(number, exponent, modulus).to_bytes(size, "big"), wanted)


# --- one account's file ------------------------------------------------------------------


def host_id(folder: str) -> str:
    """This computer's made-up ID, which OpenAI asks for. It is the same for every account."""
    path = os.path.join(folder, ".host-id")
    for _ in range(2):
        try:
            with open(path, encoding="ascii") as handle:
                found = handle.read().strip()
            if re.fullmatch(r"urn:uuid:[0-9a-f\-]{36}", found):
                return found
        except (OSError, UnicodeDecodeError):
            pass
        _write(path, f"urn:uuid:{uuid.uuid4()}\n")
    raise ToolError(f"Can't write to {folder}.")


def _write(path: str, words: str) -> None:
    """Replace a file in one step, readable by the user only from its first byte on."""
    handle, draft = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".new-")  # Mode 0600.
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(words)
            out.flush()
            os.fsync(out.fileno())
        for left in range(20, -1, -1):
            try:
                os.replace(draft, path)
                return
            except PermissionError:  # Windows, while another server is reading it.
                if not left:
                    raise
                time.sleep(0.05)
    except BaseException:
        try:
            os.unlink(draft)
        except OSError:
            pass
        raise


@contextmanager
def _alone(path: str) -> Iterator[None]:
    """One at a time, also across servers: a refresh token works only once."""
    with open(path, "a+b") as handle:
        deadline = time.monotonic() + _LOCK_WAIT_S
        while not _try_lock(handle, True):
            if time.monotonic() > deadline:
                raise ToolError("Another server holds this account's sign-in. Try again shortly.")
            time.sleep(0.05)
        try:
            yield
        finally:
            _try_lock(handle, False)


def _try_lock(handle: Any, on: bool) -> bool:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK if on else msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, (fcntl.LOCK_EX | fcntl.LOCK_NB) if on else fcntl.LOCK_UN)
    except OSError as exc:
        # Some network drives know no locks. Waiting would not help there.
        return exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)
    return True


class Keeper:
    """One sign-in of one account on disk, and the only way to its access token."""

    file, lock = FILE, ".lock"

    def __init__(self, folder: str, name: str):
        self.name, self.path = name, os.path.join(folder, self.file)
        self._lock_path = os.path.join(folder, self.lock)

    # -- what differs between the two kinds --

    def exchange(self, form: dict[str, str]) -> dict[str, Any]:
        """Trade a code or a refresh token for new tokens."""
        return _post(f"{ISSUER}/api/accounts/oauth/token", {**form, "resource": RESOURCE})

    def revoke(self, form: dict[str, str]) -> None:
        with send(_place("revocation_endpoint"), data=urlencode(form).encode(), timeout=10):
            pass

    # -- the file --

    def read(self) -> dict[str, Any]:
        try:
            with open(self.path, encoding="utf-8") as handle:
                found = json.load(handle)
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def save(self, record: dict[str, Any]) -> None:
        _write(self.path, json.dumps(record, indent=1) + "\n")

    def over(self) -> SignedOut:
        return SignedOut(
            f"The account {self.name} is not signed in any more. chatgpt_add_account with the "
            "same name opens OpenAI's sign-in page again."
        )

    def token(self, turned_down: str = "") -> str:
        """An access token that works now. ``turned_down`` is one OpenAI just didn't accept."""
        record = self.read()
        if _fresh(record, turned_down):
            return str(record["access_token"])
        if not record.get("refresh_token"):
            raise self.over()
        with _alone(self._lock_path):
            record = self.read()  # Another server may have renewed it while this one waited.
            if _fresh(record, turned_down):
                return str(record["access_token"])
            return self._renew(record, turned_down)

    def _renew(self, record: dict[str, Any], turned_down: str) -> str:
        old = str(record.get("refresh_token") or "")
        if not old:
            raise self.over()
        form = {
            "grant_type": "refresh_token",
            "client_id": str(record.get("client_id") or ""),
            "refresh_token": old,
        }
        try:
            answer = self.exchange(form)
        except Refused as exc:
            if exc.status < 500 and exc.code in _OVER:
                self.save({**record, "access_token": "", "refresh_token": "", "expires_at": 0})
                raise self.over() from None
            if exc.status < 500 and exc.status != 429:
                raise ToolError(
                    f"OpenAI did not renew the sign-in of {self.name} ({exc}). If this stays, "
                    "remove the account and add it again."
                ) from None
            problem = str(exc)
        except Unreachable as exc:
            problem = str(exc)
        else:
            record = {**record, **tokens_in(answer, old)}
            try:
                self.save(record)
            except OSError as exc:
                raise ToolError(
                    f"The renewed sign-in of {self.name} could not be saved: {exc.strerror}. The "
                    "old one is used up, so the user has to sign in again."
                ) from None
            return str(record["access_token"])
        # A hiccup on the way must not cost the sign-in, and the old token may have minutes left.
        if record.get("access_token") not in ("", turned_down) and _left(record) > 30:
            return str(record["access_token"])
        raise ToolError(f"OpenAI's sign-in service could not be reached: {problem}. Try again.")

    def sign_out(self) -> bool:
        """End the session at OpenAI and forget it here. False when OpenAI didn't confirm."""
        confirmed = True
        with _alone(self._lock_path):
            record = self.read()
            if record.get("refresh_token"):
                confirmed = self.end(record)
            try:
                os.unlink(self.path)
            except FileNotFoundError:
                pass
        return confirmed

    def end(self, record: dict[str, Any]) -> bool:
        """Have OpenAI end a session. True once it confirmed that."""
        form = {
            "token": str(record["refresh_token"]),
            "token_type_hint": "refresh_token",
            "client_id": str(record.get("client_id") or ""),
        }
        for pause in (0, 1, 3):
            time.sleep(pause)
            try:
                self.revoke(form)
                return True
            except Refused as exc:
                if exc.status < 500:
                    return False
            except Unreachable:
                pass
        return False


def _left(record: dict[str, Any]) -> float:
    ends = record.get("expires_at")
    return ends - time.time() if isinstance(ends, (int, float)) else 0.0


def _fresh(record: dict[str, Any], turned_down: str) -> bool:
    token = record.get("access_token")
    return bool(token) and token != turned_down and _left(record) > _RENEW_BEFORE_S


def tokens_in(answer: dict[str, Any], old_refresh: str = "") -> dict[str, Any]:
    """The part of a token answer that is kept, and only when it is whole."""
    access, refresh = answer.get("access_token"), answer.get("refresh_token") or old_refresh
    if not (isinstance(access, str) and access and isinstance(refresh, str) and refresh):
        raise ToolError("OpenAI's answer held no usable sign-in. Try again.")
    seconds = answer.get("expires_in")
    if isinstance(seconds, (int, float)) and seconds > 0:
        ends = time.time() + seconds
    else:
        ends = claims_in(access).get("exp")
        ends = float(ends) if isinstance(ends, (int, float)) else time.time() + 3600
    kept = {"access_token": access, "refresh_token": refresh, "expires_at": ends}
    if isinstance(answer.get("scope"), str):
        kept["scopes"] = answer["scope"].split()
    return kept


# --- signing in --------------------------------------------------------------------------

_NO_PORT = (
    "The ports 1455 and 1457 on this computer are both in use, probably by another sign-in that is "
    "still open. Finish or close that one and try again."
)


class _Listener(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # There it would let two programs share the port.


class Step:
    """One sign-in on OpenAI's page, and what becomes of its answer."""

    what = ""  # What it is for, in the words of a message.
    any_port = True

    def __init__(self, keeper: Keeper):
        self.keeper = keeper
        self.state = secrets.token_hex(32)
        self.proof = secrets.token_urlsafe(64)
        self.back_to = self.page = ""

    def prepare(self, port: int) -> None:
        self.back_to = f"http://127.0.0.1:{port}/auth/callback"
        digest = hashlib.sha256(self.proof.encode()).digest()
        self.page = self.address({
            "response_type": "code",
            "redirect_uri": self.back_to,
            "state": self.state,
            "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        })  # fmt: skip

    def address(self, asked: dict[str, str]) -> str:
        raise NotImplementedError

    def finish(self, given: dict[str, str]) -> None:
        """Get the tokens for what the page sent back, and save them."""
        if given.get("error"):
            raise ToolError(given.get("error_description") or given["error"])
        self.keeper.save(self.record(given))

    def record(self, given: dict[str, str]) -> dict[str, Any]:
        raise NotImplementedError

    def trade(self, client_id: str, code: str) -> dict[str, Any]:
        return self.keeper.exchange({
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "code_verifier": self.proof,
            "redirect_uri": self.back_to,
        })  # fmt: skip


class PlanStep(Step):
    """Sign in with ChatGPT, with the use of the plan."""

    what = "questions"

    def __init__(self, keeper: Keeper, host_id: str):
        super().__init__(keeper)
        self._host_id, self._known, self._nonce = host_id, keeper.read(), secrets.token_hex(32)

    def address(self, asked: dict[str, str]) -> str:
        asked = {
            **asked,
            # An account that signs in again keeps its ID, so OpenAI doesn't list the app twice.
            "client_id": self._known.get("client_id") or _FIRST_TIME,
            "ext_agent_host_id": self._host_id,
            "scope": SCOPES,
            "resource": RESOURCE,
            "nonce": self._nonce,
        }
        if not self._known.get("client_id"):
            asked["agent_name_hint"] = APP
        return f"{ISSUER}/api/accounts/authorize?{urlencode(asked)}"

    def record(self, given: dict[str, str]) -> dict[str, Any]:
        known = self._known.get("client_id")
        client_id = given.get("client_id") or known or ""
        if not given.get("code") or not client_id or client_id == _FIRST_TIME:
            raise ToolError("OpenAI's page did not finish the registration. Try again.")
        if known and client_id != known:
            raise ToolError("OpenAI's page answered for another registration. Try again.")
        answer = self.trade(client_id, given["code"])
        tokens = tokens_in(answer)
        try:
            who = verified(str(answer.get("id_token") or ""), client_id, self._nonce)
            if self._known.get("subject") not in (None, who["sub"]):
                raise ToolError(
                    "That was another ChatGPT account than the one registered under this name. "
                    "Choose the same account, or register the other one under a new name."
                )
            if PLAN_USE not in tokens.get("scopes", ()):
                raise ToolError(
                    "The use of the ChatGPT plan was not allowed on OpenAI's page, so there is "
                    "nothing to ask with. Sign in again and allow it."
                )
        except (ToolError, Refused, Unreachable):
            self.keeper.end({**tokens, "client_id": client_id})
            raise
        return {
            "about": "A ChatGPT sign-in. Never share this file.",
            "email": str(who.get("email") or ""),
            "subject": who["sub"],
            "client_id": client_id,
            "registered_at": self._known.get("registered_at") or time.time(),
            **tokens,
        }


class BrowserSignIn:
    """One visit to OpenAI's page: an address on this computer waits for what it sends back.

    After one step the browser is sent on to the next. What a finished step brought is kept, even
    when a later one fails.
    """

    def __init__(self, steps: list[Step]):
        self._steps, self._at = steps, 0
        self._outcome: Optional[dict[str, Any]] = None
        self._one = threading.Lock()
        self._server, self._usual = self._listen()
        self._port = self._server.server_address[1]
        self.hosts = (f"127.0.0.1:{self._port}", f"localhost:{self._port}")
        if not self._usual and not steps[0].any_port:
            self._server.server_close()
            raise ToolError(_NO_PORT)
        steps[0].prepare(self._port)
        threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True).start()
        self._later(_PAGE_FOR_S, self._expire)

    def _listen(self) -> tuple[_Listener, bool]:
        for port in _PORTS:
            try:
                return _Listener(("127.0.0.1", port), _handler(self)), True
            except OSError:
                pass
        return _Listener(("127.0.0.1", 0), _handler(self)), False

    @property
    def page(self) -> str:
        return self._steps[min(self._at, len(self._steps) - 1)].page

    @property
    def saved(self) -> bool:
        """Whether something came of it that has to stay."""
        return self._at > 0

    def ended(self) -> Optional[dict[str, Any]]:
        return self._outcome

    @staticmethod
    def _later(seconds: float, what: Any) -> None:
        timer = threading.Timer(seconds, what)
        timer.daemon = True
        timer.start()

    def _expire(self) -> None:
        with self._one:
            if self._outcome is None:
                self._fail("Nobody finished the page within 30 minutes.")
        self.cancel()

    def cancel(self) -> None:
        """Close the address. Once closed, doing it again is harmless."""
        self._server.shutdown()
        self._server.server_close()

    def _fail(self, why: str) -> None:
        if self.saved:
            left = self._steps[self._at]
            self._outcome = {"success": True, "missing": left.what, "error": why}
        else:
            self._outcome = {"error": why}

    def receive(self, query: dict[str, list[str]]) -> dict[str, Any]:
        """Go on with what the browser brought back. Strangers change nothing."""
        given = {name: values[0] for name, values in query.items()}
        state = given.get("state", "").encode()
        step = next(
            (s for s in self._steps if hmac.compare_digest(state, s.state.encode())), None
        )
        if step is None or given.get("iss", ISSUER) != ISSUER:
            return {"error": "This page belongs to another sign-in."}
        with self._one:  # A reloaded page waits here and then sees how it went.
            if self._outcome is None and step is self._steps[self._at]:
                self._take(step, given)
                if self._outcome is not None:
                    self._later(10, self.cancel)  # Long enough for a reloaded page.
            return self._outcome or {"go_on": self.page}

    def _take(self, step: Step, given: dict[str, str]) -> None:
        try:
            step.finish(given)
        except ToolError as exc:
            self._fail(str(exc))
        except Refused as exc:
            self._fail(f"{exc.said or 'no reason given'} ({exc})")
        except Unreachable as exc:
            self._fail(f"OpenAI could not be reached: {exc}")
        except OSError as exc:
            self._fail(f"The sign-in could not be saved: {exc.strerror}")
        else:
            self._at += 1
            if self._at == len(self._steps):
                self._outcome = {"success": True}
            elif not (self._usual or self._steps[self._at].any_port):
                self._fail(_NO_PORT)
            else:
                self._steps[self._at].prepare(self._port)


_WORDS = {
    "en": {
        "done": "You're using your ChatGPT plan",
        "more": f"What you ask, draw and say through {APP} uses your plan's limits. ChatGPT's "
        "settings show how much. You can close this window.",
        "link": "See usage",
        "partly": "Questions work, images and voice don't yet",
        "missing": "The second part of the sign-in didn't work:",
        "failed": "The sign-in didn't work",
        "again": "Go back to your assistant and try again.",
    },
    "ko": {
        "done": "이제 ChatGPT 구독을 써요",
        "more": f"{APP}에서 하는 질문, 이미지, 음성은 모두 내 구독 한도를 써요. 얼마나 썼는지는 "
        "ChatGPT 설정에서 볼 수 있어요. 이 창은 닫아도 돼요.",
        "link": "사용량 보기",
        "partly": "질문은 되고, 이미지와 음성은 아직 안 돼요",
        "missing": "로그인 두 번째 단계를 마치지 못했어요:",
        "failed": "로그인하지 못했어요",
        "again": "에이전트로 돌아가서 다시 시도해 주세요.",
    },
}
_PAGE = """<!DOCTYPE html><html lang="{lang}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<style>:root {{ color-scheme: light dark }} body {{ margin: 0 auto; max-width: 34rem;
padding: 4rem 1.25rem; font: 16px/1.6 system-ui, sans-serif;
word-break: keep-all }} h1 {{ font-size: 1.25rem }}</style>
<h1>{title}</h1>{rest}</html>"""


def _result_page(outcome: dict[str, Any], languages: str) -> bytes:
    lang = "ko" if languages.strip().lower().startswith("ko") else "en"
    words = _WORDS[lang]
    why = html.escape(str(outcome.get("error")))
    if outcome.get("missing"):
        title = words["partly"]
        rest = f"<p>{words['missing']} {why}</p><p>{words['again']}</p>"
    elif outcome.get("success"):
        title, rest = words["done"], f"<p>{words['more']}</p>"
        rest += f'<p><a href="{USAGE_PAGE}">{words["link"]}</a></p>'
    else:
        title = words["failed"]
        rest = f"<p>{why}</p><p>{words['again']}</p>"
    return _PAGE.format(lang=lang, title=title, rest=rest).encode()


def _handler(attempt: BrowserSignIn) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = 60

        def log_message(self, *args: Any) -> None:
            pass  # The address holds a one-time code.

        def do_GET(self) -> None:
            asked = urlsplit(self.path)
            if self.headers.get("Host") not in attempt.hosts or asked.path != "/auth/callback":
                self._reply(404, b"Not found", "text/plain")
                return
            outcome = attempt.receive(parse_qs(asked.query))
            if outcome.get("go_on"):
                self._reply(303, b"", "text/plain", Location=outcome["go_on"])
                return
            page = _result_page(outcome, self.headers.get("Accept-Language") or "")
            self._reply(200 if outcome.get("success") else 400, page, "text/html; charset=utf-8")

        def _reply(self, code: int, body: bytes, kind: str, **more: str) -> None:
            self.send_response(code)
            for name, value in more.items():
                self.send_header(name, value)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

    return Handler
