"""Puts the server together."""

from __future__ import annotations

import os
import re

from . import __version__
from .accounts import Accounts
from .codex import Settings
from .mcp_stdio import Server
from .tools import Toolbox, build

INSTRUCTIONS = """\
ChatGPT tools: ask ChatGPT models, search the web, make and edit images, transcribe recordings, \
decide, review or change code, talk live, and see the plan's limits. Everything runs in the user's \
own signed-in Codex client and uses their ChatGPT plan, never an API key.
- Tools marked USES THE PLAN'S LIMIT take from it. Look at chatgpt_usage and tell the user before \
a large batch.
- A call that takes too long returns a job_id; fetch it with chatgpt_job_status and never start \
the same thing twice.
- Files go in and out as absolute paths on this computer. Pass save_to to put results in the \
user's workspace.
- Several ChatGPT accounts can be registered with chatgpt_add_account. Use another one only when \
the user names it. When a limit is used up, say so and when it resets, and stop there: OpenAI \
forbids getting around limits.
- The plan has no text to speech, no embeddings, no video and no Decisions API for other programs, \
so there are no tools for them."""


def _redact(value: str) -> str:
    return re.sub(r"(?i)(bearer\s+|\bsk-|\beyJ)[\w.\-]{8,}", r"\1[hidden]", value)


def main() -> None:
    settings = Settings(os.environ)
    box = Toolbox(Accounts(settings))
    server = Server("chatgpt", "ChatGPT", __version__, INSTRUCTIONS, build(box), redact=_redact)
    server.log(f"ready, version {__version__}, results go to {settings.output_dir}")
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        box.close()
