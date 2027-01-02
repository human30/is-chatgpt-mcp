"""A stand-in for the servers that Codex talks to, for the accounts that do without Codex.

Nobody documents the real ones. What this one takes and answers follows the public source of the
Codex CLI, and it turns away whatever that source never sends. So a test that passes here shows
that the requests are as meant, and not that ChatGPT takes them.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse

from fake_chatgpt import ANSWER_SDP, png

CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
MODELS = [
    {"slug": "gpt-big", "display_name": "GPT Big", "visibility": "list",
     "input_modalities": ["text", "image", "audio"],
     "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]},
    {"slug": "gpt-6-luna", "display_name": "GPT-6 Luna", "visibility": "list",
     "input_modalities": ["text", "image"]},
]  # fmt: skip
PICTURE = {"prompt", "background", "model", "quality", "size"}
# What Codex sends with a question, and with one that may search the web.
QUESTION = {"model", "input", "store", "stream", "tools", "reasoning", "text", "service_tier"}
WEB = {"type": "web_search", "external_web_access": True}


def _jwt(claims):
    parts = ({"alg": "RS256", "typ": "JWT"}, claims, {"made": "up"})
    raw = [base64.urlsafe_b64encode(json.dumps(p).encode()).rstrip(b"=").decode() for p in parts]
    return ".".join(raw)


class FakeBackend:
    def __init__(self, openai):
        self.openai = openai
        self.who, self.refuses = "a", False  # The user in front of the sign-in page.
        self.seen, self.sounds = [], []
        self.answers = []  # For /codex/responses, like those of FakeOpenAI.
        self.failures = []  # (path, status, body) for the next request to that path.
        self.used, self.credits = 12, False
        self.reset_at = int(time.time()) + 600
        self.pictures = 0
        self.hears = "Good morning."
        self.pick_up = lambda offer: ANSWER_SDP
        self.refreshed, self.revoked = 0, []
        self._codes, self._access, self._refresh = {}, {}, {}

    def secrets(self):
        return [*self._access, *self._refresh, *self._codes]

    def turn_down_tokens(self):
        self._access.clear()

    def sign_everyone_out(self):
        self._access.clear()
        self._refresh.clear()

    # -- signing in --

    def page(self, request):
        """The sign-in page that names Codex, with a user who decides at once."""
        asked = {name: v[0] for name, v in parse_qs(urlparse(request.path).query).items()}
        assert asked["client_id"] == CLIENT_ID and asked["response_type"] == "code"
        assert asked["originator"] == "is-chatgpt-mcp"  # Never Codex's own name.
        assert asked["scope"] == "openid profile email offline_access"
        assert asked["prompt"] == "select_account"
        assert re.fullmatch(r"http://127\.0\.0\.1:\d+/auth/callback", asked["redirect_uri"])
        back = {"state": asked["state"]}
        if self.refuses:
            back.update(error="access_denied", error_description="The user said no.")
        else:
            back["code"] = code = secrets.token_hex(8)
            self._codes[code] = {**asked, "who": self.who}
        request.reply(302, {}, Location=f"{asked['redirect_uri']}?{urlencode(back)}")

    def sign_in(self, request, raw):
        kind = request.headers["Content-Type"]
        if request.path == "/oauth/revoke":
            assert kind == "application/json"
            self.revoked.append(json.loads(raw)["token"])
            self._refresh.pop(self.revoked[-1], None)
            request.reply(200, {})
            return
        if kind == "application/json":
            form = json.loads(raw)
            assert form["grant_type"] == "refresh_token"
            who = self._refresh.pop(form["refresh_token"], None)
            if not who or form["client_id"] != CLIENT_ID:
                error = {"code": "refresh_token_reused", "message": "Used before."}
                request.reply(401, {"error": error})
                return
            self.refreshed += 1
            request.reply(200, self.tokens(who))
            return
        form = {name: values[0] for name, values in parse_qs(raw.decode()).items()}
        known = self._codes.pop(form["code"], None)
        proof = hashlib.sha256(form["code_verifier"].encode()).digest()
        proof = base64.urlsafe_b64encode(proof).rstrip(b"=").decode()
        if not known or proof != known["code_challenge"] or "resource" in form or any(
            form[name] != known[name] for name in ("client_id", "redirect_uri")
        ):
            request.reply(400, {"error": "invalid_grant", "error_description": "No such code."})
            return
        request.reply(200, self.tokens(known["who"]))

    def tokens(self, who):
        about = {"chatgpt_plan_type": "pro", "chatgpt_account_id": f"acc-{who}"}
        now = int(time.time())
        claims = {"email": f"{who}-person@example.com", "https://api.openai.com/auth": about,
                  "iat": now, "exp": now + 864000, "jti": secrets.token_hex(8)}  # fmt: skip
        access, refresh = _jwt(claims), f"rt.1.{secrets.token_hex(16)}"
        self._access[access] = self._refresh[refresh] = who
        return {"id_token": _jwt(claims), "access_token": access, "refresh_token": refresh}

    # -- requests --

    def handle(self, request, raw):
        token = (request.headers.get("Authorization") or "").replace("Bearer ", "")
        who = self._access.get(token)
        path = request.path[len("/backend-api") :]
        if request.headers.get("originator") != "is-chatgpt-mcp" or not (
            request.headers["User-Agent"].startswith("is-chatgpt-mcp/")
        ):
            request.reply(403, {"detail": "Who are you?"})
        elif not who:
            request.reply(401, {"detail": "Could not parse your authentication token."})
        elif request.headers.get("ChatGPT-Account-ID") != f"acc-{who}":
            request.reply(403, {"detail": "Wrong account."})
        elif self.failures and path.startswith(self.failures[0][0]):
            request.reply(*self.failures.pop(0)[1:])
        elif path == "/wham/usage":
            request.reply(200, self.usage(who))
        elif path == "/codex/models?client_version=99.0.0":
            request.reply(200, {"models": MODELS})
        elif path == "/transcribe":
            self.transcribe(request, raw, who)
        elif path.startswith("/codex/") and raw:
            self.seen.append((path, json.loads(raw), who))
            getattr(self, path.split("?")[0].split("/")[2])(request, path, self.seen[-1][1], who)
        else:
            request.reply(404, {"detail": "Not Found"})

    def sent(self, path):
        return [body for where, body, _ in list(self.seen) if path in where]

    def usage(self, who):
        full = self.used >= 100
        window = {"used_percent": self.used, "limit_window_seconds": 18000,
                  "reset_after_seconds": 600, "reset_at": self.reset_at}  # fmt: skip
        week = {**window, "used_percent": 40, "limit_window_seconds": 604800}
        limit = {"allowed": not full, "limit_reached": full, "primary_window": window,
                 "secondary_window": week}  # fmt: skip
        money = {"has_credits": self.credits, "unlimited": False, "balance": "12.50"}
        extra = {"limit_name": "GPT-Spark", "metered_feature": "spark", "rate_limit": limit}
        return {"account_id": f"acc-{who}", "plan_type": "pro", "rate_limit": limit,
                "credits": money, "additional_rate_limits": [extra], "spend_control": None,
                "rate_limit_reached_type": None}  # fmt: skip

    def transcribe(self, request, raw, who):
        edge = request.headers["Content-Type"].split("multipart/form-data; boundary=")[1]
        start, sound, end = raw.split(b"\r\n\r\n", 1)[0], raw, f"\r\n--{edge}--\r\n".encode()
        assert raw.startswith(f"--{edge}\r\n".encode()) and raw.endswith(end)
        sound = raw[len(start) + 4 : -len(end)]
        self.sounds.append((start.decode().split("\r\n", 1)[1], sound))
        request.reply(200, {"text": self.hears})

    def images(self, request, path, body, who):
        wanted = PICTURE | ({"images"} if path.endswith("/edits") else set())
        if set(body) != wanted or not request.headers.get("x-codex-image-turn-id"):
            request.reply(400, {"error": {"message": f"Wrong fields: {sorted(body)}"}})
            return
        assert all(i["image_url"].startswith("data:image/") for i in body.get("images", ()))
        self.openai.hold.wait(30)
        self.pictures += 1
        picture = base64.b64encode(png(self.pictures)).decode()
        request.reply(200, {"created": 1, "data": [{"b64_json": picture}], "size": "1024x1024"})

    def realtime(self, request, path, body, who):
        assert path == "/codex/realtime/calls?intent=quicksilver&architecture=avas"
        assert request.headers["OpenAI-Alpha"] == "quicksilver=v2"
        assert set(body) == {"sdp", "session"}
        answer = self.pick_up(body["sdp"])
        if not answer:
            request.reply(403, {"error": {"message": "No voice on this plan."}})
            return
        request.reply(201, answer.encode(), Location="/v1/live/rtc_1234",
                      **{"Content-Type": "application/sdp"})  # fmt: skip

    def responses(self, request, path, body, who):
        for item in body["input"]:
            kinds = ("output_text",) if item["role"] == "assistant" else (
                "input_text", "input_image", "input_audio")  # fmt: skip
            assert item["type"] == "message" and {p["type"] for p in item["content"]} <= {*kinds}
        assert [item["role"] for item in body["input"]].index("developer") == 0  # The rules.
        assert set(body) <= QUESTION and body.get("tools", [WEB]) == [WEB]
        assert body["store"] is False and body["stream"] is True
        self.openai.stream(request, self.answers)
