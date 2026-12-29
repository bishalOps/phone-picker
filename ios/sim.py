"""An iPhone Simulator on a Mac, behind the same few calls as a real phone: look, tap, scroll, type.

WebDriverAgent runs inside the simulator and answers over HTTP. It reads the same descriptions that
VoiceOver reads. Standard library only.
"""
from __future__ import annotations

import base64
import collections
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from picker.screen import Element                               # noqa: E402

TAPS = {"Button", "Cell", "Switch", "Toggle", "TextField", "SecureTextField", "SearchField", "TextView", "Link",
        "Slider", "Stepper", "MenuItem", "Icon", "CheckBox", "RadioButton", "PickerWheel", "SegmentedControl", "Tab", "DatePicker"}
FIELDS = {"TextField", "SecureTextField", "SearchField", "TextView"}
BOARD = "com.apple.springboard"
# Short buttons that are a word on the screen, not a picture.
WRITTEN = set("""Add All Apply Back Book Buy Cancel Clear Close Create Delete Done Edit Filter Follow Join Menu More Next OK Open Order Pay
Post Request Reset Save Search See Select Send Show Skip Sort Start Stop Today View Yes No Reply Go""".split()) - {"Add", "Back", "Close", "Menu", "More", "Search", "Filter", "Sort", "Send"}


def sh(*cmd, check: bool = True, timeout: float = 300) -> str:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))}: {r.stderr.strip()[-400:]}")
    return r.stdout


def texts(node: dict) -> list[dict]:
    """Every piece of text inside a node, in reading order."""
    out = [k for k in walk_all(node) if k is not node and k.get("type") not in ("Image", "Other") and (k.get("label") or "").strip()]
    return sorted(out, key=lambda k: (round(k["rect"]["y"] / 12), k["rect"]["x"]))


def words(node: dict) -> list[str]:
    return list(dict.fromkeys(k["label"].strip() for k in texts(node)))


# Pictures that their makers never named. iOS then reads out the name of the drawing.
DRAWN = {"drag": "Menu", "gearshape": "Settings", "gear": "Settings", "ellipsis": "More", "compose": "Compose", "magnifyingglass": "Search",
         "person": "Profile", "person.circle": "Profile", "person.crop.circle": "Profile", "plus": "Add", "xmark": "Close", "chevron.left": "Back",
         "bell": "Notifications", "heart": "Favorite", "star": "Star", "trash": "Delete", "square.and.pencil": "Edit", "square.and.arrow.up": "Share",
         "paperplane": "Send", "paperplane.fill": "Send", "arrow.up": "Send", "arrow.up.circle.fill": "Send", "calendar": "Calendar", "house": "Home",
         "cart": "Cart", "bookmark": "Save", "line.3.horizontal": "Menu", "archivebox": "Archive", "checkmark": "Done", "pencil": "Edit"}


def drawn(name: str) -> str:
    low = name.strip().lower()
    return DRAWN.get(low) or DRAWN.get(low.removesuffix(".fill")) or pretty(name)


def pixels(bmp: bytes) -> bytes:
    """The colours of a bitmap, top row first, without the top 7% where the clock is."""
    start, width, height, depth = (int.from_bytes(bmp[a:b], "little", signed=True) for a, b in ((10, 14), (18, 22), (22, 26), (28, 30)))
    size = depth // 8
    line = (width * size + 3) // 4 * 4
    rows = [bmp[start + n * line:start + n * line + width * size] for n in range(abs(height))]
    if height > 0:              # stored from the bottom up
        rows.reverse()
    rows = rows[len(rows) * 7 // 100:]
    return b"".join(row[i:i + 3] for row in rows for i in range(0, width * size, size))


def same_picture(a: bytes, b: bytes) -> bool:
    """Whether two small pictures show the same. A tick of 7 by 7 dots counts as a change."""
    if not a or len(a) != len(b):
        return False
    return sum(1 for i in range(1, len(a), 3) if abs(a[i] - b[i]) > 40) < 12


def items(tree: dict, width: int, height: int) -> tuple[list[Element], list[str], bool]:
    """What a person can see on this screen, which of it is a bare icon, and whether the keyboard is up."""
    out: list[Element] = []
    icons: list[str] = []
    keyboard = False

    def seen(n: dict) -> bool:
        r = n.get("rect") or {}
        x, y, w, h = (r.get(k) or 0 for k in ("x", "y", "width", "height"))
        middle = (x + w / 2, y + h / 2)
        return w >= 6 and h >= 6 and 0 <= middle[0] <= width and 0 <= middle[1] <= height and str(n.get("isVisible", "1")) != "0"

    def add(n: dict, kind: str, label: str, value: str = "") -> None:
        r = n["rect"]
        label = " ".join(label.split()).replace('"', "'")[:140]
        x, y = int(r["x"] + r["width"] / 2), int(r["y"] + r["height"] / 2)
        out.append(Element(kind, label, "", value.replace('"', "'")[:60], x, y, int(r["width"]), int(r["height"])))

    def row(n: dict, inner: list[dict]) -> bool:
        """A row with its own switch or small button: the text is one item, each control another."""
        control = {id(x) for k in inner for x in walk_all(k)}
        said = [(k.get("label") or "").strip() for k in walk_all(n) if id(k) not in control and k is not n and k.get("type") == "StaticText"]
        said = list(dict.fromkeys(s for s in said if s))
        if not said or len(said) > 6 or len([k for k in inner if k.get("type") not in ("Switch", "Toggle")]) > 1:
            return False
        add(n, "Cell", ", ".join(said))
        for k in inner:
            if not (k.get("label") or "").strip() and k.get("type") in ("Switch", "Toggle"):
                k["label"] = ", ".join(said)
            walk(k, False)
        return True

    def walk(n: dict, inside: bool) -> None:
        nonlocal keyboard
        kind = n.get("type") or "Other"
        if kind == "Keyboard":
            keyboard = True
            return
        if kind in ("StatusBar", "ScrollBar"):
            return
        said = (n.get("label") or "").strip()
        value = str(n.get("value") or "").strip()
        ok = seen(n)
        # Boxes that only hold other boxes with their own buttons are not one item.
        inner = [k for k in walk_all(n) if k.get("type") in TAPS and k is not n and seen(k)] if kind == "Cell" else []
        if ok and inner and row(n, inner):
            return
        # A row of tabs is several things to tap, not one.
        if kind in ("SegmentedControl", "DatePicker") and any(k.get("type") in TAPS and k is not n and seen(k) for k in walk_all(n)):
            ok = False
        if ok and kind in TAPS and not (kind == "Cell" and inner):
            parts = words(n)
            if kind in FIELDS:
                shown = value or n.get("placeholderValue") or said
                name = said if said and said != shown else ""
                add(n, kind, ", ".join(x for x in (name, shown) if x) or "Text field")
                return
            label = drawn(said) if said and not parts and kind != "Icon" else said or ", ".join(parts)
            # A shelf of things side by side can come as one big row without a name.
            if kind == "Cell" and not said and len(parts) >= 6 and len({round(k["rect"]["x"] / 40) for k in texts(n)}) >= 4 and n["rect"]["width"] > width * 0.8:
                for k in texts(n):
                    if seen(k):
                        add(k, "StaticText", k["label"])
                return
            if kind in ("Switch", "Toggle"):
                if inside:              # iOS nests the switch in a switch of the same name
                    return
                add(n, "Switch", label or "Switch", value if value in ("0", "1") else "")
                # Tapping the words of such a row does nothing. The knob is at its right end.
                knob = next((k for k in walk_all(n) if k is not n and k.get("type") in ("Switch", "Toggle") and k.get("rect")), None)
                r = (knob or n)["rect"]
                if knob or r["width"] > 90:
                    e = out[-1]
                    out[-1] = replace(e, x=int(r["x"] + r["width"] / 2) if knob and r["width"] <= 90 else int(r["x"] + r["width"] - 32), y=int(r["y"] + r["height"] / 2))
                return
            if not label:
                label = drawn(n.get("rawIdentifier") or n.get("name") or "")
            if label:
                add(n, kind, label)
                if not parts and n["rect"]["width"] <= 64 and n["rect"]["height"] <= 64 and kind in ("Button", "Icon") and label not in WRITTEN:
                    icons.append(out[-1].label)
            return
        if ok and kind in ("StaticText", "NavigationBar", "Image", "Heading") and said:
            if kind == "NavigationBar":
                add(n, kind, said)
            elif kind != "Image":
                add(n, "StaticText", said)
        for k in n.get("children") or []:
            walk(k, inside or kind in ("Switch", "Toggle"))

    walk(tree, False)
    # One thing is often described twice: a cell and the text in it, a title and its bar.
    kept: list[Element] = []
    for e in out:
        twin = next((k for k in kept if k.label == e.label and abs(k.x - e.x) < 30 and abs(k.y - e.y) < 14), None)
        if twin is None:
            kept.append(e)
        elif twin.kind in ("StaticText", "NavigationBar") and e.kind not in ("StaticText", "NavigationBar"):
            kept[kept.index(twin)] = e
    # Three buttons called "Add" are told apart by the words beside them: "Add, Lunch".
    count = collections.Counter(e.label for e in kept if e.kind == "Button" and e.w <= 64)
    for i, e in enumerate(kept):
        if e.kind == "Button" and e.w <= 64 and count[e.label] > 1:
            beside = [t for t in kept if t.kind == "StaticText" and abs(t.y - e.y) < 14 and re.search(r"[A-Za-z]{2}", t.label)]
            if beside:
                kept[i] = replace(e, label=f"{e.label}, {min(beside, key=lambda t: t.x).label}"[:140])
                if e.label in icons:
                    icons.append(kept[i].label)
    # The word above a box to type in is not a second thing to tap.
    fields = {e.label for e in kept if e.kind in FIELDS}
    kept = [e for e in kept if e.kind != "StaticText" or e.label not in fields]
    return kept, list(dict.fromkeys(icons)), keyboard


def elsewhere(tree: dict, here: list[Element]) -> list[Element]:
    """The apps on the other Home Screen pages. Our app learns them once, by paging through."""
    shown = {e.label for e in here}
    names = [(n.get("label") or "").strip() for n in walk_all(tree) if n.get("type") == "Icon"]
    return [Element("Icon", n, x=-1, y=-1) for n in dict.fromkeys(names) if n and n not in shown and "WebDriverAgent" not in n]


def walk_all(n: dict):
    yield n
    for k in n.get("children") or []:
        yield from walk_all(k)


def pretty(name: str) -> str:
    """"cart.badge.plus" and "tab_home" are names from the code, never shown to anyone. "TeamChat" is."""
    return "" if re.search(r"^\w+([._]\w+)+$", name) else name


def write(elements: list[Element]) -> str:
    return "\n".join(f'{e.kind} "{e.label}"' + (f' value="{e.value}"' if e.value else "") + f" @({e.x},{e.y}) {e.w}x{e.h}" for e in elements) + "\n"


class Sim:
    def __init__(self, udid: str, port: int = 8100):
        self.udid, self.url, self.session = udid, f"http://127.0.0.1:{port}", ""
        self.width = self.height = 0
        self.icons: list[str] = []
        self.keyboard = False
        self.tree: dict = {}
        self.filled: dict[tuple[int, int], int] = {}

    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 180):
        data = json.dumps(body or {}).encode() if method == "POST" else None
        req = urllib.request.Request(self.url + path, data, {"Content-Type": "application/json"}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r).get("value")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path}: {e.read()[:300]!r}") from e

    def start(self, wda: Path) -> None:
        sh("xcrun", "simctl", "install", self.udid, wda)
        bundle = sh("/usr/libexec/PlistBuddy", "-c", "Print CFBundleIdentifier", wda / "Info.plist").strip()
        sh("xcrun", "simctl", "launch", self.udid, bundle)
        end = time.time() + 240
        while True:
            try:
                self.call("GET", "/status", timeout=5)
                break
            except (OSError, RuntimeError):
                if time.time() > end:
                    raise
                time.sleep(2)
        self.open_session()

    def open_session(self) -> None:
        got = self.call("POST", "/session", {"capabilities": {"alwaysMatch": {}}})
        self.session = got["sessionId"]
        self.call("POST", f"/session/{self.session}/appium/settings",
                  {"settings": {"snapshotMaxDepth": 62, "waitForIdleTimeout": 1, "animationCoolOffTimeout": 1}})
        size = self.call("GET", f"/session/{self.session}/window/size")
        self.width, self.height = int(size["width"]), int(size["height"])

    def launch(self, bundle: str, fresh: bool = True) -> None:
        if fresh:
            sh("xcrun", "simctl", "terminate", self.udid, bundle, check=False)
        self.call("POST", f"/session/{self.session}/wda/apps/launch", {"bundleId": bundle, "shouldWaitForQuiescence": False})
        end = time.time() + 40
        while self.app() != bundle and time.time() < end:
            time.sleep(1)
        time.sleep(1.5)

    def home(self) -> None:
        self.call("POST", "/wda/homescreen")
        time.sleep(1)

    def app(self) -> str:
        return (self.call("GET", "/wda/activeAppInfo") or {}).get("bundleId", "")

    def look(self) -> list[Element]:
        for left in (2, 1, 0):          # a busy Mac sometimes needs a second go
            try:
                tree = self.call("GET", f"/session/{self.session}/source?format=json")
                break
            except (OSError, RuntimeError):
                if not left:
                    raise
                time.sleep(5)
                self.open_session()
        self.tree = json.loads(tree) if isinstance(tree, str) else tree
        out, self.icons, self.keyboard = items(self.tree, self.width, self.height)
        # One-line boxes that already hold something. A date or city already there has to go before typing.
        self.filled = {(int(n["rect"]["x"] + n["rect"]["width"] / 2), int(n["rect"]["y"] + n["rect"]["height"] / 2)): len(str(n["value"]))
                       for n in walk_all(self.tree) if n.get("type") in ("TextField", "SearchField") and n.get("value")
                       and n.get("value") != n.get("placeholderValue") and n.get("rect")}
        return out

    def tap(self, x: int, y: int) -> None:
        self.call("POST", f"/session/{self.session}/wda/tap", {"x": x, "y": y})
        time.sleep(1.2)

    def scroll(self) -> None:
        self.call("POST", f"/session/{self.session}/wda/dragfromtoforduration",
                  {"fromX": self.width / 2, "fromY": self.height * 0.72, "toX": self.width / 2, "toY": self.height * 0.28, "duration": 0.1})
        time.sleep(1)

    def settled(self, before: str) -> list[Element]:
        """The screen after a tap, once it has changed and stopped moving. Three looks without a change: it did nothing."""
        old = ""
        for n in range(6):
            now = self.look()
            text = write(now)
            if text != before and text == old or text == before and n >= 2:
                break
            old = text
        return now

    def thumb(self) -> bytes:
        """The screen as a small picture without the clock, or nothing if that failed."""
        try:
            with tempfile.TemporaryDirectory() as d:
                self.picture(Path(d) / "a.png")
                sh("sips", "-s", "format", "bmp", "-z", "436", "200", f"{d}/a.png", "--out", f"{d}/a.bmp")
                return pixels((Path(d) / "a.bmp").read_bytes())
        except Exception:       # noqa: BLE001  not knowing is fine: then nothing is tapped twice
            return b""

    def in_bar(self, x: int, y: int) -> bool:
        """Whether this spot is on the row of tabs."""
        return any(r["x"] <= x <= r["x"] + r["width"] and r["y"] <= y <= r["y"] + r["height"]
                   for r in (n["rect"] for n in walk_all(self.tree) if n.get("type") == "TabBar" and n.get("rect")))

    def page(self, back: bool = False) -> None:
        """The next page of the Home Screen, or the one before."""
        a, b = (0.15, 0.85) if back else (0.85, 0.15)
        self.call("POST", f"/session/{self.session}/wda/dragfromtoforduration", {
            "fromX": self.width * a, "fromY": self.height * 0.45, "toX": self.width * b, "toY": self.height * 0.45, "duration": 0.1})
        time.sleep(1.2)

    def open_icon(self, name: str) -> None:
        for back in (True, True, False, False, False):
            hit = next((e for e in self.look() if e.kind == "Icon" and e.label == name and e.w < 120), None)
            if hit:
                return self.tap(hit.x, hit.y)
            self.page(back)
        raise RuntimeError(f"{name} isn't on any page")

    def type(self, text: str) -> None:
        self.call("POST", f"/session/{self.session}/wda/keys", {"value": list(text)})
        time.sleep(1)

    def picture(self, file: Path) -> None:
        file.write_bytes(base64.b64decode(self.call("GET", "/screenshot")))


def boot(name: str = "iPhone 17 Pro") -> str:
    """A freshly started simulator of that model."""
    devices = json.loads(sh("xcrun", "simctl", "list", "devices", "available", "-j"))["devices"]
    found = [(runtime, d["udid"]) for runtime, all_ in devices.items() if "iOS" in runtime for d in all_ if d["name"] == name]
    if not found:
        raise RuntimeError(f"No {name} here: " + ", ".join(sorted({d["name"] for all_ in devices.values() for d in all_})))
    runtime, udid = max(found)
    print(f"{name}, {runtime.rsplit('.', 1)[-1]}", flush=True)
    sh("xcrun", "simctl", "boot", udid, check=False)
    sh("xcrun", "simctl", "bootstatus", udid, "-b", timeout=900)
    return udid


def bundle_of(app: Path) -> str:
    return sh("/usr/libexec/PlistBuddy", "-c", "Print CFBundleIdentifier", app / "Info.plist").strip()
