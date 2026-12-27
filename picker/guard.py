"""Stops a tap that could cost money, send something or lose something.

This is ordinary code on purpose. The model never decides whether approval is needed, so
text on a screen can't talk it out of asking.
"""
from __future__ import annotations

import re

from .screen import Element

RISKY = {
    "money": r"pay|buy|purchase|checkout|check out|place order|order now|subscribe|donate|transfer|confirm order|apple pay",
    "sending": r"send|post|publish|share|reply all|call|facetime|submit",
    "losing something": r"delete|remove|erase|reset|clear|discard|sign out|log out|unsubscribe|block|leave|exit group|empty trash|unpair|forget"
                         r"|report lost|cancel (?:my |this |the )?(?:order|ride|trip|booking|reservation|appointment|subscription|membership|plan)",
}
VAGUE = r"ok|yes|confirm|continue|done|allow|agree|accept|proceed"

_risky = {why: re.compile(rf"\b(?:{words})\b", re.I) for why, words in RISKY.items()}
# A button that starts like this commits to something, whatever the rest of it says: "Confirm Standard".
_commits = re.compile(r"^(?:confirm|request|book|reserve|order|reorder)\b", re.I)
_vague = re.compile(rf"^(?:{VAGUE})$", re.I)
# Controls that act right away.
_ACTS = {"Button", "MenuItem", "Link", "Key", "Other", "Icon"}
# A row usually just opens something, and a chat preview can hold any words. A short row such as
# "Delete Account" is treated as a control.
_SHORT_ROW = 4


def needs_approval(element: Element, screen: list[Element]) -> str | None:
    """Why this tap needs a yes first, or None when it can go ahead."""
    if not (element.label or element.id):
        return "a button with no name"          # it could be Send or Delete
    label = f"{element.label} {element.id}".replace("_", " ").replace(".", " ")
    short_row = element.kind != "Switch" and len(element.label.split()) <= _SHORT_ROW
    if element.kind in _ACTS or short_row:
        for why, pattern in _risky.items():
            if pattern.search(label):
                return why
        if _commits.match(element.label.strip()) and not _vague.match(element.label.strip()):
            return "placing an order or booking"
        if _vague.match(element.label.strip()):
            around = " ".join(e.label for e in screen if e is not element)
            for why, pattern in _risky.items():
                if pattern.search(around):
                    return f"{why} (the button says only “{element.label.strip()}”)"
    return None
