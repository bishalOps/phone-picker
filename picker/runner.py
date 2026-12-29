"""Runs one request from start to finish.

Who decides each step, cheapest first: a saved route, the map, then the model. Whoever decides, the
approval check comes last, on every run, replays included.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from .apps import which_app
from .guard import needs_approval, not_seen
from .routes import Routes, find
from .rules import follow, settle, stops_left, unfinished
from .screen import Choice, Element, background, choices
from .where import where

MAX_STEPS = 20
MAX_SCROLLS = 4         # in a row


class Phone(Protocol):
    def look(self) -> tuple[str | None, list[Element]]: ...     # the open app (None: Home Screen), the screen
    def tap(self, element: Element) -> None: ...
    def scroll(self) -> None: ...


@dataclass
class Run:
    ended: str = ""                 # done, asked, refused, stopped
    steps: list[str] = field(default_factory=list)
    by: dict[str, int] = field(default_factory=lambda: {"route": 0, "map": 0, "model": 0})
    corrected: int = 0              # steps where the owner chose something else
    approvals: int = 0
    saved: bool = False


# Shown the pick and everything on offer. Returns what to do: the same pick, another, or None to stop.
Confirm = Callable[[Choice, list[Choice]], "Choice | None"]
# Shown a risky pick and the reason. True to go ahead.
Approve = Callable[[Choice, str], bool]


def _place(goal: str, options: list[Choice], app: str | None, routes: Routes) -> tuple[str, ...]:
    on_screen = [c.element.label for c in options if c.element is not None] if app is None else [app]
    mine = which_app(goal, on_screen, routes.apps)
    known = where(goal)
    # No app on the Home Screen is named in the request. Guessing one from its words ("Get the footage
    # off my action camera") was wrong 12 times out of 31, so the model reads the screen instead.
    if mine is None and app is None:
        return ()
    # "Stop News from sending notifications" names an app but belongs in Settings.
    if mine is None or (known and known[0] in (mine, "Settings")):
        return known
    return (mine,)


def run(goal: str, phone: Phone, picker, routes: Routes, confirm: Confirm, approve: Approve) -> Run:
    """The first time, `confirm` is asked about every step. A finished run is saved for next time."""
    out, history, scrolls = Run(), [], 0
    started_in = phone.look()[0]
    route = routes.get(goal, started_in)
    left = list(route or [])
    path: tuple[str, ...] = ()
    before = object()
    while len(out.steps) < MAX_STEPS:
        app, elements = phone.look()
        options = choices(elements)
        if app != before:
            path, before = _place(goal, options, app, routes), app
        stops = stops_left(path, app, history)

        picked, by = None, ""
        if route is not None:
            picked, left = _replay(left, options, path)
            by = "route" if picked else ""
            if picked is None:
                route = None            # lost: from here on it's a first run again
        if picked is None:
            picked, by = follow(stops, options), "map"
        if picked is None:
            answer = picker.pick(goal, options, background(elements), history, path if stops else ())
            picked, by = next((c for c in options if c.number == answer.number), None), "model"
            if picked and picked.action == "done":
                picked = unfinished(goal, options, history) or picked
        picked = settle(goal, options, picked, stops, app, history)
        if picked is None:
            picked = next(c for c in options if c.action == "ask")

        if route is None:
            chosen = confirm(picked, options)
            if chosen is None:
                out.ended = "stopped"
                return out
            out.corrected += chosen.number != picked.number
            picked = chosen
        out.by[by] += 1

        if picked.action == "done":
            out.ended = "done"
            out.steps.append("DONE")
            if route is None:           # the owner saw every step, or every step since it got lost
                out.saved = routes.save(goal, out.steps, started_in)
            return out
        if picked.action == "ask":
            out.ended = "asked"
            return out
        if picked.action == "scroll":
            scrolls += 1
            if scrolls > MAX_SCROLLS:
                out.ended = "stopped"
                return out
            phone.scroll()
            out.steps.append("SCROLL")
            history.append("scroll")
            continue
        scrolls = 0
        why = needs_approval(picked.element, elements)
        if why and (missing := not_seen(goal, elements, history)):
            why += f". Not on this screen: {', '.join(missing)}"
        if why:
            out.approvals += 1
            if not approve(picked, why):
                out.ended = "refused"
                return out
        phone.tap(picked.element)
        out.steps.append(picked.element.label)
        history.append(f"tapped {picked.element.label}")
    out.ended = "stopped"
    return out


def _replay(left: list[str], options: list[Choice], menus: tuple[str, ...] = ()) -> tuple[Choice | None, list[str]]:
    """The next saved step that fits this screen, and what is left after it.

    An app can open where it was left, a few steps along, so steps that only open a menu on the map
    may be skipped. A step that chose something, such as a playlist, never is.
    """
    if not left:
        return None, []
    fixed = {c.action: c for c in options if c.element is None}
    if left[0] == "DONE":
        return fixed["done"], []
    taps = [i for i, s in enumerate(left) if s not in ("DONE", "SCROLL")]
    for i in taps:
        hit = find(left[i], options)
        if hit is not None:
            return hit, left[i + 1:]
        if left[0] == "SCROLL" or not any(left[i] == m or left[i].startswith(m + ", ") for m in menus):
            break
    if left[0] == "SCROLL":
        return fixed["scroll"], left[1:]
    return None, left
