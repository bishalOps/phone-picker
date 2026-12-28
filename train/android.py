"""Turns Google's AndroidControl recordings into our format.

    python3 train/android.py --shards 0 1 2 --out /tmp/android

AndroidControl (Apache 2.0, https://github.com/google-research/google-research/tree/master/android_control)
holds 15,283 tasks that people did on real Android phones: what they wanted, the item list of every
screen, and what they tapped. We keep what carries over to an iPhone. Android's own Settings and
system screens are left out, and buttons get their iPhone names.

Standard library only. The recordings are read straight off the network, because the screenshots make
them 50 GB and we don't need the pictures.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import pickle
import re
import resource
import signal
import struct
import sys
import urllib.request
import zlib
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from picker.brain import SYSTEM_NAMES, names, prompt_names   # noqa: E402
from picker.eyes import see                                  # noqa: E402
from picker.screen import Element, background, choices       # noqa: E402

HOME = "https://storage.googleapis.com/gresearch/android_control"
SHARDS = 20
# Screens an iPhone doesn't have, or has in a very different shape.
SYSTEM = re.compile(r"^(com\.android\.(settings|systemui|launcher|permissioncontroller|documentsui|vending|stk|bluetooth|traceur|packageinstaller)"
                    r"|com\.google\.android\.(apps\.nexuslauncher|permissioncontroller|packageinstaller|documentsui|settings\.intelligence|inputmethod.*|gms|googlequicksearchbox)"
                    r"|android)$")
RENAME = {"navigate up": "Back", "go back": "Back", "back button": "Back", "overflow menu": "More options", "more": "More options",
          "open navigation drawer": "Menu", "open drawer": "Menu", "show navigation drawer": "Menu", "navigation menu": "Menu",
          "main menu": "Menu", "close sheet": "Close", "close tab": "Close"}


# ---- reading protocol buffers and TFRecords without the libraries

def varint(b, i: int) -> tuple[int, int]:
    out = shift = 0
    while True:
        c = b[i]
        out |= (c & 127) << shift
        i += 1
        if c < 128:
            return out, i
        shift += 7


def fields(b):
    """(field number, value) pairs. A value is a whole number, or a slice of bytes."""
    i, n = 0, len(b)
    while i < n:
        key, i = varint(b, i)
        kind = key & 7
        if kind == 0:
            v, i = varint(b, i)
        elif kind == 2:
            size, i = varint(b, i)
            v = b[i:i + size]
            i += size
        elif kind == 1:
            v, i = b[i:i + 8], i + 8
        elif kind == 5:
            v, i = b[i:i + 4], i + 4
        else:
            raise ValueError(f"field type {kind}")
        yield key >> 3, v


def signed(v: int) -> int:
    return v - (1 << 64) if v >= 1 << 63 else v


def ints(v) -> list[int]:
    if isinstance(v, int):
        return [signed(v)]
    out, i = [], 0
    while i < len(v):
        x, i = varint(v, i)
        out.append(signed(x))
    return out


def text(v) -> str:
    return bytes(v).decode("utf-8", "replace")


def records(stream):
    while True:
        head = stream.read(12)
        if len(head) < 12:
            return
        size = struct.unpack("<Q", head[:8])[0]
        data = stream.read(size)
        stream.read(4)
        yield memoryview(data)


def example(b) -> dict[str, list]:
    """One tf.train.Example as name -> list of values."""
    out: dict[str, list] = {}
    for _, features in fields(b):
        for _, entry in fields(features):
            name, values = "", []
            for n, v in fields(entry):
                if n == 1:
                    name = text(v)
                else:
                    for kind, items in fields(v):
                        for _, x in fields(items):
                            values += [x] if kind == 1 else ints(x) if kind == 3 else []
            out[name] = values
    return out


# ---- one screen

class Node:
    __slots__ = ("id", "box", "cls", "desc", "hint", "pkg", "text", "checkable", "checked", "clickable", "editable", "selected", "visible", "kids", "up")

    def __init__(self, b):
        self.id = 0
        self.box = (0, 0, 0, 0)
        self.cls = self.desc = self.hint = self.pkg = self.text = ""
        self.checkable = self.checked = self.clickable = self.editable = self.selected = self.visible = False
        self.kids: list[int] = []
        self.up = None
        for n, v in fields(b):
            if n == 1:
                self.id = signed(v)
            elif n == 2:
                self.box = box(v)
            elif n == 3:
                self.cls = text(v).rsplit(".", 1)[-1]
            elif n == 4:
                self.desc = clean(text(v))
            elif n == 5:
                self.hint = clean(text(v))
            elif n == 6:
                self.pkg = text(v)
            elif n == 7:
                self.text = clean(text(v))
            elif n == 12:
                self.checkable = bool(v)
            elif n == 13:
                self.checked = bool(v)
            elif n == 14:
                self.clickable = bool(v)
            elif n == 15:
                self.editable = bool(v)
            elif n == 22:
                self.selected = bool(v)
            elif n == 23:
                self.visible = bool(v)
            elif n == 25:
                self.kids += ints(v)

    @property
    def said(self) -> str:
        return self.text or self.desc


def box(b) -> tuple[int, int, int, int]:
    out = [0, 0, 0, 0]
    for n, v in fields(b):
        if 1 <= n <= 4:
            out[n - 1] = signed(v)
    return tuple(out)


# Web addresses and other text no person reads, mostly from ads.
JUNK = re.compile(r"%[0-9A-F]{2}|https?:|^\S{36,}$|^\d{9,}\W*$")


def iphone(label: str) -> str:
    """The words an iPhone would show: no Android names for buttons, no notes for screen readers."""
    label = re.sub(r"^(Image|Button|Icon|Thumbnail), |, (Tab|Button|Image|Icon|Link|Heading)(?=$|,)|, ?double tap to .*$|, (Tab )?\d+ of \d+$", "", label, flags=re.I).strip(" ,")
    if re.search(r"\bnavigate (up|back)$|^back( button)?$|^go back$", label, re.I):
        return "Back"
    return RENAME.get(label.lower(), label)


def clean(s: str) -> str:
    s = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\ufffc]", "", s)
    return " ".join(s.replace('"', "'").split())


def windows(b) -> list[tuple[int, int, list[Node]]]:
    out = []
    for _, w in fields(b):
        kind = layer = 0
        nodes: list[Node] = []
        for n, v in fields(w):
            if n == 4:
                layer = signed(v)
            elif n == 6:
                kind = v
            elif n == 11:
                nodes = [Node(x) for m, x in fields(v) if m == 1]
        out.append((kind, layer, nodes))
    return out


def shown(b, width: int, height: int) -> tuple[list[tuple[Element, tuple]], str]:
    """The items on a screen, each with its true place, and which app it belongs to."""
    app = [(layer, nodes) for kind, layer, nodes in windows(b) if kind == 1 and nodes]
    if not app:
        return [], ""
    nodes = max(app, key=lambda x: x[0])[1]         # a box that pops up covers what's below
    by_id = {n.id: n for n in nodes}
    # Some screens have boxes that contain themselves. Every box gets one parent, from the top down.
    parent: dict[int, int] = {}
    for n in nodes:
        n.kids = [k for k in dict.fromkeys(n.kids) if k in by_id and k != n.id and k not in parent and by_id[n.id] is n]
        for k in n.kids:
            up, loop = n.id, False
            while up in parent and not loop:
                up = parent[up]
                loop = up == k
            if not loop:
                parent[k] = n.id
                by_id[k].up = n
        n.kids = [k for k in n.kids if parent.get(k) == n.id]
    packages = collections.Counter(n.pkg for n in nodes if n.pkg)
    package = packages.most_common(1)[0][0] if packages else ""

    def seen(n: Node) -> bool:
        a, b_, c, d = n.box
        return n.visible and c - a > 4 and d - b_ > 4 and c > 0 and d > 0 and a < width and b_ < height

    def tappable(n: Node) -> bool:
        return n.clickable or n.checkable or n.editable

    def inside(n: Node, top: bool = True) -> tuple[list[str], Node | None]:
        """The words in a row, and the switch in it. Buttons inside a row speak for themselves."""
        words, switch = [], None
        for k in n.kids:
            kid = by_id.get(k)
            if kid is None or not seen(kid):
                continue
            if kid.checkable and not (kid.clickable and kid.said):
                switch = switch or kid
            if kid.clickable and kid.said:
                continue
            if kid.said and not kid.checkable:
                words.append(kid.said)
            more, s = inside(kid, False)
            words += more
            switch = switch or s
        return words, switch

    def beside(n: Node) -> str:
        """A switch with no words of its own: what's written next to it, on the same row."""
        middle = (n.box[1] + n.box[3]) / 2
        near = [m for m in nodes if m.text and not m.checkable and seen(m) and abs((m.box[1] + m.box[3]) / 2 - middle) < 0.032 * height
                and (m.box[2] <= n.box[0] + 8 or m.box[0] >= n.box[2] - 8)]
        near.sort(key=lambda m: m.box[1])
        return ", ".join(dict.fromkeys(m.text for m in near[:3]))

    out: list[tuple[Element, tuple]] = []

    def add(kind: str, label: str, n: Node, value: str = "") -> None:
        label = iphone(label)[:100].strip()
        a, b_, c, d = n.box
        if not label or (b_ + d) / 2 > height or JUNK.search(label):
            return
        x, y = (a + c) / 2 * 402 / width, (b_ + d) / 2 * 874 / height
        out.append((Element(kind, label, value=value, x=int(x), y=int(y), w=int((c - a) * 402 / width), h=int((d - b_) * 874 / height)), n.box))

    taken: set[int] = set()                         # words that are part of a row
    done_switch: set[int] = set()
    for n in nodes:
        if not seen(n) or not tappable(n):
            continue
        words, switch = inside(n)
        big = (n.box[2] - n.box[0]) * (n.box[3] - n.box[1]) > 0.55 * width * height
        if big and not n.said:
            continue
        stack = list(n.kids)
        while stack:
            kid = by_id.get(stack.pop())
            if kid and not (kid.clickable and kid.said):
                taken.add(kid.id)
                stack += kid.kids
        if n.editable:
            label = n.hint or n.said or "Text field"
            add("SearchField" if "search" in label.lower() else "TextField", label if not n.text or n.text == label else f"{label}, {n.text}", n)
            continue
        if n.checkable:
            label = n.said if len(n.said) > 2 and n.said.lower() not in ("on", "off") else ", ".join(words) or beside(n)
            if n.cls in ("RadioButton", "CheckedTextView", "Chip"):
                add("Button", label, n, "Selected" if n.checked else "")
            elif n.id not in done_switch:
                add("Switch", label, n, "1" if n.checked else "0")
            continue
        label = n.said or ", ".join(dict.fromkeys(words[:4]))
        if switch is not None and switch.cls not in ("RadioButton", "CheckedTextView"):
            done_switch.add(switch.id)
            add("Switch", label, n, "1" if switch.checked else "0")
            continue
        icon = not n.text and not words and (n.box[2] - n.box[0]) < 0.3 * width
        value = "Selected" if n.selected or switch is not None and switch.checked else ""
        add("Icon" if icon else "Button", label, n, value)
    title = False
    for n in nodes:
        if seen(n) and n.text and not tappable(n) and n.id not in taken and not any(kid in by_id and by_id[kid].text for kid in n.kids):
            top = n.box[3] < 0.14 * height and not title
            title = title or top
            add("NavigationBar" if top else "StaticText", n.text, n)
    out.sort(key=lambda e: (round(e[0].y / 12), e[0].x))
    unique, had = [], set()
    for e, b_ in out:
        key = (e.label, e.value, e.x // 6, e.y // 6)
        if key not in had:
            had.add(key)
            unique.append((e, b_))
    return unique, package


def hit(items: list[tuple[Element, tuple]], x: float, y: float) -> Element | None:
    """The smallest thing to tap under the finger."""
    under = [((b[2] - b[0]) * (b[3] - b[1]), e) for e, b in items
             if b[0] <= x <= b[2] and b[1] <= y <= b[3] and e.kind not in ("StaticText", "NavigationBar")]
    return min(under, key=lambda u: u[0])[1] if under else None


# ---- one recording

def recording(ex: dict, count: collections.Counter) -> dict | None:
    """The steps we can use, in our words. Steps we can't use still count as history."""
    goal = clean(text(ex["goal"][0]))
    widths, heights = ex["screenshot_widths"], ex["screenshot_heights"]
    trees, actions = ex["accessibility_trees"], [json.loads(text(a)) for a in ex["actions"]]
    steps, history, packages, whole = [], [], collections.Counter(), True
    opened = ""
    for i, tree in enumerate(trees):
        action = actions[i] if i < len(actions) else {"action_type": "finished"}
        kind = action["action_type"]
        items, package = shown(tree, widths[i], heights[i])
        ours = bool(items) and not SYSTEM.match(package)
        right = done = None
        if kind == "open_app":
            opened = clean(action.get("app_name", ""))
            history.append(f"tapped {opened}")
            count["opened an app"] += 1
            continue
        if kind == "input_text":
            history.append(f"typed {clean(action.get('text', ''))[:60]}")
            count["typed"] += 1
            continue
        if kind in ("wait", "navigate_home"):
            count[kind] += 1
            continue
        if kind == "click":
            e = hit(items, action["x"], action["y"])
            right, done = (e.label if e else None), "tapped"
        elif kind == "scroll":
            right, done = ("SCROLL" if action.get("direction") == "down" else None), "scroll"
        elif kind == "navigate_back":
            right, done = next((e.label for e, _ in items if e.label == "Back" and e.y < 130), None), "tapped"
        elif kind == "finished":
            right = "DONE"
        else:
            count[kind] += 1
            whole = False
            continue
        if not ours:
            count["system screen"] += 1
            whole = whole and kind == "finished"
        elif right is None:
            count[f"{kind}, nothing named there" if kind != "scroll" else "scroll, not down"] += 1
            whole = whole and kind == "scroll"
        else:
            packages[package] += 1
            steps.append({"items": [e for e, _ in items], "right": right, "history": list(history), "kind": kind})
            count[f"used: {kind}"] += 1
        if kind == "click":
            history.append(f"tapped {right}" if right else "tapped something")
        elif kind == "navigate_back":
            history.append("tapped Back")
        elif kind == "scroll" and right:
            history.append("scroll")
    # People also scroll just to look around, or to read the page they were after. Only a scroll that
    # brings the next tap into view is a step.
    for i in reversed(range(len(steps))):
        after = next((s for s in steps[i + 1:] if s["kind"] != "scroll"), None)
        if steps[i]["kind"] == "scroll" and (after is None or after["right"] == "DONE" or any(e.label == after["right"] for e in steps[i]["items"])):
            count["scroll, only reading" if after is None or after["right"] == "DONE" else "scroll, not needed"] += 1
            del steps[i]
    if steps and steps[-1]["right"] == "DONE":
        while steps[-1]["history"][-1:] == ["scroll"]:
            steps[-1]["history"].pop()
    # The same tap over and over ("Previous month") is one lesson, not twenty.
    steps = [s for s in steps if [h.removeprefix("tapped ") for h in s["history"][-3:]] != [s["right"]] * 3 and s["history"][-4:] != ["scroll"] * 4]
    if not steps:
        return None
    return {"id": ex["episode_id"][0], "goal": goal, "app": opened, "package": packages.most_common(1)[0][0], "steps": steps, "whole": whole}


def to_example(goal: str, step: dict) -> dict | None:
    items = step["items"]
    seen_ = see(items, "fixed", [e.label for e in items if e.kind == "Icon"])
    options, notes = choices(seen_), background(seen_)
    right = step["right"]
    if right in ("DONE", "SCROLL"):
        picked = next(c for c in options if c.action == right.lower())
    else:
        picked = next((c for c in options if c.element and not c.element.inert and c.element.label == right), None)
    if picked is None:
        return None
    by_name = names(options)
    answer = next(n for n, k in by_name.items() if k == picked.number)
    return {"system": SYSTEM_NAMES, "user": prompt_names(goal, list(by_name), notes, step["history"][-8:]),
            "answer": json.dumps({"choice": answer}, ensure_ascii=False), "tag": "android " + step["kind"]}


def write_screen(items: list[Element]) -> str:
    return "".join(f'{e.kind} "{e.label}"' + (f' value="{e.value}"' if e.value else "") + f" @({max(0, e.x)},{max(0, e.y)}) {e.w}x{e.h}\n" for e in items)


def steps_of(r: dict) -> list[dict]:
    return pickle.loads(zlib.decompress(r["steps"]))    # our own bytes, packed a moment ago


def shard(job: tuple) -> tuple[list, collections.Counter]:
    n, most = job
    count, out = collections.Counter(), []

    def late(*_):
        raise TimeoutError
    signal.signal(signal.SIGALRM, late)
    url = f"{HOME}/android_control-{n:05d}-of-{SHARDS:05d}"
    with urllib.request.urlopen(url, timeout=120) as net, gzip.GzipFile(fileobj=net) as stream:
        for i, b in enumerate(records(stream)):
            if most and i >= most:
                break
            signal.alarm(30)            # no recording needs that long
            try:
                r = recording(example(b), count)
            except (KeyError, ValueError, IndexError, RecursionError, TimeoutError) as e:
                count[f"unreadable: {type(e).__name__}"] += 1
                continue
            finally:
                signal.alarm(0)
            if r:           # 15,000 recordings only fit in memory packed
                r["count"], r["steps"] = len(r["steps"]), zlib.compress(pickle.dumps(r["steps"]), 1)
                out.append(r)
    print(f"shard {n}: {len(out)} recordings, {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024} MB", flush=True)
    return out, count


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--shards", nargs="*", type=int, default=list(range(SHARDS)))
    p.add_argument("--most", type=int, default=0, help="recordings per shard, for a trial")
    p.add_argument("--test", type=int, default=80, help="recordings in the test set")
    p.add_argument("--out", required=True)
    p.add_argument("--show", type=int, default=0)
    o = p.parse_args()
    out = Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    splits = json.load(urllib.request.urlopen(f"{HOME}/splits.json", timeout=60))
    subs = json.load(urllib.request.urlopen(f"{HOME}/test_subsplits.json", timeout=60))
    print("splits:", {k: len(v) for k, v in splits.items()}, {k: len(v) for k, v in subs.items()})
    # Google set these apps aside: none of them is in the training recordings.
    aside = set(subs.get("app_unseen", [])) | set(subs.get("category_unseen", []))
    learn_ids = set(splits["train"])
    with Pool(3, maxtasksperchild=1) as pool:       # a fresh start for each file gives its memory back
        parts = pool.map(shard, [(n, o.most) for n in o.shards], chunksize=1)
    count, everything = collections.Counter(), []
    for rs, c in parts:
        everything += rs
        count += c
    learn = [r for r in everything if r["id"] in learn_ids]
    test = [r for r in everything if r["id"] in aside]
    test_packages = {r["package"] for r in test}
    learn = [r for r in learn if r["package"] not in test_packages]
    print(json.dumps(dict(count.most_common()), indent=1))

    # The test: whole recordings from apps set aside, one per app first, in a fixed order.
    # "Read any article" has no one right answer, so it can't be a test.
    loose = re.compile(r"\b(any|anything|choice|random|some|suitable|favou?rite|few|best|nice|good|preferred|of your|as you|like to see)\b", re.I)
    test = sorted((r for r in test if not loose.search(r["goal"]) and r["whole"] and 2 <= r["count"] <= 12 and len(r["goal"]) < 260), key=lambda r: (r["id"] * 2654435761) % 2**32)
    once, twice, had, said = [], [], set(), set()
    for r in test:
        if r["goal"] in said:
            continue
        said.add(r["goal"])
        (twice if r["package"] in had else once).append(r)
        had.add(r["package"])
    chosen = (once + twice)[:o.test]
    folder = out / "android"
    (folder / "screens").mkdir(parents=True, exist_ok=True)
    commands, icons = [], {}
    for k, r in enumerate(chosen):
        steps = []
        for j, s in enumerate(steps_of(r)):
            name = f"a{k:03d}_{j:02d}"
            (folder / "screens" / f"{name}.txt").write_text(write_screen(s["items"]), encoding="utf-8")
            icons[name] = [e.label for e in s["items"] if e.kind == "Icon"]
            steps.append({"screen": name, "right": [s["right"]], "history": s["history"][-8:]})
        commands.append({"app": r["app"] or r["package"], "package": r["package"], "say": r["goal"], "steps": steps})
    (folder / "commands.json").write_text(json.dumps(commands, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / "icons.json").write_text(json.dumps(icons, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # Every recording ends in DONE. Keep some of those: saying it too early is the mistake to unlearn.
    rows = [x | {"app": r["package"]} for r in learn for s in steps_of(r) if (s["kind"] != "finished" or r["id"] % 5 < 2) and (x := to_example(r["goal"], s))]
    with gzip.open(out / "android.jsonl.gz", "wt", encoding="utf-8") as f:
        for x in rows:
            f.write(json.dumps({k: v for k, v in x.items() if k != "system"}, ensure_ascii=False) + "\n")
    print(f"{len(learn)} recordings to learn from, {len({r['package'] for r in learn})} apps, {len(rows)} examples:", dict(collections.Counter(x["tag"] for x in rows)))
    print(f"{len(chosen)} recordings to test on, {len({r['package'] for r in chosen})} apps, {sum(len(c['steps']) for c in commands)} taps")
    print("Tokens each: about", sorted(len(x["user"]) // 4 for x in rows)[len(rows) // 2] if rows else 0)
    for c in commands[:o.show]:
        print("\n" + "=" * 60, "\n", c["app"], "|", c["say"])
        for s in c["steps"][:3]:
            print("-- history:", s["history"], "\n" + (folder / "screens" / f"{s['screen']}.txt").read_text()[:1800], "--> ", s["right"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
