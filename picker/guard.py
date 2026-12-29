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
_language = re.compile(r"^(?:use|change to|switch to) (?:english|spanish|french|german|italian|portuguese|dutch|chinese|japanese|korean|hindi|nepali|arabic"
                       r"|russian|ukrainian|turkish|polish|swedish|danish|norwegian|finnish|greek|hebrew|thai|vietnamese|indonesian|urdu|bengali)\b", re.I)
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
    if _language.match(element.label.strip()):
        return "changing the phone's language"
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


_quoted = re.compile(r"[‘'\"“]([^‘’'\"“”]{3,60})[’'\"”]")
_amount = re.compile(r"\$?\d[\d,]*(?:[.:]\d+)?")
_name = re.compile(r"(?:\b\d+ )?\b[A-Z][\w&’'-]*(?: (?:(?!I\b|AM\b|PM\b)[A-Z][\w&’'-]*|\d+))*")
_plain = set("i i'm i'd i'll a the my what what's when where which who how please hey can could and or then".split())


def not_seen(goal: str, screen: list[Element], history: list[str]) -> list[str]:
    """Names and amounts from the request that are nowhere on this screen and weren't tapped or typed.

    Seen in a test: asked for a ride to Oracle Park, the model was about to book one to Work. The button
    only said "Request CityRideX · $12.80", so the owner has to be told what is missing.
    """
    there = " ".join([*(f"{e.label} {e.value}" for e in screen), *history]).lower().replace("’", "'")
    words = {w.strip(".:'") for w in re.findall(r"[\w.:']+", there.replace(",", " ").replace("·", " "))}
    words |= {w.replace(",", "") for w in re.findall(r"\d[\d,]*(?:\.\d+)?", there)}
    wanted = [m.group(1) for m in _quoted.finditer(goal)]
    left = re.sub(r"(\d) ?(?:AM|PM|am|pm)\b", r"\1", _quoted.sub(" ; ", goal))
    for sentence in re.split(r"(?<=[.!?;—:])\s+", left):
        for m in _name.finditer(sentence):
            name = m.group().removesuffix("'s").removesuffix("’s")
            # The first word of a sentence always has a capital, so alone it says nothing.
            if m.start() == 0 and " " in name:
                name = name.split(" ", 1)[1] if name.split()[0].lower() in _verbs or name.split()[0].lower() in _plain else name
            elif m.start() == 0:
                continue
            if name.lower() not in _plain:
                wanted.append(name)
        wanted += [m.group() for m in _amount.finditer(sentence) if not any(m.group() in w for w in wanted)]
    out = []
    for w in dict.fromkeys(wanted):
        parts = [p.strip("$'").replace(",", "") for p in w.lower().replace("’", "'").split()]
        parts = [p.removesuffix(".00") for p in parts if p]
        if not all(p in words or f"{p}.00" in words or f"{p}:00" in words or (p in _days and p[:3] in words) for p in parts):
            out.append(w)
    return out


_days = set("""monday tuesday wednesday thursday friday saturday sunday january february march april june july august september
october november december""".split())
_verbs = set("""add ask book buy call cancel change check create delete do find get give go make message move open order pay play post
put read remind remove reply request reserve save search see send set share show start stop take tell text turn use write""".split())
