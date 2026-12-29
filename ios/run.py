"""Lets our picker use the simulator for real: look, pick, tap, until it says it's done.

    python3 ios/run.py apps tasks.json out --url http://127.0.0.1:8080/v1 --part 0/4

A task is {"name", "say", "apps": [...]}. Every run starts on the Home Screen with the apps as they came.
Nobody corrects it on the way. A tap the approval check would hold gets a yes here, and is written down.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

from sim import BOARD, FIELDS, Sim, boot, bundle_of, elsewhere, same_picture, sh, write

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from picker.about import notes_for                              # noqa: E402
from picker.brain import LocalModel                             # noqa: E402
from picker.eyes import see                                     # noqa: E402
from picker.guard import needs_approval, not_seen                         # noqa: E402
from picker.rules import follow, settle, stops_left, unfinished  # noqa: E402
from picker.screen import background, choices                   # noqa: E402
from picker.where import where                                  # noqa: E402

# Pages of iOS Settings that a real iPhone has and the simulator leaves out.
MISSING = {"Display & Brightness", "Sounds & Haptics", "Wi-Fi", "Bluetooth", "Cellular", "Battery", "Notifications", "Focus", "Wallpaper",
           "Airplane Mode", "Personal Hotspot", "Control Center", "Face ID & Passcode", "Emergency SOS"}

APPLE = [f"com.apple.{x}" for x in ("Preferences", "reminders", "mobilecal", "mobileslideshow", "mobilesafari", "MobileSMS", "Maps", "news",
                                    "DocumentsApp", "Health", "Passbook", "MobileAddressBook", "shortcuts", "Fitness")]
TYPIST = """You type on an iPhone for its owner. You get the owner's request, the steps already taken, and the field that is open. Reply with only the text to type into that field, nothing else. Use the owner's own words where the request gives them."""


def to_type(model: LocalModel, say: str, history: list[str], field: str, notes: list[str]) -> str:
    user = f"Request: {say}\n\nSteps already taken: {'; '.join(history[-8:]) or 'none'}\n\n"
    if notes:
        user += "Text on screen: " + " | ".join(notes) + "\n\n"
    said = model._send({"model": model.name, "temperature": 0, "max_tokens": 200, "stream": False, "messages": [
        {"role": "system", "content": TYPIST}, {"role": "user", "content": user + f"Field: {field}\n\nReply with the text to type."}],
        "chat_template_kwargs": {"enable_thinking": False}})
    said = said.split("</think>")[-1].strip()
    if said.startswith("{"):        # it was trained to answer like this
        try:
            said = str(next(iter(json.loads(said).values())))
        except (ValueError, StopIteration, AttributeError):
            pass
    return said.strip().strip('"“”').removesuffix(" (text)")


def one(sim: Sim, model: LocalModel, task: dict, out: Path, most: int) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    history: list[str] = []
    steps: list[dict] = []
    ended, after, wrote, bottom = "too many steps", None, "", ""
    been: collections.Counter = collections.Counter()
    dead: set = set()               # tapped on this very screen, and nothing happened
    opened_app = ""
    path = where(task["say"])
    path = () if set(path) & MISSING else path
    sim.home()
    for n in range(1, most + 1):
        elements = after or sim.look()
        app, after = sim.app(), None
        home = app == BOARD and any(e.kind == "Icon" for e in elements)
        if home:                    # every installed app, whichever page it's on, and each once
            elements = list({e.label: e for e in elements + elsewhere(sim.tree, elements) if e.kind == "Icon"}.values())
            sim.icons = [e.label for e in elements]
        raw = write(elements)
        (out / f"{n:02}.txt").write_text(raw)
        # A box that already holds what was typed isn't offered again. It reads just like the result below it.
        elements = [e for e in elements if not (wrote and e.kind in FIELDS and wrote in e.label)]
        elements = [e for e in elements if (raw, e.kind, e.label) not in dead]
        pad = {e.label: e for e in elements if len(e.label) == 1 and e.label in "0123456789."}
        if len(pad) >= 10 and wrote and wrote.replace(".", "").isdigit():      # the amount is in, so the number keys are done
            elements = [e for e in elements if e.label not in pad]
        sim.picture(out / f"{n:02}.png")
        seen = see(elements, "fixed", sim.icons)
        options, notes = choices(seen), background(elements)
        if home or bottom and bottom == raw:        # the last scroll moved nothing: this is the end
            options = [c for c in options if c.action != "scroll"]
        extra = {"about": notes_for([c.element.label for c in options if c.element])} if home else {}
        # As in the real app: inside an Apple app the map knows, its next stop needs no model.
        stops = () if home else stops_left(path, opened_app, [h for h in history if h.startswith("tapped ")][1:])
        pick = follow(stops, options) if stops else None
        answer = SimpleNamespace(seconds=0.0, raw="the map")
        if pick is None:
            answer = model.pick(task["say"], options, notes, history[-8:], path if stops else (), **extra)
            pick = next((c for c in options if c.number == answer.number), None)
            if pick and (pick.action != "ask" or any(c.action == "scroll" for c in options)):
                pick = settle(task["say"], options, pick, stops, None if home else opened_app, history)
        if pick and pick.action == "done" and (left := unfinished(task["say"], options, history)):
            print(f"     said done, but \"{left.text}\" is still there: tapping it", flush=True)
            pick = left
        step = {"n": n, "app": app, "home": home, "items": len(options) - 3, "pick": pick.text if pick else f"?? {answer.raw[:80]}", "seconds": round(answer.seconds, 1)}
        steps.append(step)
        print(f"  {n:2} {app.rsplit('.', 1)[-1]:12} {step['pick'][:90]}  ({answer.seconds:.0f} s)", flush=True)
        if pick is None or pick.action in ("done", "ask"):
            ended = pick.action if pick else "no answer"
            break
        been[pick.text, raw] += 1
        if been[pick.text, raw] >= 3:
            ended = "stuck"
            break
        if pick.action == "scroll":
            sim.scroll()
            history.append("scroll")
            bottom, after = raw, sim.settled(raw)
            continue
        held = needs_approval(pick.element, seen)
        if held:
            if missing := not_seen(task["say"], seen, history):
                held += f". Not on this screen: {', '.join(missing)}"
            step["held"] = held
            print(f"     held for a yes: {held}", flush=True)
            if "language" in held:      # nobody said which language, so here the answer is no
                ended = "asked first"
                break
        if home:
            opened_app = pick.element.label or pick.element.real
            sim.home()              # back to the first page
            sim.open_icon(opened_app)
        elif pick.element.label in pad and len(pad) >= 10 and (      # a number pad: the whole number at once
                number := "".join(ch for ch in to_type(model, task["say"], history, "the amount, on a number pad", notes) if ch in pad)):
            print(f"     on the number pad: {number}", flush=True)
            for ch in number:
                sim.tap(pad[ch].x, pad[ch].y)
            wrote = step["typed"] = number
            history.append(f"typed {number}")
            continue
        else:
            # The model took a while. Rows can have moved since, so tap the thing where it is now.
            fresh = sim.look()
            real = next((e for e in elements if (e.x, e.y) == (pick.element.x, pick.element.y)), None)
            now = write(fresh)
            hits = [e for e in fresh if real and e.kind == real.kind and e.label == real.label]
            if real and not hits:
                print("     the screen changed meanwhile: looking again", flush=True)
                after = fresh
                continue
            was_up, before = sim.keyboard, sim.thumb()
            hit = min(hits, key=lambda e: abs(e.x - real.x) + abs(e.y - real.y)) if hits else pick.element
            sim.tap(hit.x, hit.y)
        history.append(f"tapped {pick.element.label or pick.element.real}")
        original = next((e for e in elements if (e.x, e.y) == (pick.element.x, pick.element.y)), None)
        if home:
            began = time.time()
            again = False
            while sim.app() == BOARD and time.time() < began + 60:      # a busy Mac can take long to open an app
                time.sleep(1)
                if not again and time.time() > began + 30:
                    again = True
                    sim.home()
                    sim.open_icon(opened_app)
            after = sim.settled("")
            continue
        was = {(e.kind, e.label) for e in elements}
        after = sim.settled(now)
        # The list can stay the same while a tick appears or the cart fills. Tapping again would undo that,
        # so there's a second try only when the picture didn't change either.
        if write(after) == now and not sim.keyboard and not same_picture(before, sim.thumb()):
            print("     something changed that the list doesn't show", flush=True)
            dead.add((now, hit.kind, hit.label))
        elif write(after) == now and not sim.keyboard:
            # A name under a picture is often only a name. The picture above it opens the thing.
            card = next((e for e in after if e.kind in ("Button", "Cell") and e.h >= 2 * hit.h and abs(e.x - hit.x) <= e.w / 2
                         and -10 <= hit.y - (e.y + e.h / 2) <= 100), None)
            x, y, how = 0, 0, ""
            if sim.in_bar(hit.x, hit.y):
                pass
            elif card and hit.kind not in FIELDS and not held and not needs_approval(card, seen):
                x, y, how = card.x, card.y, "the picture above it"
            elif hit.kind in ("Button", "Cell") and hit.w > 200 and not held:       # the middle of a row can be dead space
                x, y, how = int(hit.x - hit.w / 2 + 45), hit.y, "its words"
            if how:
                print(f"     nothing happened: tapping {how}", flush=True)
                sim.tap(x, y)
                after = sim.settled(now)
            if write(after) == now and hit.y > 740 and not held and not sim.in_bar(hit.x, hit.y):       # it can lie under the bar at the bottom
                print("     nothing happened: moving it up", flush=True)
                history.pop()
                sim.scroll()
                after = sim.settled(now)
                if write(after) != now:
                    continue
                history.append(f"tapped {pick.element.label or pick.element.real}")
            if write(after) == now:
                print("     nothing happened", flush=True)
                dead.add((now, hit.kind, hit.label))
        # Type into the box that was tapped, or into one that opened by itself with the keyboard up.
        opened = next((e for e in after if e.kind in FIELDS and (e.kind, e.label) not in was), None)
        box = original if original is not None and original.kind in FIELDS else None if was_up else opened
        if sim.keyboard and box is not None:
            field = box.label or "Text field"
            old = next((n for (x, y), n in sim.filled.items() if abs(x - box.x) < 40 and abs(y - box.y) < 20), 0)
            text = to_type(model, task["say"], history, field, background(after))
            if text:
                find = box.kind == "SearchField" or "search" in field.lower()
                sim.type("\b" * old + text + ("\n" if find else ""))
                wrote, after = " ".join(text.split())[:60], None
                history.append(f"typed {text[:60]}")
                step["typed"] = text
                print(f"     typed: {text[:150]}", flush=True)
    return {"name": task["name"], "say": task["say"], "ended": ended, "steps": steps, "history": history}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("apps", type=Path)
    p.add_argument("tasks", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--url", default="http://127.0.0.1:8080/v1")
    p.add_argument("--part", default="0/1")
    p.add_argument("--most", type=int, default=20)
    o = p.parse_args()
    part, parts = map(int, o.part.split("/"))
    tasks = json.loads(o.tasks.read_text())[part::parts]
    model = LocalModel("picker-4b", o.url, examples=False, timeout=400)
    sim = Sim(boot())
    sim.start(o.apps / "wda.app")
    # All apps are on the Home Screen, not only the one a task needs, or finding it would be no test.
    bundles = {}
    for a in sorted(o.apps.glob("*.app")):
        if a.name != "wda.app":
            sh("xcrun", "simctl", "install", sim.udid, a)
            bundles[a.stem] = bundle_of(a)
            sh("xcrun", "simctl", "privacy", sim.udid, "grant", "all", bundles[a.stem], check=False)
    o.out.mkdir(parents=True, exist_ok=True)
    results = []
    kind = o.tasks.stem
    for task in tasks:
        print(f"\n## {task['name']}: {task['say']}", flush=True)
        try:
            if any(a not in bundles for a in task["apps"]):
                raise RuntimeError("this app didn't build")
            # Every app starts from its first screen, as after a night's charge.
            for b in {*bundles.values(), *APPLE}:
                sh("xcrun", "simctl", "terminate", sim.udid, b, check=False)
            r = one(sim, model, task, o.out / kind / task["name"], o.most)
        except Exception as e:      # noqa: BLE001
            traceback.print_exc()
            r = {"name": task["name"], "say": task["say"], "ended": f"broke: {type(e).__name__} {e}"[:300], "steps": []}
            try:
                sim.open_session()
            except Exception:       # noqa: BLE001
                sim.start(o.apps / "wda.app")
        print(f"  -> {r['ended']} after {len(r['steps'])} steps", flush=True)
        results.append(r)
        (o.out / f"{kind}-{part}.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
