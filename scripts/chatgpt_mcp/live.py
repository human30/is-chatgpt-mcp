"""A live voice conversation in a page that only this computer can open.

An MCP tool can't carry sound, so the browser does: the page connects the microphone and the
speaker straight to ChatGPT over WebRTC, and the call runs on the user's plan. With Codex, Codex
sets it up and reads along (``thread/realtime/*``, which OpenAI marks as experimental). Without it,
``backend.py`` sets it up and the page passes on the words. This server never sees the sound.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional

from .codex import Connection, Measurement, RpcFailed
from .mcp_stdio import ToolError

_ANSWER_WAIT_S = 45.0
_PAGE_GONE_S = 90.0  # Browsers slow a hidden page down to one look a minute.
_NEVER_OPENED_S = 600.0
_MAX_OFFER = 256 * 1024
_PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "live.html")


class LiveCall:
    def __init__(
        self,
        client: Any,
        prepare: Callable[[Connection], str],
        about: dict[str, Any],
        voice: Any = None,
    ):
        """``prepare`` starts the locked conversation behind the voice and returns its ID.

        ``voice`` is the connection for a call without Codex, which the page has to tell it about.
        """
        self._client, self._prepare, self._voice = client, prepare, voice
        self.id = f"live-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
        self.instructions = about["instructions"]
        self.account = str(about.get("account") or "")
        self._shown_account = about.get("shown_account") or ""
        self.max_seconds = about["minutes"] * 60
        self.status = "waiting"  # waiting -> talking -> ended
        self.reason = ""
        self.started_at = self.ended_at = 0.0
        self.created = time.time()
        self.lines: list[dict[str, Any]] = []
        self._token = secrets.token_urlsafe(24)
        self._connection: Optional[Connection] = None
        self._included_only = bool(about.get("included_only"))
        self._measurement: Optional[Measurement] = None
        self.quota: dict[str, Any] = {"status": "pending"}
        self._taken = False  # Whether a browser's offer was taken. That happens only once.
        self._starting = False  # While connect() sets the call up, only it takes the call down.
        self._thread_id = ""
        self._turn_id = ""
        self._answer = ""
        self._changed = threading.Condition()
        self._seen = time.monotonic()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        self._server.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self._server.server_address[1]}"
        self.url = f"{self.origin}/{self._token}/"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        threading.Thread(target=self._watch_clock, daemon=True).start()

    # -- the call --

    def connect(self, offer: str) -> str:
        """Take the browser's WebRTC offer and return ChatGPT's answer."""
        with self._changed:
            if self.status != "waiting" or self._taken:
                raise ToolError("This voice chat was already started once.")
            self._taken = self._starting = True
        try:
            self._set_up(offer)
        except Exception as exc:  # A call that nobody can end would block every later one.
            self.end(f"It could not start: {exc}")
            raise ToolError(str(exc)) from None
        finally:
            with self._changed:
                self._starting = False
                ended = self.status == "ended"
            if ended:
                self._take_down()
        with self._changed:
            self._changed.wait_for(
                lambda: self._answer or self.status == "ended", timeout=_ANSWER_WAIT_S
            )
            answer = "" if self.status == "ended" else self._answer
        if not answer:
            self.end("ChatGPT did not answer the call.")
            raise ToolError(self.reason)
        return answer

    def _set_up(self, offer: str) -> None:
        """Everything up to asking for the call. The user can end it at any moment of this."""
        connection = self._connection = self._voice or self._client.connect()
        self._go_on()
        self._measurement = Measurement(self._client, self._included_only)
        self._go_on()
        self._thread_id = self._prepare(connection)
        self._go_on()
        connection.watch(self._thread_id, self._event)
        order = {
            "threadId": self._thread_id,
            "version": "v3",
            "outputModality": "audio",
            "transport": {"type": "webrtc", "sdp": offer},
            "includeStartupContext": False,
            "prompt": self.instructions,
        }
        self._go_on()  # The last look: from here on the call has to be stopped, too.
        connection.request("thread/realtime/start", order, 60)

    def _go_on(self) -> None:
        with self._changed:
            if self.status == "ended":
                raise ToolError("This voice chat has ended.")

    def _event(self, method: str, params: dict[str, Any]) -> None:
        if method == "thread/realtime/sdp":
            with self._changed:
                if self.status == "waiting":  # An answer after the end changes nothing.
                    self._answer = str(params.get("sdp") or "")
                    self.status, self.started_at = "talking", time.time()
                    self._changed.notify_all()
        elif method == "thread/realtime/transcript/delta":
            self._heard(str(params.get("role") or ""), str(params.get("delta") or ""), False)
        elif method == "thread/realtime/transcript/done":
            self._heard(str(params.get("role") or ""), str(params.get("text") or ""), True)
        elif method == "turn/started":
            self._turn_id = str((params.get("turn") or {}).get("id") or "")
        elif method == "turn/completed":
            self._turn_id = ""
        elif method == "thread/realtime/error":
            self._end_soon(f"ChatGPT ended it: {str(params.get('message') or '')[:300]}")
        elif method in ("thread/realtime/closed", "closed"):
            self._end_soon("The call was closed.")

    def _heard(self, role: str, words: str, whole: bool) -> None:
        with self._changed:
            line = next((x for x in reversed(self.lines) if x["role"] == role), None)
            last = self.lines[-1] if self.lines else None
            # A final text can come after the other side began; partial text never does.
            if line is None or line["whole"] or (not whole and line is not last):
                if not words.strip():
                    return
                line = {"role": role, "text": "", "whole": False}
                self.lines.append(line)
            line["text"] = words if whole and words.strip() else line["text"] + words * (not whole)
            line["whole"] = whole
            self._changed.notify_all()

    def _end_soon(self, reason: str) -> None:
        # Codex's reader thread calls this, and ending waits for an answer from that thread.
        threading.Thread(target=self.end, args=(reason,), daemon=True).start()

    def end(self, reason: str) -> None:
        with self._changed:
            if self.status == "ended":
                return
            self.status, self.reason, self.ended_at = "ended", reason, time.time()
            self._changed.notify_all()
            if self._starting:
                return  # connect() sees it at its next step and takes down what there is by then.
        self._take_down()

    def _take_down(self) -> None:
        """Runs once: in end(), or at the end of connect() when the call ended during that."""
        connection, thread_id = self._connection, self._thread_id
        if connection and thread_id:
            for method, extra in (
                ("thread/realtime/stop", {}),
                ("turn/interrupt", {"turnId": self._turn_id}),
                ("thread/unsubscribe", {}),
            ):
                if method == "turn/interrupt" and not self._turn_id:
                    continue
                try:
                    connection.request(method, {"threadId": thread_id, **extra}, 10)
                except (RpcFailed, ToolError):
                    pass  # Already over on that side.
            connection.watch(thread_id, None)
        if connection and self._measurement:
            self.quota = self._measurement.finish(connection)
            self._measurement = None
        else:
            self.quota = {"status": "not_started"}
        # The page needs a moment to read that it is over and to hang up.
        later = threading.Timer(5.0, self.close)
        later.daemon = True
        later.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _watch_clock(self) -> None:
        while self.status != "ended":
            time.sleep(1)
            if self.status == "waiting":
                if not self._taken and time.time() - self.created > _NEVER_OPENED_S:
                    self.end("Nobody started it within 10 minutes.")
            elif time.time() - self.started_at > self.max_seconds:
                self.end("It reached its time limit.")
            elif time.monotonic() - self._seen > _PAGE_GONE_S:
                self.end("The page was closed.")

    # -- what others may see --

    def state(self) -> dict[str, Any]:
        seconds = (self.ended_at or time.time()) - self.started_at if self.started_at else 0
        return {
            "status": self.status,
            "reason": self.reason,
            "seconds": int(seconds),
            "limit": self.max_seconds,
            "account": self._shown_account,
            "relays": self._voice is not None,
            "lines": [{"role": x["role"], "text": x["text"]} for x in self.lines],
        }

    def heard(self, events: Any) -> list[dict[str, Any]]:
        """What the page heard on the call, answered with what it should say there."""
        if self._voice is None or self.status != "talking" or not isinstance(events, list):
            return []
        return self._voice.heard(events)

    def transcript(self) -> str:
        names = {"user": "User", "assistant": "ChatGPT"}
        said = [(names.get(x["role"], x["role"]), x["text"].strip()) for x in self.lines]
        return "\n".join(f"{who}: {words}" for who, words in said if words)


def _handler(call: LiveCall) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = 60

        def log_message(self, *args: Any) -> None:
            pass

        def _reply(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "connect-src 'self'; media-src blob: mediastream:; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value: Any, code: int = 200) -> None:
            self._reply(code, json.dumps(value).encode(), "application/json")

        def _path(self) -> Optional[str]:
            """What was asked for, or None for a stranger: another site or a guessed address."""
            host = call.origin.split("//")[1]
            origin = self.headers.get("Origin")
            token, _, rest = self.path.lstrip("/").partition("/")
            known = hmac.compare_digest(token.encode(), call._token.encode())
            if self.headers.get("Host") != host or origin not in (None, call.origin) or not known:
                self._reply(404, b"Not found", "text/plain")
                return None
            call._seen = time.monotonic()
            return rest

        def do_GET(self) -> None:
            path = self._path()
            if path == "":
                with open(_PAGE, "rb") as handle:
                    self._reply(200, handle.read(), "text/html; charset=utf-8")
            elif path == "state":
                self._json(call.state())
            elif path is not None:
                self._reply(404, b"Not found", "text/plain")

        def do_POST(self) -> None:
            path = self._path()
            if path is None:
                return
            size = int(self.headers.get("Content-Length") or 0)
            if self.headers.get("Origin") != call.origin or not 0 <= size <= _MAX_OFFER:
                self._reply(403, b"Refused", "text/plain")
                return
            body = self.rfile.read(size)
            if path == "offer":
                try:
                    self._json({"sdp": call.connect(body.decode("utf-8", "replace"))})
                except ToolError as exc:
                    self._json({"error": str(exc)}, 502)
            elif path == "heard":
                try:
                    self._json(call.heard(json.loads(body)))
                except ValueError:
                    self._reply(400, b"Not JSON", "text/plain")
            elif path == "end":
                call.end("The user ended it.")
                self._json(call.state())
            else:
                self._reply(404, b"Not found", "text/plain")

    return Handler


def open_in_browser(url: str) -> bool:
    """Open the page without letting the opener write into the MCP server's own output."""
    try:
        if os.name == "nt":
            os.startfile(url)  # type: ignore[attr-defined]
            return True
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        quiet = subprocess.DEVNULL
        done = subprocess.run([opener, url], stdin=quiet, stdout=quiet, stderr=quiet, timeout=10)
        return done.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
