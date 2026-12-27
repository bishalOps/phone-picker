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
from picker.guard import needs_approval  # noqa: E402
from picker.score import load, score  # noqa: E402
from picker.screen import Element, background, choices, parse  # noqa: E402

SAMPLE = ROOT / "sample"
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
                            ("Button", "PAY WITH APPLE PAY"), ("Link", "Place order"), ("StaticText", "Erase iPhone")]:
            self.assertTrue(self.held(kind, label), label)

    def test_vague_button_takes_its_meaning_from_the_screen(self):
        self.assertIn("losing something", self.held("Button", "OK", "Delete 14 photos?"))
        self.assertIsNone(self.held("Button", "OK", "Welcome"))

    def test_lets_ordinary_taps_through(self):
        for kind, label in [("Button", "Play"), ("Switch", "Share Across Devices"), ("Button", "Sender"),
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


class Sample(unittest.TestCase):
    def test_every_right_answer_is_on_its_list(self):
        result = score(WordMatch(), SAMPLE)
        self.assertEqual([s for s in result.steps if not s.listed], [])
        self.assertEqual(len(load(SAMPLE)), 20)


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

            def pick(self, goal, options, notes, history):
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
        for eyes in EYES:
            self.assertIn(f"| m | {eyes} | 1 of 42 (2%) |", summary)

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


if __name__ == "__main__":
    unittest.main()
