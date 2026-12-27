"""Starts the real server, with Codex pointed at the test's own servers."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

from chatgpt_mcp import accounts, app, codex

codex.PROVIDER = "mock"
codex._KEPT_ENV |= {name for name in os.environ if name.startswith("CODEX_")}
accounts.first_settings = lambda home: os.environ["TEST_SETTINGS"]
app.main()
