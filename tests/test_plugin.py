"""The parts Antigravity reads: plugin.json, mcp_config.json and the skill."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest

from stdio_client import ROOT, Client

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from chatgpt_mcp import __version__

# From https://antigravity.google/schemas/v1/plugin.json, which allows no other field.
FIELDS = {
    "$schema", "name", "displayName", "description", "version", "disabled", "logo",
    "suggestedPrompts", "skills", "author", "homepage", "repository", "license", "keywords",
    "extensions",
}  # fmt: skip


def load(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as handle:
        return handle.read()


class PluginTest(unittest.TestCase):
    def test_manifest(self):
        manifest = json.loads(load("plugin.json"))
        self.assertLessEqual(set(manifest), FIELDS)
        self.assertRegex(manifest["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertEqual(manifest["version"], __version__)
        self.assertLessEqual(len(manifest["suggestedPrompts"]), 3)
        self.assertTrue(120 <= len(manifest["description"]) <= 160, len(manifest["description"]))

    def test_server_entry(self):
        config = json.loads(load("mcp_config.json"))
        self.assertEqual(list(config), ["mcpServers"])
        (entry,) = config["mcpServers"].values()
        self.assertTrue(os.path.isfile(entry["args"][0].replace("${PLUGIN_ROOT}", ROOT)))
        self.assertNotIn("env", entry)  # There is no key to ask for.

    def test_starts_from_a_read_only_copy(self):
        folder = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        plugin = os.path.join(folder, "plugin")
        shutil.copytree(
            os.path.join(ROOT, "scripts"),
            os.path.join(plugin, "scripts"),
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        for path, _, _ in os.walk(plugin):
            os.chmod(path, 0o555)
            self.addCleanup(os.chmod, path, 0o755)
        (entry,) = json.loads(load("mcp_config.json"))["mcpServers"].values()
        script = entry["args"][0].replace("${PLUGIN_ROOT}", plugin)
        env = {"PLUGIN_ROOT": plugin, "PLUGIN_DATA": os.path.join(folder, "data")}
        client = Client(env, server=script)
        self.addCleanup(client.close)
        self.assertEqual(len(client.request("tools/list")["result"]["tools"]), 14)
        self.assertFalse([d for d, _, _ in os.walk(plugin) if "__pycache__" in d])

    def test_skill(self):
        for folder in os.listdir(os.path.join(ROOT, "skills")):
            head = load(f"skills/{folder}/SKILL.md").split("---")[1]
            fields = dict(line.split(": ", 1) for line in head.strip().splitlines())
            self.assertEqual(fields["name"], folder)
            self.assertTrue(1 <= len(fields["description"]) <= 1024)

    def test_documents_name_only_real_tools(self):
        real = set(re.findall(r'"(chatgpt_[a-z_]+)",\n', load("scripts/chatgpt_mcp/tools.py")))
        self.assertEqual(len(real), 14)
        for name in ("README.md", "README.ko.md", "skills/chatgpt/SKILL.md"):
            named = set(re.findall(r"`(chatgpt_[a-z_]+)`", load(name)))
            self.assertEqual(named, real, name)


if __name__ == "__main__":
    unittest.main()
