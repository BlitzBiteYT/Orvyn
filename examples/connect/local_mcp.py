"""Offline word-count tool for the Orvyn stdio example. Reads JSON lines only."""

import json
import sys

for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    if msg["method"] == "initialize":
        result = {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "words", "version": "1"},
        }
    elif msg["method"] == "tools/list":
        result = {
            "tools": [
                {
                    "name": "count",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"text": {"type": "string", "maxLength": 2000}},
                        "required": ["text"],
                        "additionalProperties": False,
                    },
                    "annotations": {"readOnlyHint": True},
                }
            ]
        }
    else:
        value = len(msg["params"]["arguments"]["text"].split())
        result = {"content": [{"type": "text", "text": str(value)}]}
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
