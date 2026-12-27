"""python -m picker score | ask | capture"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict
from pathlib import Path

from .brain import Answer, LocalModel, WordMatch
from .eyes import EYES
from .guard import needs_approval
from .phone import Phone, PhoneError
from .pretend import lessons
from .pretend import report as lesson_report
from .rules import follow, settle, stops_left
from .score import report, score, table
from .screen import background, choices
from .where import where

HERE = Path(__file__).resolve().parent.parent


def _picker(args):
    return LocalModel(args.model, args.url, args.key, by_number=args.by_number, examples=not args.no_examples) if args.model else WordMatch()


def cmd_score(args) -> int:
    folder = Path(args.data)
    result = score(_picker(args), folder,
                   lambda s: print(f"{'ok   ' if s.ok else 'WRONG'} {s.seconds:5.2f}s  {s.say}  [{s.screen}]", flush=True),
                   eyes=args.eyes, helped=args.helped)
    print(report(result))
    if args.save:
        Path(args.save).write_text(json.dumps(
            {"picker": result.picker, "taps_right": result.taps_right, "commands": result.commands,
             "steps": [asdict(s) for s in result.steps]}, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"Saved to {args.save}")
    return 0 if result.passed else 1


def cmd_compare(args) -> int:
    """Scores one model over several sets. Falling short of the bar is a result, not a failure."""
    results = []
    for data in args.data:
        for eyes in args.eyes:
            for helped in {"off": (False,), "on": (True,), "both": (False, True)}[args.help_from_code]:
                for about in {"off": (False,), "on": (True,), "both": (False, True)}[args.app_notes]:
                    results.append(score(_picker(args), Path(data), eyes=eyes, helped=helped, about=about))
                    print(report(results[-1]), flush=True)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(table(results))
    if args.save:
        Path(args.save).write_text(json.dumps(
            [{"picker": r.picker, "data": r.data, "eyes": r.eyes, "helped": r.helped, "about": r.about, "taps_right": r.taps_right,
              "steps": [asdict(s) for s in r.steps]} for r in results], indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


def cmd_teach(args) -> int:
    """Teaches every command once on a pretend phone, then replays it as if on another day."""
    apps = dict(a.split("=", 1) for a in args.my_app)
    wrong = 0
    for data in args.data:
        got = lessons(Path(data), _picker(args), apps)
        wrong += sum(bool(x.wrong) for x in got)
        print(lesson_report(Path(data).name, _picker(args), got) + "\n", flush=True)
    return 1 if wrong else 0


def cmd_ask(args) -> int:
    """Says what it would tap on the real phone. Doesn't tap."""
    with Phone() as phone:
        _, elements = phone.look()
    options = choices(elements)
    stops = stops_left(where(args.say), args.app, [])
    picked, answer = follow(stops, options), Answer(None, 0.0)
    if picked is None:
        answer = _picker(args).pick(args.say, options, background(elements), [], where(args.say) if stops else ())
        picked = next((c for c in options if c.number == answer.number), None)
    picked = settle(args.say, options, picked, stops, args.app)
    if picked is None:
        print(f"No usable answer: {answer.raw[:200]!r}")
        return 1
    print(f"{picked.text}   ({answer.seconds:.2f} s)")
    why = needs_approval(picked.element, elements) if picked.element else None
    if why:
        print(f"This one would wait for your yes: {why}")
    return 0


def cmd_capture(args) -> int:
    """Records one command from the real phone: you say which item is right, then tap it yourself."""
    folder = Path(args.data)
    (folder / "screens").mkdir(parents=True, exist_ok=True)
    file = folder / "commands.json"
    commands = json.loads(file.read_text(encoding="utf-8")) if file.exists() else []
    if any(c["say"] == args.say for c in commands):
        print("That command is already recorded. Use different words.")
        return 1
    name = re.sub(r"[^a-z0-9]+", "-", args.say.lower()).strip("-")[:40] or "command"
    base, n = name, 2
    while any((folder / "screens").glob(f"{name}_*.txt")):
        name, n = f"{base}-{n}", n + 1
    steps: list[dict] = []
    with Phone() as phone:
        while True:
            text, elements = phone.look()
            options = choices(elements)
            print("\n" + "\n".join(f"{c.number:3}. {c.text}" for c in options))
            picked = None
            while picked is None:
                reply = input("\nRight number (or q to stop, r to read the screen again): ").strip().lower()
                if reply in ("q", "r"):
                    break
                picked = next((c for c in options if str(c.number) == reply), None)
            if reply == "r":
                continue
            if reply == "q":
                break
            screen = f"{name}_{len(steps) + 1}"
            (folder / "screens" / f"{screen}.txt").write_text(text, encoding="utf-8")
            step = {"screen": screen, "right": [picked.text] if picked.element else [picked.action.upper()]}
            if picked.element and needs_approval(picked.element, elements):
                step["risky"] = True
            steps.append(step)
            if picked.action in ("done", "ask"):
                break
            input("Now do that on your iPhone, then press Return here. ")
    if steps:
        commands.append({"app": args.app, "say": args.say, "steps": steps})
        file.write_text(json.dumps(commands, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Saved {len(steps)} steps to {folder}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="picker", description="Can a small local model pick the right button on an iPhone?")
    model = argparse.ArgumentParser(add_help=False)
    model.add_argument("--model", help="model name on your server, such as qwen3:0.6b. Without it, plain word matching runs")
    model.add_argument("--url", default="http://localhost:11434/v1", help="OpenAI-compatible server (default: Ollama)")
    model.add_argument("--key", default="", help="key for that server, if it needs one")
    model.add_argument("--by-number", action="store_true", help="make the model answer with a number, as the first version did")
    model.add_argument("--no-examples", action="store_true", help="leave out the worked examples, for a model trained on this task")
    sub = parser.add_subparsers(required=True)

    p = sub.add_parser("score", parents=[model], help="run every command and count the right picks")
    p.add_argument("--data", default=str(HERE / "sample"))
    p.add_argument("--eyes", choices=EYES, default="names", help="how the screen is read (see picker/eyes.py)")
    p.add_argument("--helped", action="store_true", help="use the map (where.py) and the switch rules (rules.py)")
    p.add_argument("--save", help="write the full results to this JSON file")
    p.set_defaults(run=cmd_score)

    p = sub.add_parser("compare", parents=[model], help="score one model with and without the map and rules")
    p.add_argument("--data", nargs="+", default=[str(HERE / "sample"), str(HERE / "fresh"), str(HERE / "third"), str(HERE / "fourth")])
    p.add_argument("--eyes", nargs="+", choices=EYES, default=["fixed"])
    p.add_argument("--help-from-code", choices=("off", "on", "both"), default="both", help="the map and rules")
    p.add_argument("--app-notes", choices=("off", "on", "both"), default="off", help="tell the model what each app is for (see picker/about.py)")
    p.add_argument("--summary", help="add a Markdown table to this file")
    p.add_argument("--save", help="write every pick to this JSON file")
    p.set_defaults(run=cmd_compare)

    p = sub.add_parser("teach-test", parents=[model], help="teach each command once on a pretend phone, then replay it on another day")
    p.add_argument("--data", nargs="+", default=[str(HERE / "sample"), str(HERE / "fresh"), str(HERE / "third"), str(HERE / "fourth")])
    p.add_argument("--my-app", nargs="*", default=[], metavar="KIND=APP", help="such as bank=Oakbank")
    p.set_defaults(run=cmd_teach)

    p = sub.add_parser("ask", parents=[model], help="show what it would tap on your iPhone now, without tapping")
    p.add_argument("say")
    p.add_argument("--app", help="the app that is open, such as Settings. Leave it out on the Home Screen")
    p.set_defaults(run=cmd_ask)

    p = sub.add_parser("capture", help="record a command from your own iPhone")
    p.add_argument("say")
    p.add_argument("--app", default="")
    p.add_argument("--data", default=str(HERE / "my-screens"))
    p.set_defaults(run=cmd_capture)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (PhoneError, ConnectionError, FileNotFoundError, ValueError) as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
