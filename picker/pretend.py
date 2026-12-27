"""A pretend iPhone made from a set of commands, to test whole runs without a phone.

`later` gives the same screens as they could look another day: previews and settings have changed,
rows have moved, and something new sits on top.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from .brain import Answer
from .eyes import icon_only, see
from .routes import Routes, _head
from .runner import Run, run
from .score import HOME, _matches, load
from .screen import Choice, Element, parse

ROWS = {"Cell", "Text"}


class WrongTap(Exception):
    pass


def later(elements: list[Element]) -> list[Element]:
    out, rows = [], []
    for e in elements:
        head = _head(e.label)
        if head and e.kind not in ("Switch", "Icon") and not e.inert:
            e = replace(e, label=f"{head}, something else now", real="")
        (rows if e.kind in ROWS and head else out).append(e)
    if rows:
        spots = [(e.x, e.y) for e in rows]
        rows = [replace(e, x=x, y=y) for e, (x, y) in zip(reversed(rows), spots)]
        out.append(Element("Text", "Brand new row, just now", x=201, y=120, w=370, h=44))
    return out + rows


class PretendPhone:
    def __init__(self, folder: Path, command: dict, another_day: bool = False):
        self.folder, self.command, self.another_day = folder, command, another_day
        self.icons, self.at, self.taps, self.flipped = icon_only(folder), 0, 0, ""

    @property
    def step(self) -> dict | None:
        steps = self.command["steps"]
        return steps[self.at] if self.at < len(steps) else None

    def look(self) -> tuple[str | None, list[Element]]:
        screen = (self.step or self.command["steps"][-1])["screen"]
        raw = parse((self.folder / "screens" / f"{screen}.txt").read_text(encoding="utf-8"))
        elements = see(raw, "fixed", self.icons.get(screen, []))
        if self.step is None and self.flipped:
            elements = [replace(e, value="0" if e.value == "1" else "1") if e.kind == "Switch" and e.label == self.flipped else e
                        for e in elements]
        return None if screen in HOME else self.command["app"], later(elements) if self.another_day else elements

    def right(self, options: list[Choice]) -> Choice:
        """What a person who knows the phone would do here."""
        if self.step is None:
            return next(c for c in options if c.action == "done")
        want = self.step["right"]
        hits = [c for c in options if _matches(c, want)]
        if not hits:        # another day: the row's name still counts
            heads = {_head(w) or w for w in want}
            hits = [c for c in options if c.element and not c.element.inert and (_head(c.element.label) or c.element.label) in heads]
        return hits[0]

    def tap(self, element: Element) -> None:
        self.taps += 1
        name, want = _head(element.label) or element.label, (self.step or {}).get("right", [])
        if name not in {_head(w) or w for w in want}:
            raise WrongTap(f"{element.label!r} on {(self.step or {}).get('screen', 'the last screen')}, wanted {want}")
        self.at += 1
        self.flipped = element.label if element.kind == "Switch" else ""

    def scroll(self) -> None:
        if self.step is None or "SCROLL" not in self.step["right"]:
            raise WrongTap("scrolled where there was nothing to scroll for")
        self.at += 1


class NobodyHome:
    """Stands in for the model on a replay. Being asked at all is the thing to count."""
    name = "no model"

    def __init__(self):
        self.asked = 0

    def pick(self, goal, options, notes, history, path=()) -> Answer:
        self.asked += 1
        return Answer(next(c.number for c in options if c.action == "ask"), 0.0)


@dataclass
class Lesson:
    say: str
    first: Run
    again: Run | None       # None when the first run left nothing to replay
    asked: int              # times the replay needed the model
    wrong: str = ""


def lesson(folder: Path, command: dict, picker, routes: Routes) -> Lesson:
    """Teach one command with someone watching, then replay it another day with nobody watching."""
    phone = PretendPhone(folder, command)
    first = run(command["say"], phone, picker, routes, lambda pick, options: phone.right(options), lambda pick, why: True)
    if not first.saved:
        return Lesson(command["say"], first, None, 0)
    phone, nobody = PretendPhone(folder, command, another_day=True), NobodyHome()
    try:
        again = run(command["say"], phone, nobody, routes, lambda pick, options: None, lambda pick, why: True)
    except WrongTap as e:
        return Lesson(command["say"], first, Run("wrong"), nobody.asked, str(e))
    return Lesson(command["say"], first, again, nobody.asked)


def lessons(folder: Path, picker, apps: dict[str, str]) -> list[Lesson]:
    routes = Routes()
    routes.apps = dict(apps)
    return [lesson(folder, c, picker, routes) for c in load(folder)]


def report(name: str, picker, got: list[Lesson]) -> str:
    steps = sum(len(x.first.steps) for x in got)
    taught = [x for x in got if x.again]
    clean = [x for x in taught if x.again.ended == "done" and not x.asked]
    lines = [f"{name}, taught with {picker.name}",
             f"  First time     {len(got)} commands, {steps} steps, {sum(x.first.corrected for x in got)} corrected by the owner",
             f"  Remembered     {len(taught)} of {len(got)}",
             f"  Another day    {len(clean)} of {len(taught)} replayed start to finish without the model",
             f"  Wrong taps     {sum(bool(x.wrong) for x in taught)}"]
    lines += [f"    not saved: “{x.say}” ({x.first.ended})" for x in got if not x.again]
    lines += [f"    handed over: “{x.say}” after {len(x.again.steps)} steps {x.wrong}" for x in taught if x not in clean]
    return "\n".join(lines)
