"""Stands in for `iphone-control mcp`. Serves the screens named on the command line, in order."""
import json
import sys
from pathlib import Path

screens = [Path(p).read_text(encoding="utf-8").rstrip() for p in sys.argv[1:]]
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        result = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": "fake", "version": "0"}}
    elif screens:
        result = {"content": [{"type": "text", "text": screens.pop(0)}]}
    else:
        result = {"content": [{"type": "text", "text": "No device connected"}], "isError": True}
    print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {}}), flush=True)
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)
