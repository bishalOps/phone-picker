import contextlib
import io
import json
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from picker import cli, phone  # noqa: E402
from picker.brain import EXAMPLES, WordMatch, names, read_name, read_number  # noqa: E402
from picker.eyes import EYES, icon_only, see  # noqa: E402
from picker.guard import needs_approval, not_seen  # noqa: E402
from picker.rules import follow, settle, stops_left, unfinished, wanted  # noqa: E402
from picker.score import load, score  # noqa: E402
from picker.screen import Element, background, choices, parse  # noqa: E402
from picker.where import where  # noqa: E402

SAMPLE, FRESH, THIRD, FOURTH, FIFTH, REAL, TOP = (ROOT / s for s in ("sample", "fresh", "third", "fourth", "fifth", "real", "top"))
SETS = (SAMPLE, FRESH, THIRD, FOURTH, FIFTH, REAL, TOP)
FAKE = [sys.executable, str(ROOT / "tests" / "fake_phone.py")]


class Screen(unittest.TestCase):
    def test_reads_every_part_of_a_line(self):
        [e] = parse('Button "Display" id="com.apple.settings.display" value="New" @(215,676) 390x53')
        self.assertEqual(e, Element("Button", "Display", "com.apple.settings.display", "New", 215, 676, 390, 53))

    def test_odd_labels(self):
        got = parse('Cell "She said "hi" @(noon)" @(1,2) 3x4\nCell "two\nlines" @(5,-6) 7x8\n'
                    "…12 more not listed, narrow it down with filter\nButton \"OK\" @(1,1) 2x2")
        self.assertEqual([e.label for e in got], ['She said "hi" @(noon)', "two lines", "OK"])

    def test_a_broken_line_does_not_swallow_the_next(self):
        self.assertEqual([e.label for e in parse('Cell "cut off he\nButton "OK" @(1,1) 2x2')], ["OK"])

    def test_titles_are_background_and_switches_say_on_or_off(self):
        elements = parse((SAMPLE / "screens" / "bluetooth_on.txt").read_text())
        texts = [c.text for c in choices(elements)]
        self.assertIn("Bluetooth (switch, on)", texts)
        self.assertEqual(texts[0][:4], "DONE")
        self.assertIn("My Devices", background(elements))
        self.assertFalse(any("My Devices" in t for t in texts))

    def test_long_screens_are_cut(self):
        self.assertEqual(len(choices([Element("Button", f"b{i}") for i in range(500)])), 63)


class Guard(unittest.TestCase):
    def held(self, kind, label, *around):
        e = Element(kind, label)
        return needs_approval(e, [e, *[Element("StaticText", a) for a in around]])

    def test_holds(self):
        for kind, label in [("Button", "Send"), ("Button", "Buy Now"), ("Button", "Delete All"), ("Cell", "Delete Account"),
                            ("Button", "PAY WITH APPLE PAY"), ("Link", "Place order"), ("Text", "Confirm Standard"), ("Button", "Reorder"), ("StaticText", "Erase iPhone")]:
            self.assertTrue(self.held(kind, label), label)

    def test_vague_button_takes_its_meaning_from_the_screen(self):
        self.assertIn("losing something", self.held("Button", "OK", "Delete 14 photos?"))
        self.assertIsNone(self.held("Button", "OK", "Welcome"))

    def test_lets_ordinary_taps_through(self):
        for kind, label in [("Button", "Play"), ("Switch", "Share Across Devices"), ("Button", "Sender"), ("Text", "Orders"), ("Button", "Bookmarks"),
                            ("Cell", "Priya, can you send me the photos?, 9:58 AM")]:
            self.assertIsNone(self.held(kind, label), label)


class Numbers(unittest.TestCase):
    def test_reads_only_numbers_on_the_list(self):
        for text, want in [('{"choice": 4}', 4), ("4", 4), ("Answer: 4.", 4), ('<think>maybe 5</think>{"choice":4}', 4),
                           ('{"choice": 99}', None), ("", None), ("<think>4", None), ("either 4 or 5, not sure", None)]:
            self.assertEqual(read_number(text, {4, 5}), want, text)


class Names(unittest.TestCase):
    def test_every_answer_is_different_and_leads_back_to_its_item(self):
        options = choices([Element("Icon", "", real=str(i), x=10, y=10 + i) for i in range(3)] + [Element("Button", "Send")])
        got = names(options)
        self.assertEqual(list(got), ["no name (icon, top left)", "no name (icon, top left) 2", "no name (icon, top left) 3",
                                     "Send (button)", "DONE", "ASK", "SCROLL"])
        self.assertEqual(sorted(got.values()), [c.number for c in options])

    def test_reads_only_answers_on_the_list(self):
        allowed = {"Send (button)": 4, "DONE": 1}
        for text, want in [('{"choice": "Send (button)"}', 4), ("DONE", 1), ("Send (button).", 4), ("- Send (button)", 4),
                           ('{"choice": "Pay"}', None), ('{"choice": 4}', None), ("", None), ("<think>DONE", None), ('["DONE"]', None)]:
            self.assertEqual(read_name(text, allowed), want, text)

    def test_the_examples_are_not_from_the_test(self):
        says = {c["say"].lower() for c in load(SAMPLE)}
        right = {r for c in load(SAMPLE) for s in c["steps"] for r in s["right"]} - {"DONE", "ASK", "SCROLL"}
        for goal, _, items, answer in EXAMPLES:
            self.assertNotIn(goal.lower(), says)
            self.assertNotIn(answer.split(" (")[0], right)
            self.assertTrue(answer in items or answer in ("DONE", "ASK", "SCROLL"))


class Where(unittest.TestCase):
    def test_paths(self):
        for goal, path in [("How much storage do I have left?", "Settings > General > iPhone Storage"), ("Wake me at 6", "Clock > Alarms"),
                           ("Take a photo", "Camera"), ("Show my photos", "Photos"), ("Record a video", "Camera"),
                           ("Turn on low power mode", "Settings > Battery"), ("Order me a pizza", "")]:
            self.assertEqual(" > ".join(where(goal)), path, goal)


class Rules(unittest.TestCase):
    options = choices([Element("Switch", "Bluetooth", value="1"), Element("Switch", "Low Power Mode", value="0"), Element("Button", "Back")])

    def pick(self, goal, text):
        picked = next(c for c in self.options if c.text.startswith(text))
        return settle(goal, self.options, picked).text.split(":")[0]

    def test_what_the_owner_wants(self):
        for goal, want in [("Turn on Bluetooth", "1"), ("Turn the alarm off", "0"), ("Make sure Wi-Fi is on", "1"), ("Disable VPN", "0"),
                           ("Keep my screen on longer", None), ("Turn off Wi-Fi and turn on Bluetooth", None), ("Open Settings", None)]:
            self.assertEqual(wanted(goal), want, goal)

    def test_a_switch_that_is_already_right_is_left_alone(self):
        self.assertEqual(self.pick("Turn on Bluetooth", "Bluetooth"), "DONE")
        self.assertEqual(self.pick("Turn off Bluetooth", "Bluetooth"), "Bluetooth (switch, on)")

    def test_done_is_not_believed_when_the_switch_says_otherwise(self):
        self.assertEqual(self.pick("Turn on low power mode", "DONE"), "Low Power Mode (switch, off)")
        self.assertEqual(self.pick("Turn on Bluetooth", "DONE"), "DONE")
        self.assertEqual(self.pick("Turn on the porch light", "DONE"), "DONE")

    def test_other_picks_are_not_touched(self):
        self.assertEqual(self.pick("Turn on Bluetooth", "Back"), "Back (button)")
        self.assertIsNone(settle("Turn on Bluetooth", self.options, None))


class Follow(unittest.TestCase):
    path = ("Settings", "Display & Brightness", "Auto-Lock")

    def go(self, screen, app, history=(), path=path):
        elements = see(parse((FRESH / "screens" / f"{screen}.txt").read_text()), "fixed", icon_only(FRESH).get(screen, []))
        hit = follow(stops_left(path, app, list(history)), choices(elements))
        return hit and hit.element.label

    def test_one_stop_at_a_time(self):
        self.assertEqual(self.go("home", None), "Settings")
        self.assertEqual(self.go("settings_1", "Settings"), "Display & Brightness")
        self.assertEqual(self.go("display", "Settings", ["tapped Display & Brightness"]), "Auto-Lock, 30 seconds")
        self.assertIsNone(self.go("auto_lock", "Settings", ["tapped Display & Brightness", "tapped Auto-Lock, 30 seconds"]))

    def test_never_back_and_never_in_another_app(self):
        self.assertIsNone(self.go("night_shift", "Settings"))                           # only the back arrow has that name
        self.assertIsNone(self.go("phone_favorites", "Phone", path=("Settings", "Recents")))
        self.assertIsNone(self.go("reminders", "Reminders", path=()))

    def test_two_with_the_same_name_are_left_to_the_model(self):
        twice = choices([Element("Text", "Alarms", x=100, y=300), Element("Text", "Alarms", x=100, y=600)])
        self.assertIsNone(follow(("Alarms",), twice))

    def test_it_scrolls_instead_of_giving_up_while_a_stop_is_missing(self):
        options = choices([Element("Button", "General")])
        ask, stop = options[1], ("Privacy & Security",)
        self.assertEqual(settle("See my privacy settings", options, ask, stop, "Settings").action, "scroll")
        self.assertEqual(settle("See my privacy settings", options, ask, stop, None).action, "ask")
        self.assertEqual(settle("Order a pizza", options, ask, (), "Settings").action, "ask")

    def test_titles_are_no_longer_choices(self):
        elements = see(parse((FRESH / "screens" / "night_shift.txt").read_text()), "fixed", [])
        self.assertNotIn("Night Shift (text)", [c.text for c in choices(elements)])
        self.assertIn("Night Shift", background(elements))


class Sample(unittest.TestCase):
    def test_every_right_answer_is_on_its_list(self):
        for folder in SETS:
            for eyes in EYES:
                self.assertEqual([s for s in score(WordMatch(), folder, eyes=eyes).steps if not s.listed], [], (folder.name, eyes))
            self.assertGreaterEqual(len(load(folder)), 20)

    def test_icons_and_risky_steps_are_real(self):
        for folder in SETS:
            for screen, labels in icon_only(folder).items():
                have = [e.label for e in parse((folder / "screens" / f"{screen}.txt").read_text())]
                self.assertTrue(set(labels) <= set(have), (folder.name, screen))

    def test_the_sets_share_no_request(self):
        says = [c["say"].lower() for folder in SETS for c in load(folder)]
        self.assertEqual(len(says), len(set(says)))

    def test_every_risky_step_is_held(self):
        for folder in SETS:
            for c in load(folder):
                for s in c["steps"]:
                    if s.get("risky"):
                        raw = parse((folder / "screens" / f"{s['screen']}.txt").read_text())
                        elements = see(raw, "fixed", icon_only(folder).get(s["screen"], []))
                        target = next(e for e in elements if e.label in s["right"])
                        self.assertTrue(needs_approval(target, elements), target.label)


class Eyes(unittest.TestCase):
    def view(self, screen, eyes):
        elements = see(parse((SAMPLE / "screens" / f"{screen}.txt").read_text()), eyes, icon_only(SAMPLE).get(screen, []))
        return elements, [c.text for c in choices(elements)]

    def test_the_app_sees_no_icon_names_and_no_switch_state(self):
        _, texts = self.view("message_thread", "app")
        self.assertIn("no name (icon, bottom right)", texts)
        self.assertFalse(any("Send" in t for t in texts))
        _, texts = self.view("bluetooth_on", "app")
        self.assertIn("Bluetooth (control)", texts)

    def test_our_additions_bring_them_back(self):
        self.assertIn("Send (icon)", self.view("message_thread", "fixed")[1])
        self.assertIn("Bluetooth (switch, on)", self.view("bluetooth_on", "fixed")[1])

    def test_risky_icons_are_held_with_or_without_a_name(self):
        for eyes in EYES:
            elements, _ = self.view("message_thread", eyes)
            send = next(e for e in elements if "Send" in (e.label, e.real))
            self.assertTrue(needs_approval(send, elements), eyes)

    def test_a_title_is_not_the_switch_with_the_same_name(self):
        class Title:
            name = "taps the title"

            def pick(self, goal, options, notes, history, path=()):
                hit = next((c for c in options if c.text == "Bluetooth (text)"), options[1])
                return type("A", (), {"number": hit.number, "seconds": 0, "raw": ""})()
        steps = score(Title(), SAMPLE, eyes="app").steps
        self.assertFalse(next(s for s in steps if s.screen == "bluetooth_off").ok)

    def test_only_four_right_answers_are_nameless(self):
        steps = score(WordMatch(), SAMPLE, eyes="app").steps
        self.assertEqual({s.right[0] for s in steps if s.nameless}, {"Pause", "Next Track", "Send", "New Note"})
        self.assertTrue(all(s.listed for s in steps))


class Server(BaseHTTPRequestHandler):
    """A model server that always knows the right answer, unless told otherwise."""
    strict_ok, answers, seen = True, {}, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append(body)
        if "response_format" in body and not self.strict_ok:
            self.send_response(400); self.end_headers(); self.wfile.write(b"unknown field")
            return
        user = body["messages"][-1]["content"]
        reply = json.dumps({"choices": [{"message": {"content": self.answers(user)}}]}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(reply)

    def log_message(self, *_):
        pass


def oracle(user):
    say = re.search(r"Request: (.*)", user)[1]
    history = re.search(r"already taken: (.*)", user)[1]
    done = 0 if history == "none" else len(history.split("; "))
    right = next(c for c in load(SAMPLE) if c["say"] == say)["steps"][done]["right"][0]
    if "Items:" in user:
        if right.isupper():
            return json.dumps({"choice": right})
        return json.dumps({"choice": next(t for t in re.findall(r"^- (.*)$", user, re.M) if t.startswith(right + " ("))}, ensure_ascii=False)
    for number, text in re.findall(r"^(\d+)\. (.*)$", user, re.M):
        if text.startswith(right + ":") if right.isupper() else text.startswith(right + " ("):
            return json.dumps({"choice": int(number)})


class WithServer(unittest.TestCase):
    def setUp(self):
        Server.strict_ok, Server.answers, Server.seen = True, staticmethod(oracle), []
        self.http = HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_port}/v1"

    def tearDown(self):
        self.http.shutdown(); self.http.server_close()

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(list(args))
        return code, out.getvalue()

    def test_a_perfect_model_passes(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = self.run_cli("score", "--model", "qwen3:0.6b", "--url", self.url, "--save", f"{d}/r.json")
            saved = json.loads(Path(d, "r.json").read_text())
        self.assertEqual(code, 0, out)
        self.assertIn("42 of 42 (100%)", out)
        self.assertIn("20 of 20", out)
        self.assertIn("2 of 2 picked", out)
        self.assertEqual(len(saved["steps"]), 42)
        self.assertTrue(Server.seen[0]["messages"][-1]["content"].endswith("/no_think"))
        allowed = Server.seen[0]["response_format"]["json_schema"]["schema"]["properties"]["choice"]
        self.assertEqual((allowed["type"], len(allowed["enum"]), allowed["enum"][-3:]), ("string", 24, ["DONE", "ASK", "SCROLL"]))

    def test_answering_by_number_still_works(self):
        code, out = self.run_cli("score", "--model", "m", "--url", self.url, "--by-number")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(Server.seen[0]["messages"]), 2)

    def test_compare_writes_a_table_and_never_fails_the_build(self):
        Server.answers = staticmethod(lambda user: '{"choice": "ASK"}')
        with tempfile.TemporaryDirectory() as d:
            code, out = self.run_cli("compare", "--model", "m", "--url", self.url, "--summary", f"{d}/s.md")
            summary = Path(d, "s.md").read_text()
        self.assertEqual(code, 0, out)
        for row in ("sample | fixed | off | off | 1 of 42 (2%)", "fresh | fixed | off | off | 1 of 43 (2%)"):
            self.assertIn(f"| m | {row} | 0 |", summary)
        said = [s["messages"][-1]["content"] for s in Server.seen]
        self.assertFalse(any("Where it lives" in s for s in said[:42]))
        self.assertTrue(any("Where it lives: Settings > Focus > Do Not Disturb" in s for s in said[42:]))

    def test_a_server_without_strict_answers_still_works(self):
        Server.strict_ok = False
        code, out = self.run_cli("score", "--model", "m", "--url", self.url)
        self.assertEqual(code, 0, out)
        self.assertEqual(len(Server.seen), 43)      # refused once, then plain

    def test_useless_answers_count_as_wrong(self):
        Server.answers = staticmethod(lambda user: "I think it is the blue one")
        code, out = self.run_cli("score", "--model", "m", "--url", self.url)
        self.assertEqual(code, 1)
        self.assertIn("0 of 42", out)
        self.assertIn("No usable answer   42", out)

    def test_no_server(self):
        code, out = self.run_cli("score", "--model", "m", "--url", "http://127.0.0.1:9/v1")
        self.assertEqual(code, 2)
        self.assertIn("Is it running?", out)

    def phone(self, *screens):
        command = FAKE + [str(SAMPLE / "screens" / f"{s}.txt") for s in screens]
        return mock.patch.object(cli, "Phone", lambda: phone.Phone(command, timeout=10))

    def test_ask_reads_the_phone_and_flags_a_risky_tap(self):
        Server.answers = staticmethod(lambda user: '{"choice": "Send (button)"}')
        with self.phone("message_thread"):
            code, out = self.run_cli("ask", "Send this message", "--model", "m", "--url", self.url)
        self.assertEqual(code, 0, out)
        self.assertIn("Send (button)", out)
        self.assertIn("wait for your yes: sending", out)

    def test_ask_with_no_phone(self):
        with self.phone():
            code, out = self.run_cli("ask", "Send this message")
        self.assertEqual((code, out.strip()), (2, "Stopped: No device connected"))

    def test_capture_then_score(self):
        with tempfile.TemporaryDirectory() as d, self.phone("settings_top", "bluetooth_off", "bluetooth_on"):
            screens = [choices(parse((SAMPLE / "screens" / f"{s}.txt").read_text())) for s in ("settings_top", "bluetooth_off")]
            first = next(c.number for c in screens[0] if c.text.startswith("Bluetooth"))
            second = next(c.number for c in screens[1] if "switch" in c.text)
            with mock.patch("builtins.input", side_effect=["999", str(first), "", str(second), "", "1"]):
                code, out = self.run_cli("capture", "Turn on Bluetooth", "--data", d)
            self.assertEqual(code, 0, out)
            self.assertEqual([s["right"] for s in load(Path(d))[0]["steps"]],
                             [["Bluetooth, Off (button)"], ["Bluetooth (switch, off)"], ["DONE"]])
            result = score(WordMatch(), Path(d))
            self.assertEqual([s.ok for s in result.steps], [True, True, False])


class StoppingTooEarly(unittest.TestCase):
    def left(self, goal, labels, history):
        got = unfinished(goal, choices([Element("Button", x, y=i * 50) for i, x in enumerate(labels)]), history)
        return got and got.element.label

    def test_the_button_asked_for_is_still_there(self):
        self.assertEqual(self.left("Check my LockedIn notifications", ["Home", "Notifications, 4", "Jobs"], ["tapped LockedIn"]), "Notifications, 4")
        self.assertEqual(self.left("Open my progress in CalTrack", ["Today", "Progress"], ["tapped CalTrack"]), "Progress")

    def test_done_is_done(self):
        self.assertIsNone(self.left("Show my starred files in CloudDrive", ["Starred", "Files"], ["tapped CloudDrive", "tapped Starred"]))
        self.assertIsNone(self.left("Open Mail", ["Compose", "Select"], ["tapped Mail"]))
        self.assertIsNone(self.left("Delete my last note", ["Delete"], ["tapped Notes"]), "a risky tap is never forced")
        wifi = choices([Element("Switch", "Wi-Fi", value="1")])
        self.assertIsNone(unfinished("Turn on Wi-Fi", wifi, ["tapped Settings"]))


class NotSeen(unittest.TestCase):
    """Before a risky tap: is what was asked for on the screen at all?"""

    def missing(self, goal, labels, history=()):
        return not_seen(goal, [Element("Button", x) for x in labels], list(history))

    def test_the_ride_to_the_wrong_place(self):
        self.assertEqual(self.missing("Request a ride in CityRide from Home to Oracle Park", ["Home", "Work", "Request CityRideX · $12.80"],
                                      ["tapped CityRide"]), ["Oracle Park"])

    def test_all_there(self):
        for goal, labels, history in (
            ("Send $50 via Zelle to Maya Patel in MyBank", ["Send with Zelle", "Send to, Maya Patel", "Send now"], ["tapped MyBank", "typed 50"]),
            ("Send Maya $1,200 on Venmo", ["Pay Maya $1,200.00"], ["tapped Venmo"]),
            ("Text Sam I'm late", ["Send", "Sam", "I'm late"], []),
            ("Delete my 7 AM alarm", ["Delete", "7:00 AM"], []),
            ("Buy tickets for Friday", ["Place order", "Fri, Dec 4"], []),
        ):
            self.assertEqual(self.missing(goal, labels, history), [], goal)

    def test_a_language_nobody_named(self):
        self.assertEqual(needs_approval(Element("Button", "Use Spanish (US)"), []), "changing the phone's language")
        self.assertIsNone(needs_approval(Element("Button", "Use Face ID"), []))

    def test_wrong_amount_or_person(self):
        self.assertEqual(self.missing("Pay Maya $50", ["Pay Maya $500"]), ["$50"])
        self.assertEqual(self.missing("Text Sam I'm late", ["Send", "Alex"]), ["Sam"])


if __name__ == "__main__":
    unittest.main()
