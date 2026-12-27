"""Teach once: a task the owner has approved step by step is replayed without the model.

Buttons are found again by name, never by position. If a saved button isn't there, or two things
have its name, the replay hands over to the model instead of guessing.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .rules import _is_back
from .screen import Choice

_FILLER = re.compile(r"\b(?:please|hey|can you|could you|would you|i want to|i need to|for me|now|the|my|a|an)\b")
# What these point at is different next time, so the same taps would do the wrong thing.
_MOVES = re.compile(r"\b(?:tomorrow|tonight|yesterday|(?:this|next|last) (?:week|weekend|month|year|morning|afternoon|evening|night)|(?:mon|tues|wednes|thurs|fri|satur|sun)day"
                    r"|(?:jan|febr)uary|march|april|june|july|august|(?:septem|octo|novem|decem)ber)\b", re.I)


# "Delete this" means one thing in Notes and another in Photos.
_HERE = re.compile(r"\b(?:this|these|here|it)\b", re.I)


def key(goal: str, app: str | None = None) -> str:
    """The request with only its politeness removed. Word order and numbers stay: they carry meaning.
    A request about what's on the screen is kept per app."""
    text = re.sub(r"[^\w\s:'-]", " ", goal.lower())
    # "turn X on" is "turn on X"
    text = re.sub(r"\b(turn|switch)\s+(.+?)\s+(on|off)\s*$", r"\1 \3 \2", text)
    text = " ".join(_FILLER.sub(" ", text).split())
    return f"{text} @{app}" if app and _HERE.search(goal) else text


def can_save(goal: str) -> bool:
    return not _MOVES.search(goal)


def _head(label: str) -> str | None:
    """The part of a row that stays the same: "Mom, See you Sunday!" keeps "Mom". None when it's a
    number, a date or a time, which could be another row next time."""
    head = label.split(", ")[0].strip()
    return head if head != label.strip() and re.search(r"[^\W\d]{3}", head) else None


def find(name: str, options: list[Choice]) -> Choice | None:
    """The one item with this name, or None."""
    taps = [c for c in options if c.element is not None and c.element.label and not c.element.inert and not _is_back(c)]
    exact = [c for c in taps if c.element.label == name]
    if exact:
        return exact[0] if len(exact) == 1 else None
    head = _head(name) or name
    same = [c for c in taps if (_head(c.element.label) or c.element.label) == head]
    return same[0] if len(same) == 1 else None


class Routes:
    """Saved tasks and app names, in one file on the owner's own device."""

    def __init__(self, file: Path | None = None):
        self.file = file
        self.saved: dict[str, list[str]] = {}
        self.apps: dict[str, str] = {}
        if file and file.exists():
            data = json.loads(file.read_text(encoding="utf-8"))
            self.saved, self.apps = data.get("routes", {}), data.get("apps", {})

    def get(self, goal: str, app: str | None = None) -> list[str] | None:
        return self.saved.get(key(goal, app))

    def save(self, goal: str, steps: list[str], app: str | None = None) -> bool:
        if not steps or not can_save(goal):
            return False
        self.saved[key(goal, app)] = steps
        self._write()
        return True

    def forget(self, goal: str, app: str | None = None) -> None:
        if self.saved.pop(key(goal, app), None) is not None:
            self._write()

    def name(self, words: str, app: str) -> None:
        self.apps[words.lower().strip()] = app
        self._write()

    def _write(self) -> None:
        if self.file:
            self.file.write_text(json.dumps({"routes": self.saved, "apps": self.apps}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
