"""The real server and the real Codex client, with a stand-in for ChatGPT behind them."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unittest

from fake_chatgpt import FakeChatGPT, find_codex
from stdio_client import Client

SERVE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "serve.py")


@unittest.skipUnless(
    find_codex() or os.environ.get("CI"), "needs the Codex CLI: npm install -g @openai/codex"
)
class CodexCase(unittest.TestCase):
    def setUp(self):
        self.folder = os.path.realpath(tempfile.mkdtemp(prefix="chatgpt-mcp-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.fake = FakeChatGPT()
        self.addCleanup(self.fake.close)
        self.home = self.fake.codex_home(os.path.join(self.folder, "codex"))
        self.client = self.start()

    def start(self, **env):
        settings = {
            "CHATGPT_MCP_CODEX": find_codex(),
            "CODEX_HOME": self.home,
            "PLUGIN_DATA": os.path.join(self.folder, "data"),
            "CHATGPT_MCP_ACCOUNTS_DIR": os.path.join(self.folder, "accounts"),
            "TEST_SETTINGS": self.fake.settings(),
            **self.fake.environment(),
            **env,
        }
        client = Client({k: v for k, v in settings.items() if v is not None}, server=SERVE)
        self.addCleanup(client.close)
        return client

    def file(self, name, raw):
        path = os.path.join(self.folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(raw)
        return path

    def read(self, path):
        with open(path, "rb") as handle:
            return handle.read()

    def answer(self, name, arguments, client=None):
        """The text and the facts of a call that must succeed."""
        result = (client or self.client).call(name, arguments, 40)
        self.assertFalse(result["isError"], result)
        said, facts = result["content"]
        return said["text"], json.loads(facts["text"])

    def reach(self, request):
        """The names of all tools the model could use in a request."""
        names = {tool["name"] for tool in request.get("tools") or []}
        for item in request["input"]:
            for space in item["tools"] if item["type"] == "additional_tools" else ():
                for tool in space.get("tools", ()):
                    names |= {tool["name"], *re.findall(r"### `(\w+)`", tool["description"])}
        return names
