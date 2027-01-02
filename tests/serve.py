"""Starts the real server, with Codex and the sign-in pointed at the test's own servers."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

from chatgpt_mcp import accounts, app, backend, codex, direct, sign_in

codex.PROVIDER = "mock"
codex._KEPT_ENV |= {name for name in os.environ if name.startswith("CODEX_")}
accounts.first_settings = lambda home: os.environ.get("TEST_SETTINGS", "")
if "TEST_NO_CODEX" in os.environ:
    codex._extra_path = list
    os.environ["PATH"] = ""
# Nothing here may reach the real OpenAI, whatever a test forgets.
sign_in.ISSUER = os.environ.get("TEST_OPENAI", "http://127.0.0.1:9")
sign_in._PORTS = tuple(int(p) for p in os.environ.get("TEST_PORTS", "0").split(","))
direct.API = sign_in.ISSUER + "/v1"
backend.SITE = sign_in.ISSUER + "/backend-api"
direct._PAUSES = (0.05, 0.05)
app.main()
