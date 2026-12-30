"""Writes App/cases.json: test screens as ready-made questions, the same text the model is asked everywhere else.

    python3 phone/cases.py
"""
import json
import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from picker.about import notes_for                          # noqa: E402
from picker.brain import SYSTEM_NAMES, names, prompt_names  # noqa: E402
from picker.eyes import icon_only, see                      # noqa: E402
from picker.score import _matches, load, on_home            # noqa: E402
from picker.screen import background, choices, parse        # noqa: E402

BEFORE = "<|im_start|>system\n" + SYSTEM_NAMES + "<|im_end|>\n<|im_start|>user\n"
AFTER = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"      # thinking switched off


def cases(folder: Path):
    icons = icon_only(folder)
    for command in load(folder):
        history: list[str] = []
        for s in command["steps"]:
            history = list(s.get("history", history))
            elements = see(parse((folder / "screens" / f"{s['screen']}.txt").read_text(encoding="utf-8")), "fixed", icons.get(s["screen"], []))
            options, notes = choices(elements), background(elements)
            by_name = names(options)
            number = {c.number: c for c in options}
            right = [n for n, k in by_name.items() if _matches(number[k], s["right"])]
            home = on_home(s["screen"])
            about = {"about": notes_for([c.element.label for c in options if c.element])} if home else {}
            text = prompt_names(command["say"], list(by_name), notes, history, (), **about)
            head = f"Request: {command['say']}"
            assert text.startswith(head)
            if right:
                yield {"say": command["say"], "on": "Home Screen" if home else command["app"], "rest": text[len(head):], "allowed": list(by_name), "right": right}
            history.append(f"tapped {s['right'][0]}" if s["right"][0] not in ("DONE", "ASK", "SCROLL") else s["right"][0].lower())


def recorded(folder: Path):
    """Screens recorded in the simulator, as long as real ones. The apps are iOSWorld's (Apache 2.0) and Apple's."""
    for c in json.loads((folder / "commands.json").read_text(encoding="utf-8")):
        elements = see(parse((folder / f"{c['screen']}.txt").read_text(encoding="utf-8")), "fixed", [])
        options, notes = choices(elements), background(elements)
        allowed = list(names(options))
        text = prompt_names(c["say"], allowed, notes, c["history"])
        right = [a for a in allowed if a.startswith(c["starts"])]
        assert len(right) == 1, (c, right)
        yield {"say": c["say"], "on": c["app"], "rest": text[len(f"Request: {c['say']}"):], "allowed": allowed, "right": right}


if __name__ == "__main__":
    every = [c for s in ("real", "fifth") for c in cases(REPO / s)]
    random.Random(29).shuffle(every)
    some = every[:12] + list(recorded(Path(__file__).parent / "screens"))
    random.Random(3).shuffle(some)
    out = Path(__file__).parent / "App" / "cases.json"
    out.write_text(json.dumps({"before": BEFORE, "after": AFTER, "cases": some}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    sizes = sorted(len(c["rest"]) // 4 for c in some)
    print(len(every), "questions,", len(some), "kept, about", sizes[0], "to", sizes[-1], "tokens each, middle", sizes[len(sizes) // 2])
    for c in some:
        print("-", c["on"], "|", c["say"], "->", c["right"])
