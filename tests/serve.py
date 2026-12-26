"""Starts the real server, with Codex pointed at the test's own model provider."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

from chatgpt_mcp import app, codex

codex.PROVIDER = "mock"
app.main()
