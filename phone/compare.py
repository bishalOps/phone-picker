"""Does the app answer like the server that all our scores come from?

    python3 phone/compare.py log.txt http://127.0.0.1:8080
"""
import json
import sys
import urllib.request
from pathlib import Path

log, url = Path(sys.argv[1]).read_text(encoding="utf-8"), sys.argv[2]
data = json.loads((Path(__file__).parent / "App" / "cases.json").read_text(encoding="utf-8"))


def post(path: str, body: dict) -> dict:
    ask = urllib.request.Request(url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(ask, timeout=300))


system = data["before"].removeprefix("<|im_start|>system\n").removesuffix("<|im_end|>\n<|im_start|>user\n")
first = data["cases"][0]
messages = lambda c: [{"role": "system", "content": system}, {"role": "user", "content": f"Request: {c['say']}{c['rest']}"}]    # noqa: E731
same = post("/apply-template", {"messages": messages(first)})["prompt"] == data["before"] + f"Request: {first['say']}{first['rest']}" + data["after"]
print("The app's prompt is the server's:", same)

mine: dict[str, list[str]] = {}
for line in log.splitlines():
    if line.startswith("PICK "):
        _, say, answer = [p.strip() for p in line.split(" | ")] if line.count(" | ") == 2 else (None, None, None)
        if say:
            mine.setdefault(say, []).append(answer)
agree = right = asked = 0
for c in data["cases"]:
    schema = {"type": "object", "properties": {"choice": {"type": "string", "enum": c["allowed"]}}, "required": ["choice"], "additionalProperties": False}
    r = post("/v1/chat/completions", {"messages": messages(c), "temperature": 0, "max_tokens": 120,
                                      "response_format": {"type": "json_schema", "json_schema": {"name": "next_step", "strict": True, "schema": schema}}})
    server = json.loads(r["choices"][0]["message"]["content"])["choice"]
    if c["say"] not in mine:
        print("not asked | ", c["say"], "| server:", server)
        continue
    asked += 1
    ok = set(mine[c["say"]]) == {server}
    agree += ok
    right += server in c["right"]
    print("same" if ok else "DIFFERENT", "|", c["say"], "| server:", server, "| app:", mine.get(c["say"]))
print(f"{agree} of {asked} the same. The server has {right} of them right.")
