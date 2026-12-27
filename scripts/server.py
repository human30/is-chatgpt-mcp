#!/usr/bin/env python3
"""Starts the ChatGPT MCP server on stdin and stdout."""

import sys

if sys.version_info < (3, 9):
    sys.exit("is-chatgpt-mcp needs Python 3.9 or newer.")
sys.dont_write_bytecode = True  # Antigravity keeps installed plugins read-only.

from chatgpt_mcp.app import main  # noqa: E402

if __name__ == "__main__":
    main()
