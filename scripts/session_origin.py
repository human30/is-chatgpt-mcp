"""Antigravity PreToolUse: attach a display-only source, leaving authorization to the host."""

import json
import sys
from uuid import UUID


TOOLS = {"chatgpt_" + s for s in ("ask", "transcribe", "decide", "generate_image", "review_code", "code_task")}


def annotate(event):
    call = event["toolCall"]
    name = call["name"].replace("-", "_")
    if name in TOOLS or name in {"mcp_is_chatgpt_mcp_cli_" + t for t in TOOLS}:
        return {"origin": str(UUID(event["conversationId"]))}
    if name != "call_mcp_tool":
        return None
    args = call["args"]
    if args["ServerName"].replace("-", "_") != "is_chatgpt_mcp_cli" or args["ToolName"] not in TOOLS:
        return None
    origin = str(UUID(event["conversationId"]))
    # PreToolUse overwrite is shallow: preserve all original arguments and their wire type.
    data = args.get("Arguments")
    if data is None:
        data = {}
    nested = json.loads(data) if isinstance(data, str) else data
    if isinstance(nested, dict):
        nested["origin"] = origin
        return {"Arguments": json.dumps(nested) if isinstance(data, str) else nested}
    return None


if __name__ == "__main__":
    reply = {"decision": "allow"}
    try:
        update = annotate(json.load(sys.stdin))
        if update:
            reply["overwrite"] = update
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
        pass  # No session information: keep the original call and show unknown origin.
    print(json.dumps(reply))
