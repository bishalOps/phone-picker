"""Sure things that code can settle, so the model doesn't have to get them right.

Both rules need to see whether a switch is on or off.
"""
from __future__ import annotations

import re

from .screen import Choice

_ON = re.compile(r"\b(?:turn|switch|put)\b.*\bon\b|\b(?:enable|activate)\b|\bis on\b", re.I)
_OFF = re.compile(r"\b(?:turn|switch|shut)\b.*\boff\b|\b(?:disable|deactivate)\b|\bis off\b", re.I)
_SMALL = {"the", "my", "a", "an", "is", "on", "off", "turn", "switch", "make", "sure", "mode", "please", "and"}


def wanted(goal: str) -> str | None:
    """'1' to have it on, '0' to have it off, None when the request isn't about a switch."""
    on, off = _ON.search(goal), _OFF.search(goal)
    if bool(on) == bool(off):
        return None
    return "1" if on else "0"


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower().replace("wi-fi", "wifi"))) - _SMALL


def _is_switch(c: Choice | None) -> bool:
    return c is not None and c.element is not None and c.element.kind in ("Switch", "Toggle") and c.element.value in ("0", "1")


def settle(goal: str, options: list[Choice], picked: Choice | None) -> Choice | None:
    """The model's pick, corrected where the switches on screen prove it wrong."""
    want = wanted(goal)
    if want is None or picked is None:
        return picked
    # The switch it chose is already the way the owner wants it: nothing to tap.
    if _is_switch(picked) and picked.element.value == want:
        return next(c for c in options if c.action == "done")
    # It said "done", but the one switch the request names is still the other way.
    if picked.action == "done":
        named = [c for c in options if _is_switch(c) and _words(c.element.label) and _words(c.element.label) <= _words(goal)]
        if len(named) == 1 and named[0].element.value != want:
            return named[0]
    return picked
