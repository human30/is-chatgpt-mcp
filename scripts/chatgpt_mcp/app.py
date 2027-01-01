"""Puts the server together."""

from __future__ import annotations

import json
import os
import re
import sys

from . import __version__
from .accounts import Accounts
from .codex import NoCodex, Settings, find_codex
from .mcp_stdio import Call, Server, ToolError
from .tools import Toolbox, build

NAME = "is-chatgpt-mcp"
INSTRUCTIONS = """\
ChatGPT tools: ask ChatGPT models, search the web, make and edit images, transcribe recordings, \
decide, review or change code, talk live, and see the plan's limits. Everything runs on the user's \
own ChatGPT sign-in and uses their ChatGPT plan, never an API key.
- There are two ways to sign in. With the Codex CLI everything here works. Without it, \
chatgpt_add_account signs in through the browser, which covers chatgpt_ask (with pictures, text \
files and web) and chatgpt_decide. The other tools say so when they miss Codex.
- Read-only tools (chatgpt_ask, chatgpt_review_code, chatgpt_code_task with access=read) are \
ready to use directly for second opinions, reviews, or parallel research when helpful. Tools \
marked USES THE PLAN'S LIMIT take from it; check chatgpt_usage and ask before a large batch, \
more than ~5 images, or access=edit file changes.
- Prefer the default model (gpt-6.3-astra; omit model) instead of switching to smaller/older \
models, and tune reasoning_effort to the task (low for quick questions, medium for normal work, \
high/xhigh for deep reasoning or code reviews).
- chatgpt_ask accepts local UTF-8 text/code file paths in files so you do not have to paste large \
files into the prompt. chatgpt_code_task supports opt-in network=true and web=true when live CLI \
or web lookups are needed.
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
    return re.sub(r"(?i)(bearer\s+|\bsk-|\beyJ|\brt[_.])[\w.\-]{8,}", r"\1[hidden]", value)


def doctor() -> int:
    """Zero-dependency CLI health check (`python3 scripts/server.py --doctor`)."""
    settings = Settings(os.environ)
    report: dict = {"version": __version__, "output_dir": settings.output_dir}
    try:
        report["codex_binary"] = find_codex(settings)
    except NoCodex:
        report["codex_binary"] = None  # Fine with an account that works without it.
    except ToolError as exc:
        report["codex_error"] = str(exc)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1
    box = Toolbox(Accounts(settings))
    try:
        report["usage"] = box.usage({}, Call())
    except ToolError as exc:
        report["usage_error"] = str(exc)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1
    finally:
        box.close()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


def main() -> None:
    if "--doctor" in sys.argv[1:]:
        raise SystemExit(doctor())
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
