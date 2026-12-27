"""Three ways of seeing the same screen, from best to what the board app has today.

names   Exact names from iOS, as iphone-control reads them.
app     What the Manina app reads off the picture: words and icons. An icon has no name, a
        switch doesn't say on or off, and a title looks as tappable as a button.
fixed   The app's view after three additions of ours: common icons named, switches read by colour,
        and the title at the top of a screen no longer offered as something to tap.
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from .screen import PASSIVE, Element

EYES = ("names", "app", "fixed")
_KINDS = {"Switch": "Control", "Toggle": "Control", "Slider": "Control", "Icon": "Icon", "Image": "Image"}


def icon_only(folder: Path) -> dict[str, list[str]]:
    """Which buttons are a bare icon, by screen name."""
    file = folder / "icons.json"
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}


def see(elements: list[Element], eyes: str, icons: list[str]) -> list[Element]:
    if eyes == "names":
        return elements
    out = []
    for e in elements:
        if eyes == "fixed" and e.kind == "NavigationBar":
            out.append(e)
            continue
        name = e.label or e.id
        bare = name in icons
        kind = "Icon" if bare else _KINDS.get(e.kind, "Text")
        value = e.value if eyes == "fixed" and e.kind in ("Switch", "Toggle") else ""
        if value:
            kind = "Switch"
        out.append(replace(e, kind=kind, id="", value=value, real=name, inert=e.kind in PASSIVE,
                           label="" if bare and eyes == "app" else name))
    return out
