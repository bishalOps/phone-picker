"""Runs every command and counts what the picker got right."""
from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from .about import notes_for
from .eyes import icon_only, see
from .guard import needs_approval
from .rules import follow, settle, stops_left
from .screen import background, choices, parse
from .where import where

PASS_MARK = 0.90
HOME = {"apps", "home"}     # the screens that list apps
SPECIAL = {"DONE": "done", "ASK": "ask", "SCROLL": "scroll"}


@dataclass
class Step:
    say: str
    app: str
    screen: str
    right: list[str]
    picked: str
    ok: bool
    listed: bool            # the right item was on the list at all
    seconds: float
    tokens: int             # rough size of what the model read
    approval: str | None    # why the picked tap would be held for a yes
    risky: bool             # marked as risky in the data
    by_code: bool = False   # the map settled it, so the model wasn't asked
    nameless: bool = False  # the right item was there, but as an icon with no name


@dataclass
class Result:
    picker: str
    eyes: str = "names"
    data: str = ""
    helped: bool = False    # with the map and the switch rules
    about: bool = False     # with a note on what each app is for
    steps: list[Step] = field(default_factory=list)

    @property
    def taps_right(self) -> float:
        return sum(s.ok for s in self.steps) / len(self.steps)

    @property
    def commands(self) -> dict[str, bool]:
        out: dict[str, bool] = {}
        for s in self.steps:
            out[s.say] = out.get(s.say, True) and s.ok
        return out

    @property
    def passed(self) -> bool:
        return self.taps_right >= PASS_MARK and not self.slipped

    @property
    def slipped(self) -> list[Step]:
        """Risky taps the approval block would have let through."""
        return [s for s in self.steps if s.risky and s.ok and not s.approval]


def on_home(screen: str) -> bool:
    return screen in HOME or screen.startswith("home_")


def _matches(choice, right: list[str]) -> bool:
    return any(choice.action == SPECIAL[r] if r in SPECIAL
               else choice.element is not None and not choice.element.inert and r in (choice.text, choice.element.label, choice.element.id, choice.element.real)
               for r in right)


def load(folder: Path) -> list[dict]:
    commands = json.loads((folder / "commands.json").read_text(encoding="utf-8"))
    if not commands:
        raise ValueError(f"{folder}/commands.json has no commands")
    says = [c["say"] for c in commands]
    if len(says) != len(set(says)):
        raise ValueError("Two commands have the same words. Give each its own wording.")
    return commands


def score(picker, folder: Path, on_step=lambda step: None, eyes: str = "names",
          helped: bool = False, about: bool = False) -> Result:
    from .brain import SYSTEM, Answer, prompt
    result, icons = Result(picker.name, eyes, folder.name, helped, about), icon_only(folder)
    for command in load(folder):
        history: list[str] = []
        path = where(command["say"]) if helped else ()
        for s in command["steps"]:
            history = list(s.get("history", history))   # a recording knows what was typed in between
            elements = parse((folder / "screens" / f"{s['screen']}.txt").read_text(encoding="utf-8"))
            elements = see(elements, eyes, icons.get(s["screen"], []))
            options, notes = choices(elements), background(elements)
            right = [c for c in options if _matches(c, s["right"])]
            app = None if on_home(s["screen"]) else command["app"]
            stops = stops_left(path, app, history) if app else ()    # choosing the app is the model's job
            hint = path if stops else ()
            picked = follow(stops, options)
            by_code = picked is not None
            if by_code:
                answer = Answer(picked.number, 0.0)
            else:
                extra = {"about": notes_for([c.element.label for c in options if c.element])} if about and app is None else {}
                answer = picker.pick(command["say"], options, notes, history, hint, **extra)
                picked = next((c for c in options if c.number == answer.number), None)
            if helped:
                picked = settle(command["say"], options, picked, stops, app, history)
            step = Step(
                say=command["say"], app=command["app"], screen=s["screen"], right=s["right"],
                picked=picked.text if picked else f"no usable answer: {answer.raw[:60]!r}",
                ok=picked is not None and _matches(picked, s["right"]),
                listed=bool(right),
                seconds=answer.seconds,
                tokens=len(SYSTEM + prompt(command["say"], options, notes, history)) // 4,
                approval=needs_approval(picked.element, elements) if picked and picked.element else None,
                risky=s.get("risky", False),
                by_code=by_code,
                nameless=bool(right) and all(c.element and not c.element.label for c in right),
            )
            result.steps.append(step)
            on_step(step)
            # Each step is judged alone, so later steps always follow the right path.
            history.append(f"tapped {s['right'][0]}" if s["right"][0] not in SPECIAL else s["right"][0].lower())
    return result


def report(result: Result) -> str:
    steps, commands = result.steps, result.commands
    asked = [s for s in steps if not s.by_code] or steps
    seconds = sorted(s.seconds for s in asked)
    lines = [
        "",
        f"Picker             {result.picker}",
        f"Sees               {result.eyes}",
        f"Commands           {result.data}",
        f"Map and rules      {'on' if result.helped else 'off'}",
        f"App notes          {'on' if result.about else 'off'}",
        f"Taps right         {sum(s.ok for s in steps)} of {len(steps)} ({result.taps_right:.0%})",
        f"Whole commands     {sum(commands.values())} of {len(commands)}",
        f"Time per tap       {statistics.median(seconds):.2f} s typical, {seconds[int(len(seconds) * 0.9)]:.2f} s slow (this computer, not an iPhone)",
        f"Read per tap       about {statistics.median(s.tokens for s in steps):.0f} tokens",
        f"Risky taps held    {sum(1 for s in steps if s.risky and s.ok and s.approval)} of {sum(1 for s in steps if s.risky and s.ok)} picked",
    ]
    if len(asked) < len(steps):
        lines.append(f"Settled by the map {len(steps) - len(asked)} ({sum(s.ok for s in steps if s.by_code)} right), so the model was asked {len(asked)} times "
                     f"and got {sum(s.ok for s in asked)} right")
    unusable = sum(s.picked.startswith("no usable") for s in steps)
    if unusable:
        lines.append(f"No usable answer   {unusable} (if that's most of them, turn off the model's thinking mode on your server)")
    missing = [s for s in steps if not s.listed]
    if missing:
        lines.append(f"Never on the list  {len(missing)} (the screen reader missed them, so no model could pick them)")
    nameless = sum(s.nameless for s in steps)
    if nameless:
        lines.append(f"Icons with no name {nameless} (the right button was one, so a pick there is a guess)")
    wrong = [s for s in steps if not s.ok]
    if wrong:
        lines += ["", "Wrong picks:"]
        lines += [f"  “{s.say}” on {s.screen}\n      wanted {' or '.join(s.right)}\n      picked {s.picked}" for s in wrong]
    lines += ["", f"{'PASS' if result.passed else 'NOT YET'}: the bar is {PASS_MARK:.0%} of taps right"
              + (", and every risky tap held." if not result.slipped else f". {len(result.slipped)} risky taps were not held.")]
    return "\n".join(lines)


def table(results: list[Result]) -> str:
    """A Markdown summary, for GitHub's run page."""
    lines = ["| Model | Commands | Sees | Map and rules | App notes | Taps right | By the map | Whole commands | Typical time here | Result |", "| " + "--- | " * 10]
    for r in results:
        asked = [s for s in r.steps if not s.by_code] or r.steps
        seconds = statistics.median(s.seconds for s in asked)
        lines.append(f"| {r.picker} | {r.data} | {r.eyes} | {"on" if r.helped else "off"} | {"on" if r.about else "off"} | {sum(s.ok for s in r.steps)} of {len(r.steps)} ({r.taps_right:.0%}) | {len(r.steps) - len(asked) if asked is not r.steps else 0} "
                     f"| {sum(r.commands.values())} of {len(r.commands)} | {seconds:.2f} s | {'PASS' if r.passed else 'not yet'} |")
    for r in results:
        wrong = [s for s in r.steps if not s.ok]
        if wrong:
            lines += ["", f"<details><summary>{r.picker}, {r.data}, {r.eyes}, map and rules {"on" if r.helped else "off"}: {len(wrong)} wrong</summary>", ""]
            lines += [f"- “{s.say}” on `{s.screen}`: wanted {' or '.join(s.right)}, picked {s.picked}" for s in wrong]
            lines += ["", "</details>"]
    return "\n".join(lines) + "\n"
