"""Turns an iPhone screen into a short numbered list.

iphone-control describes a screen as text, one element per line:

    Switch "Bluetooth" id="BT" value="1" @(201,180) 370x52

We read the text rather than its structured copy, because only the text carries the
value, and the value is what says a switch is on or off.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

LINE = re.compile(
    r'^(?P<kind>\w+) "(?P<label>.*?)"'
    r'(?: id="(?P<id>.*?)")?'
    r'(?: value="(?P<value>.*?)")?'
    r' @\((?P<x>-?\d+),(?P<y>-?\d+)\) (?P<w>\d+)x(?P<h>\d+)$',
    re.DOTALL,
)

# Kinds that only show something. They are given to the model as background, not as choices.
PASSIVE = {"StaticText", "NavigationBar", "Image", "Header", "StatusBar", "ProgressIndicator",
           "ActivityIndicator", "PageIndicator", "ScrollBar", "Window", "Application"}
MAX_CHOICES = 60
MAX_BACKGROUND = 12


@dataclass(frozen=True)
class Element:
    kind: str
    label: str
    id: str = ""
    value: str = ""
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    real: str = ""                  # the true name, for scoring only, when the picker can't see it
    inert: bool = False             # looks tappable in the list, but tapping it does nothing


@dataclass(frozen=True)
class Choice:
    number: int
    text: str                       # what the model reads
    action: str                     # tap, scroll, done or ask
    element: Element | None = None


# The same four numbers on every screen, so the model can learn them.
FIXED = (
    ("done", "DONE: the request is already finished"),
    ("ask", "ASK: nothing here fits the request"),
    ("scroll", "SCROLL: look further down this screen"),
)


def parse(text: str) -> list[Element]:
    """Reads iphone-control's element list. Notes and lines in another shape are left out."""
    out: list[Element] = []
    pending = ""
    for line in text.splitlines():
        # A label can hold a line break, which splits one element over several lines.
        whole = LINE.match(line) is not None
        candidate = f"{pending} {line}" if pending and not whole else line
        m = LINE.match(candidate)
        if m:
            g = m.groupdict()
            out.append(Element(g["kind"], g["label"], g["id"] or "", g["value"] or "",
                               int(g["x"]), int(g["y"]), int(g["w"]), int(g["h"])))
            pending = ""
        elif re.match(r'^\w+ "', candidate) and len(candidate) < 600:
            pending = candidate
        else:
            pending = ""
    return out


def _state(e: Element) -> str:
    if e.kind in ("Switch", "Toggle"):
        return {"1": "on", "0": "off"}.get(e.value, e.value)
    return e.value


def _place(e: Element) -> str:
    """Where a nameless icon sits. It's all there is to say about it."""
    row = "top" if e.y < 290 else "middle" if e.y < 580 else "bottom"
    return row + (" left" if e.x < 135 else " right" if e.x > 270 else " center")


def describe(e: Element) -> str:
    label = " ".join((e.label or e.id).split())
    state = " ".join(_state(e).split())
    if not label:
        return f"no name ({e.kind.lower()}, {_place(e)})"
    text = f"{label} ({e.kind.lower()}"
    return text + (f", {state})" if state and state != label else ")")


def choices(elements: list[Element]) -> list[Choice]:
    """The numbered list: three fixed answers first, then everything that can be tapped."""
    out = [Choice(i, text, action) for i, (action, text) in enumerate(FIXED, 1)]
    seen: set[tuple] = set()
    for e in elements:
        if e.kind in PASSIVE or not (e.label or e.id or e.real):
            continue
        key = (e.kind, e.label, e.value, e.x, e.y, e.real)
        if key in seen:
            continue
        seen.add(key)
        out.append(Choice(len(out) + 1, describe(e), "tap", e))
        if len(out) >= MAX_CHOICES + len(FIXED):
            break
    return out


def background(elements: list[Element]) -> list[str]:
    """Text on the screen that can't be tapped, such as titles."""
    texts = [" ".join(e.label.split())[:80] for e in elements if e.kind in PASSIVE and e.label]
    return list(dict.fromkeys(texts))[:MAX_BACKGROUND]
