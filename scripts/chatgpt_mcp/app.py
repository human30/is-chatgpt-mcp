"""Puts the server together."""

from __future__ import annotations

import os
import re

from . import __version__
from .accounts import Accounts
from .codex import Settings
from .mcp_stdio import Server
from .tools import Toolbox, build

NAME = "is-chatgpt-mcp"
INSTRUCTIONS = """\
ChatGPT tools: ask ChatGPT models, search the web, make and edit images, transcribe recordings, \
decide, review or change code, talk live, and see the plan's limits. Everything runs in the user's \
own signed-in Codex client and uses their ChatGPT plan, never an API key.
- Read-only tools (chatgpt_ask, chatgpt_review_code, chatgpt_code_task with access=read) are \
ready to use directly for second opinions, reviews, or parallel research when helpful. Tools \
marked USES THE PLAN'S LIMIT take from it; check chatgpt_usage and ask before a large batch, \
more than ~5 images, or access=edit file changes.
- chatgpt_ask accepts local UTF-8 text/code file paths in files so you do not have to paste large \
files into the prompt. chatgpt_code_task supports opt-in network=true and web=true when live CLI \
or web lookups are needed.
- chatgpt_workspace is exclusively for user-operated app controls. Do not invoke it as an agent.
- A call that takes too long returns a job_id; fetch it with chatgpt_job_status and never start \
the same thing twice.
- Files go in and out as absolute paths on this computer. Pass save_to to put results in the \
user's workspace.
- Pin a named account with account. Only use account_order for a user-approved list for new jobs. \
The server checks included quota before dispatch. Never retry a refused job on another account.
- service_tier=fast requests priority for one job and can use more quota. Report quota deltas in \
percentage points; an unchanged reading does not prove zero consumption.
- The plan has no text to speech, no embeddings, no video and no Decisions API for other programs, \
so there are no tools for them."""


def _redact(value: str) -> str:
    return re.sub(r"(?i)(bearer\s+|\bsk-|\beyJ)[\w.\-]{8,}", r"\1[hidden]", value)


def main() -> None:
    settings = Settings(os.environ)
    box = Toolbox(Accounts(settings))
    server = Server(NAME, NAME, __version__, INSTRUCTIONS, build(box), redact=_redact)
    server.log(f"ready, version {__version__}, results go to {settings.output_dir}")
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        box.close()
