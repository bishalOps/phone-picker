"""Which app the owner means. They say once which app is their bank; code remembers.

A small model can't know that "my checking account" means Oakbank. An app named in the request
wins. After that come the owner's own words, then the kinds of app below, which only work once the
owner has picked an app for them.
"""
from __future__ import annotations

import re

KINDS: dict[str, tuple[str, ...]] = {
    "bank": ("bank", "checking", "savings", "bank balance", "account balance", "bank statement", "deposit a check"),
    "rides": ("ride", "cab", "taxi", "driver"),
    "food delivery": ("takeout", "food delivery", "order food", "order dinner", "order lunch", "delivery order"),
    "groceries": ("groceries", "grocery order", "grocery delivery"),
    "shopping": ("cart", "my order", "my orders", "package", "shopping app", "return an item"),
    "video": ("video app", "subtitles", "watch later", "subscriptions feed"),
    "documents": ("document", "pdf", "contract", "lease", "receipt", "spreadsheet"),
    "work chat": ("work chat", "work channel", "standup"),
    "tickets": ("boarding pass", "ticket"),
}


def _has(phrase: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase.lower())}(?!\w)", text) is not None


def which_app(goal: str, installed: list[str], mine: dict[str, str]) -> str | None:
    """The app the request belongs to, or None. `mine` maps a kind or the owner's own words to an app.

    None as well when two different apps fit equally well: then it's a question for the owner.
    """
    text = goal.lower()
    # Common words that are also app names ("notes", "messages") are the map's job, not this one's.
    named = {a for a in installed if _has(a, text) and (len(a.split()) > 1 or re.search(rf"\b{re.escape(a)}\b", goal[1:]))}
    if len(named) == 1:
        return named.pop()
    own = {app for words, app in mine.items() if words not in KINDS and _has(words, text)}
    if own:
        return own.pop() if len(own) == 1 else None
    by_kind = {mine[k] for k, words in KINDS.items() if k in mine and any(_has(w, text) for w in words)}
    return by_kind.pop() if len(by_kind) == 1 else None
