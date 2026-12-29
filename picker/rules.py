"""Sure things that code can settle, so the model doesn't have to get them right.

follow   The map's next stop is on the screen: tap it, without asking the model.
unfinished   It said "done" with only the app open, and the button that was asked for is right there.
settle   Corrects the model where the screen or the map proves it wrong.
"""
from __future__ import annotations

import re

from .guard import needs_approval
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


def _is(c: Choice, stop: str) -> bool:
    """Whether an item is this stop on the map. A row can carry its setting: "Auto-Lock, 1 minute"."""
    if c.element is None or c.element.inert:
        return False
    label = c.element.label.lower()
    return label == stop.lower() or label.startswith(stop.lower() + ", ")


def _is_back(c: Choice) -> bool:
    """The arrow in the top left corner carries the name of the screen before this one."""
    return c.element.kind in ("Icon", "Button") and c.element.x < 60 and c.element.y < 130


def stops_left(path: tuple[str, ...], app: str | None, history: list[str]) -> tuple[str, ...]:
    """The part of the path still ahead. `app` is the open app, None on the Home Screen."""
    if not path or (app and app != path[0]):
        return ()               # the map leads to another app: no use on this screen
    taken = [h.removeprefix("tapped ").lower() for h in history]
    done = [i for i, stop in enumerate(path) if any(t == stop.lower() or t.startswith(stop.lower() + ", ") for t in taken)]
    return path[max(done, default=0 if app else -1) + 1:]


def follow(stops: tuple[str, ...], options: list[Choice]) -> Choice | None:
    """The furthest stop that is on this screen, or None when the model has to look."""
    for stop in reversed(stops):
        hits = [c for c in options if _is(c, stop) and not _is_back(c)]
        if hits:
            # Two things with that name: let the model read them.
            return hits[0] if len(hits) == 1 else None
    return None


def settle(goal: str, options: list[Choice], picked: Choice | None,
           stops: tuple[str, ...] = (), app: str | None = None, history: list[str] = ()) -> Choice | None:
    """The pick, corrected where the switches on screen or the map prove it wrong."""
    # It gave up, but the map still has a stop inside this app that isn't on the screen yet.
    if picked is not None and picked.action == "ask" and app and stops:
        return next(c for c in options if c.action == "scroll")
    want = wanted(goal)
    if want is None or picked is None:
        return picked
    # The switch it chose is already the way the owner wants it, or was just set: nothing to tap.
    if _is_switch(picked) and (picked.element.value == want or f"tapped {picked.element.label}" in history):
        return next(c for c in options if c.action == "done")
    # It said "done", but the one switch the request names is still the other way.
    if picked.action == "done":
        named = [c for c in options if _is_switch(c) and _words(c.element.label) and _words(c.element.label) <= _words(goal)]
        # Once only. If it was just tapped, its colour was misread, and tapping again would undo it.
        if len(named) == 1 and named[0].element.value != want and f"tapped {named[0].element.label}" not in history:
            return named[0]
    return picked


_small = set("a an the my me i to in on of for with and or is it at from by all any show open check go see get find".split())


def _stem(word: str) -> str:
    return word.lower().removesuffix("'s").rstrip("s")


def unfinished(goal: str, options: list[Choice], history: list[str]) -> Choice | None:
    """The picker says it's done, but only the app was opened: a button named in the request is still there.

    The model likes to stop as soon as the app is open. "Check my LockedIn notifications" isn't done
    while a Notifications tab sits there untouched. Switches are left out: one that is already the way
    it was asked for needs no tap.
    """
    if sum(h.startswith("tapped ") for h in history) > 1:
        return None
    asked = {_stem(w) for w in re.findall(r"[\w']+", goal)}
    tapped = {re.sub(r"^\d+, |,.*$", "", h.removeprefix("tapped ")).strip().lower() for h in history if h.startswith("tapped ")}
    switches = {c.element.label for c in options if c.element and c.element.kind in ("Switch", "Toggle")}
    for c in options:
        if not c.element or c.element.label in switches or needs_approval(c.element, []):
            continue
        name = re.sub(r"^\d+, |,.*$", "", c.element.label).strip()
        words = [w for w in re.findall(r"[\w']+", name)]
        if 1 <= len(words) <= 3 and name.lower() not in tapped and any(w.lower() not in _small for w in words) \
                and all(_stem(w) in asked for w in words):
            return c
    return None
