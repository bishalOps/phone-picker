import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from picker.apps import which_app  # noqa: E402
from picker.brain import Answer, WordMatch  # noqa: E402
from picker.pretend import NobodyHome, PretendPhone, WrongTap, lesson, lessons  # noqa: E402
from picker.routes import Routes, can_save, find, key  # noqa: E402
from picker.runner import _replay, run  # noqa: E402
from picker.score import load  # noqa: E402
from picker.screen import Element, choices  # noqa: E402

SETS = [ROOT / s for s in ("sample", "fresh", "third", "fourth", "fifth", "real")]
yes = lambda pick, why: True  # noqa: E731


def command(folder, say):
    return next(c for c in load(ROOT / folder) if c["say"] == say)


def items(*labels, kind="Text"):
    return choices([Element(kind, label, x=200, y=200 + 50 * i) for i, label in enumerate(labels)])


class Apps(unittest.TestCase):
    installed = ["Clock", "Notes", "Oakbank", "ShopEasy", "Settings", "Voice Memos"]
    mine = {"bank": "Oakbank", "shopping": "ShopEasy", "the lab": "Notes"}

    def test_which_app(self):
        for goal, app in [("How much do I have in checking?", "Oakbank"), ("What's in my cart?", "ShopEasy"), ("Open Oakbank", "Oakbank"),
                          ("Add a line for the lab", "Notes"), ("Record in voice memos", "Voice Memos"), ("Order me a pizza", None),
                          ("Is my package from the bank here?", None), ("Call me a cab", None), ("Take some notes", None)]:
            self.assertEqual(which_app(goal, self.installed, self.mine), app, goal)


class Keys(unittest.TestCase):
    def test_same_request_in_other_words(self):
        for a, b in [("Turn on my gym alarm", "please turn my gym alarm on"), ("What's in my cart?", "What's in the cart"),
                     ("Open my lease", "Can you open the lease, please?")]:
            self.assertEqual(key(a), key(b))

    def test_different_requests_stay_different(self):
        for a, b in [("Turn on Bluetooth", "Turn off Bluetooth"), ("Text Mom about Dad", "Text Dad about Mom"),
                     ("Set a 5 minute timer", "Set a 15 minute timer"), ("Turn on Wi-Fi", "Turn on Wi-Fi calling")]:
            self.assertNotEqual(key(a), key(b))

    def test_this_depends_on_the_app(self):
        self.assertNotEqual(key("Delete this", "Notes"), key("Delete this", "Photos"))
        self.assertEqual(key("Turn on Bluetooth", "Notes"), key("Turn on Bluetooth", None))

    def test_requests_that_mean_something_else_next_time_are_not_saved(self):
        for goal in ("Add a dinner on Monday", "What's on tomorrow", "Show next week", "Photos from last month"):
            self.assertFalse(can_save(goal), goal)
        for goal in ("Skip this song", "Order the same as last time", "Set a 5 minute timer"):
            self.assertTrue(can_save(goal), goal)


class Find(unittest.TestCase):
    def test_by_name_wherever_it_moved(self):
        self.assertEqual(find("Mom, See you Sunday!", items("Sam, hi", "Mom, On my way")).element.label, "Mom, On my way")

    def test_never_a_guess(self):
        self.assertIsNone(find("Dentist, Dec 22", items("Dentist, Jan 3", "Dentist, Dec 22, 0:31")))
        self.assertIsNone(find("28, Monday", items("28, Thursday")))                    # a date is not a name
        self.assertIsNone(find("6:15 AM, Gym", items("6:15 AM, Work")))
        self.assertIsNone(find("Send", items("Send Later")))

    def test_not_the_back_arrow(self):
        self.assertIsNone(find("Settings", choices([Element("Icon", "Settings", x=28, y=80)])))


class Replay(unittest.TestCase):
    def test_only_menus_may_be_skipped(self):
        playlist, menus = ["Library", "Playlists", "Gym Bangers", "Play", "DONE"], ("Music", "Library", "Playlists")
        hit, left = _replay(playlist, items("Gym Bangers", "Road Trip"), menus)
        self.assertEqual((hit.element.label, left), ("Gym Bangers", ["Play", "DONE"]))
        # The app opened on another playlist. Its Play button is not the one that was taught.
        self.assertIsNone(_replay(playlist, items("Play", "Shuffle"), menus)[0])

    def test_scrolls_as_taught_unless_it_is_already_there(self):
        steps = ["SCROLL", "Focus", "DONE"]
        self.assertEqual(_replay(steps, items("General"))[0].action, "scroll")
        self.assertEqual(_replay(steps, items("Focus"))[0].element.label, "Focus")


class Runs(unittest.TestCase):
    def test_every_taught_command_replays_on_another_day(self):
        for folder in SETS:
            for x in lessons(folder, WordMatch(), {}):
                if x.again is None:
                    self.assertTrue(x.first.ended == "asked" or not can_save(x.say), x.say)
                    continue
                self.assertEqual((x.wrong, x.again.ended, x.asked), ("", "done", 0), x.say)

    def test_risky_taps_ask_again_on_every_replay(self):
        for folder, say in [("third", "Get me a ride to the airport"), ("third", "Check out"), ("sample", "Send this message")]:
            routes, c = Routes(), command(folder, say)
            self.assertTrue(lesson(ROOT / folder, c, WordMatch(), routes).first.saved)
            phone, asked = PretendPhone(ROOT / folder, c), []
            got = run(say, phone, NobodyHome(), routes, lambda *_: None, lambda pick, why: asked.append(why) or False)
            self.assertEqual((got.ended, len(asked)), ("refused", 1), say)
            self.assertEqual(phone.at, len(c["steps"]) - 1)             # everything but the risky tap

    def test_a_lost_replay_asks_the_owner_and_never_taps_alone(self):
        c, routes = command("third", "Open my lease"), Routes()
        routes.save(c["say"], ["Files", "Rental agreement.pdf", "DONE"])
        phone, seen = PretendPhone(ROOT / "third", c), []
        got = run(c["say"], phone, WordMatch(), routes, lambda pick, options: seen.append(pick) or phone.right(options), yes)
        self.assertEqual((got.ended, got.saved, got.by["route"]), ("done", True, 1))
        self.assertEqual(len(seen), 2)
        self.assertEqual(routes.get(c["say"]), ["Files", "Lease 2026.pdf, Yesterday", "DONE"])

    def test_the_owner_can_stop_a_first_run(self):
        c = command("fresh", "Record a video")
        phone, routes = PretendPhone(ROOT / "fresh", c), Routes()
        self.assertEqual(run(c["say"], phone, WordMatch(), routes, lambda *_: None, yes).ended, "stopped")
        self.assertEqual((phone.taps, routes.saved), (0, {}))

    def test_a_misread_switch_is_not_toggled_back(self):
        class Stuck:
            taps = 0

            def look(self):
                return "Settings", [Element("Switch", "Low Power Mode", value="0", x=200, y=300)]

            def tap(self, element):
                self.taps += 1

        phone = Stuck()
        done = type("P", (), {"pick": lambda self, *a: Answer(1, 0.0)})()
        got = run("Turn on low power mode", phone, done, Routes(), lambda pick, options: pick, yes)
        self.assertEqual((got.ended, phone.taps), ("done", 1))

    def test_a_named_app_is_found_without_the_model(self):
        c, routes = command("third", "How much do I have in checking?"), Routes()
        routes.name("bank", "Oakbank")
        phone = PretendPhone(ROOT / "third", c)
        got = run(c["say"], phone, WordMatch(), routes, lambda pick, options: phone.right(options), yes)
        self.assertEqual((got.by["map"], got.steps[0]), (1, "Oakbank"))

    def test_an_app_name_does_not_pull_a_setting_out_of_settings(self):
        c, seen = command("third", "Stop the News app from sending me notifications"), []
        home = [Element("Icon", a, x=200, y=200 + i) for i, a in enumerate(("News", "Settings"))]
        phone = type("H", (), {"look": lambda self: (None, home)})()
        run(c["say"], phone, NobodyHome(), Routes(), lambda pick, options: seen.append(pick.element.label), yes)
        self.assertEqual(seen, ["Settings"])

    def test_the_pretend_phone_notices_a_wrong_tap(self):
        with self.assertRaises(WrongTap):
            PretendPhone(ROOT / "third", command("third", "Open my lease")).tap(Element("Icon", "Mail"))

    def test_kept_on_disk(self):
        with tempfile.TemporaryDirectory() as d:
            file = Path(d, "my-phone.json")
            routes = Routes(file)
            routes.save("Open my lease", ["Files", "DONE"])
            routes.name("Bank", "Oakbank")
            again = Routes(file)
            self.assertEqual((again.get("open the lease"), again.apps), (["Files", "DONE"], {"bank": "Oakbank"}))
            again.forget("Open my lease")
            self.assertEqual(json.loads(file.read_text())["routes"], {})


if __name__ == "__main__":
    unittest.main()
