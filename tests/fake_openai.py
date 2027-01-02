"""A stand-in for OpenAI's sign-in and its Responses API, as documented for open-source apps.

It is as strict as https://developers.openai.com/siwc/token-sharing-open-source says the real one
is: codes and refresh tokens work once, and requests with anything unsupported are turned away.
The people, tokens and the signing key are made up when a test starts.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import ProxyHandler, Request, build_opener

from fake_backend import FakeBackend

RESOURCE = "https://api.openai.com/v1"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
UNSUPPORTED = (
    "background", "conversation", "max_output_tokens", "max_tool_calls", "metadata", "moderation",
    "multi_agent", "previous_response_id", "prompt", "prompt_cache_retention",
    "safety_identifier", "temperature", "top_logprobs", "top_p", "truncation", "user",
)  # fmt: skip
MODELS = [
    {"slug": "gpt-big", "display_name": "GPT Big", "visibility": "list",
     "input_modalities": ["text", "image", "audio"],
     "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]},
    {"slug": "gpt-hidden", "display_name": "Hidden", "visibility": "hide"},
    {"slug": "gpt-6-luna", "display_name": "GPT-6 Luna", "visibility": "list",
     "input_modalities": ["text"], "service_tiers": [{"id": "priority"}]},
    {"slug": "gpt-plain", "display_name": "Only what is documented", "visibility": "list"},
]  # fmt: skip


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _prime(bits):
    small = [n for n in range(3, 2000) if all(n % d for d in range(2, int(n**0.5) + 1))]
    while True:
        n = secrets.randbits(bits) | (3 << (bits - 2)) | 1
        if any(n % p == 0 for p in small):
            continue
        d, r = n - 1, 0
        while d % 2 == 0:
            d, r = d // 2, r + 1
        for _ in range(8):
            x = pow(secrets.randbelow(n - 3) + 2, d, n)
            if x in (1, n - 1):
                continue
            if not any((x := x * x % n) == n - 1 for _ in range(r - 1)):
                break
        else:
            return n


@functools.lru_cache
def signing_key():
    while True:
        p, q = _prime(1024), _prime(1024)
        if p != q and (p - 1) % 65537 and (q - 1) % 65537:
            return p * q, pow(65537, -1, (p - 1) * (q - 1))


def signed(claims, kid="k1", alg="RS256"):
    modulus, private = signing_key()
    parts = ({"alg": alg, "typ": "JWT", "kid": kid}, claims)
    message = ".".join(_b64(json.dumps(part).encode()) for part in parts)
    block = bytes.fromhex("3031300d060960864801650304020105000420")
    block += hashlib.sha256(message.encode()).digest()
    block = b"\x00\x01" + b"\xff" * (256 - len(block) - 3) + b"\x00" + block
    seal = pow(int.from_bytes(block, "big"), private, modulus).to_bytes(256, "big")
    return f"{message}.{_b64(seal)}"


def says(words, *pages, phase=None):
    notes = [{"type": "url_citation", "url": page, "title": "A page"} for page in pages]
    content = [{"type": "output_text", "text": words, "annotations": notes}]
    return {"type": "message", "role": "assistant", "id": "m1", "content": content, "phase": phase}


class FakeOpenAI:
    def __init__(self):
        self.answers, self.seen, self.refreshed, self.revoked = [], [], 0, []
        self.failures = []  # (status, body) for the next Responses requests.
        self.broken = 0  # A status with which the sign-in service answers everything.
        self.hold = threading.Event()
        self.hold.set()
        self.hung_up = threading.Event()
        self.seconds = 3600  # How long an access token works.
        self.scope = SCOPES
        self.claims = {}  # Changes to the ID tokens.
        self.redirect_to = ""
        self.backend = FakeBackend(self)
        self._codes, self._access, self._refresh, self._clients = {}, {}, {}, {}
        self._lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def reply(self, code, body, **headers):
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(code)
                for name, value in {"Content-Type": "application/json", **headers}.items():
                    self.send_header(name, value)
                self.send_header("x-request-id", "req_made_up")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except OSError:
                    pass  # Nobody waits for this any more.

            def do_GET(self):
                modulus, _ = signing_key()
                here = fake.address
                if self.path == "/.well-known/openid-configuration":
                    self.reply(200, {"jwks_uri": f"{here}/.well-known/jwks.json",
                                     "revocation_endpoint": f"{here}/api/accounts/oauth/revoke"})
                elif self.path == "/.well-known/jwks.json":
                    key = {"kty": "RSA", "kid": "k1", "use": "sig", "e": "AQAB",
                           "n": _b64(modulus.to_bytes(256, "big"))}  # fmt: skip
                    self.reply(200, {"keys": [{"kty": "EC", "kid": "k0"}, key]})
                elif self.path == "/v1/models":
                    if fake.who(self):
                        self.reply(200, {"models": MODELS})
                elif self.path.startswith("/oauth/authorize?"):
                    fake.backend.page(self)
                elif self.path.startswith("/backend-api/"):
                    fake.backend.handle(self, b"")
                else:
                    self.reply(404, {"detail": "unknown"})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/v1/responses":
                    fake.respond(self, json.loads(raw))
                    return
                if self.path.startswith("/oauth/"):
                    fake.backend.sign_in(self, raw)
                    return
                if self.path.startswith("/backend-api/"):
                    fake.backend.handle(self, raw)
                    return
                form = {name: values[0] for name, values in parse_qs(raw.decode()).items()}
                if self.path == "/api/accounts/oauth/token":
                    self.reply(*fake.exchange(form))
                elif self.path == "/api/accounts/oauth/revoke":
                    fake.revoked.append(form["token"])
                    fake._refresh.pop(form["token"], None)
                    self.reply(fake.broken or 200, {})
                else:
                    self.reply(404, {"detail": "unknown"})

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *args):
                pass  # A client that hung up is what some tests want.

        self.server = Server(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.hold.set()
        self.server.shutdown()
        self.server.server_close()

    # -- the sign-in page --

    def asked(self, page):
        return {name: values[0] for name, values in parse_qs(urlparse(page).query).items()}

    def approve(self, page, who, language="en", **changes):
        """What the browser does once ``who`` signed in and allowed it: ``(status, page)``."""
        if "/api/accounts/" not in page:
            self.backend.who = who
            return self.visit(page, language)
        asked = self.asked(page)
        assert asked["response_type"] == "code" and asked["code_challenge_method"] == "S256"
        assert asked["resource"] == RESOURCE and asked["scope"] == SCOPES
        client_id = asked["client_id"]
        if client_id == "dynamic_agent_client":
            assert asked["agent_name_hint"] and asked["ext_agent_host_id"].startswith("urn:uuid:")
            client_id = f"oaiapp_{secrets.token_hex(6)}"
            self._clients[client_id] = who
        else:
            assert "agent_name_hint" not in asked and client_id in self._clients
        code = secrets.token_hex(8)
        self._codes[code] = {**asked, "client_id": client_id, "who": who}
        back = {"code": code, "scope": self.scope, "state": asked["state"], "client_id": client_id,
                "iss": self.address, **changes}  # fmt: skip
        query = urlencode({name: value for name, value in back.items() if value is not None})
        return self.visit(f"{asked['redirect_uri']}?{query}", language)

    @staticmethod
    def visit(page, language="en"):
        """Open an address as the browser does, which follows every redirect."""
        request = Request(page, headers={"Accept-Language": language})
        try:
            with build_opener(ProxyHandler({})).open(request, timeout=20) as answer:
                return answer.status, answer.read().decode()
        except HTTPError as exc:
            return exc.code, exc.read().decode()

    def exchange(self, form):
        if self.broken:
            return self.broken, {}
        if form.get("resource") != RESOURCE:
            return 400, {"error": "invalid_target"}
        if form["grant_type"] == "refresh_token":
            with self._lock:
                known = self._refresh.pop(form["refresh_token"], None)
            if not known or known["client_id"] != form["client_id"]:
                return 400, {"error": {"code": "refresh_token_reused", "message": "Used before."}}
            self.refreshed += 1
            return 200, self.tokens(known)
        known = self._codes.pop(form["code"], None)
        proof = _b64(hashlib.sha256(form["code_verifier"].encode()).digest())
        if not known or proof != known["code_challenge"] or any(
            form[name] != known[name] for name in ("client_id", "redirect_uri")
        ):
            return 400, {"error": "invalid_grant", "error_description": "No such code."}
        who = known["who"]
        now = int(time.time())
        claims = {"iss": self.address, "aud": [known["client_id"]], "sub": f"user-{who}",
                  "email": f"{who}-person@example.com", "nonce": known["nonce"], "iat": now,
                  "exp": now + 600, **self.claims}  # fmt: skip
        return 200, {**self.tokens(known), "id_token": signed(claims)}

    def tokens(self, known):
        access, refresh = f"at-{secrets.token_hex(16)}", f"rt-{secrets.token_hex(16)}"
        self._access[access] = {"who": known["who"], "ends": time.time() + self.seconds}
        self._refresh[refresh] = known
        return {"access_token": access, "refresh_token": refresh, "token_type": "Bearer",
                "expires_in": self.seconds, "scope": self.scope}  # fmt: skip

    def turn_down_tokens(self):
        """Every access token stops working, as after a change on OpenAI's side."""
        self._access.clear()

    def sign_everyone_out(self):
        self._access.clear()
        self._refresh.clear()

    def secrets(self):
        return [*self._access, *self._refresh, *self._codes, *self.backend.secrets()]

    # -- the API --

    def who(self, request):
        token = (request.headers.get("Authorization") or "").replace("Bearer ", "")
        known = self._access.get(token)
        if not known or known["ends"] < time.time():
            request.reply(401, {"detail": "The signed identity was not accepted."})
            return ""
        return known["who"]

    def respond(self, request, body):
        who = self.who(request)
        if not who:
            return
        if self.redirect_to:
            request.reply(307, {}, Location=self.redirect_to)
            return
        if self.failures:
            request.reply(*self.failures.pop(0))
            return
        bad = [name for name in UNSUPPORTED if name in body]
        bad += [t["type"] for t in body.get("tools") or [] if t["type"] != "web_search"]
        for item in body["input"]:
            bad += [item["role"]] if item["role"] not in ("user", "assistant", "developer") else []
            parts = item["content"] if isinstance(item["content"], list) else []
            allowed = ("input_text", "input_image", "input_file")
            bad += [part["type"] for part in parts if part["type"] not in allowed]
        if bad or body.get("store") is not False or body.get("stream") is not True:
            error = {"code": "subscription_sharing_unsupported_capability", "param": bad[:1],
                     "message": "Not supported."}  # fmt: skip
            request.reply(400, {"error": error})
            return
        self.seen.append((who, body))
        self.stream(request, self.answers)

    def stream(self, request, answers):
        request.send_response(200)
        request.send_header("Content-Type", "text/event-stream")
        request.send_header("Transfer-Encoding", "chunked")
        request.end_headers()

        def tell(event):
            raw = f"event: {event.get('type')}\r\ndata: {json.dumps(event)}\r\n\r\n".encode()
            for half in (raw[: len(raw) // 2], raw[len(raw) // 2 :]):  # Cut anywhere.
                request.wfile.write(f"{len(half):x}\r\n".encode() + half + b"\r\n")
                request.wfile.flush()

        turn = answers.pop(0) if answers else [says("Hello from the fake.")]
        try:
            tell({"type": "response.created", "response": {"id": "r1"}})
            for item in turn:
                if item == "break":
                    request.close_connection = True
                    return
                if item == "hold":
                    request.connection.settimeout(0.05)
                    while not self.hold.is_set():
                        try:
                            if not request.connection.recv(1):
                                self.hung_up.set()
                                return
                        except socket.timeout:
                            pass
                        except OSError:
                            self.hung_up.set()
                            return
                elif str(item.get("type")).startswith(("response.", "error")):
                    tell(item)
                else:
                    tell({"type": "response.output_item.added", "item": {"type": item["type"]}})
                    if item["type"] == "message":
                        for part in item["content"]:
                            tell({"type": "response.output_text.delta", "delta": part["text"]})
                    tell({"type": "response.output_item.done", "item": item})
            usage = {"input_tokens": 10, "output_tokens": 5}
            tell({"type": "response.completed", "response": {"id": "r1", "usage": usage}})
            request.wfile.write(b"0\r\n\r\n")
        except OSError:
            self.hung_up.set()
