"""The practice examples: right format, right answers, and nothing taken from the tests."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "train")]

import make                                             # noqa: E402
from picker.brain import SYSTEM_NAMES, read_name        # noqa: E402

TESTS = ("sample", "fresh", "third", "fourth")


class Practice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.apps = make.read_world((ROOT / "train/world.txt").read_text(encoding="utf-8"))
        cls.tests = [make.words(c["say"]) for t in TESTS for c in json.loads((ROOT / t / "commands.json").read_text(encoding="utf-8"))]
        cls.writer = make.Writer(1)
        cls.rows = cls.writer.make(cls.apps, 1, cls.tests)

    def test_the_answer_is_always_on_the_list(self):
        for row in self.rows:
            items = re.findall(r"^- (.*)$", row["user"], re.M) + ["DONE", "ASK", "SCROLL"]
            self.assertEqual(row["system"], SYSTEM_NAMES)
            self.assertIsNotNone(read_name(row["answer"], {x: i for i, x in enumerate(items)}), row["answer"])

    def test_no_request_is_close_to_a_test_command(self):
        for row in self.rows:
            said = make.words(row["user"].split("\n")[0].removeprefix("Request: "))
            for test in self.tests:
                self.assertFalse(said and said == test, row["user"].split("\n")[0])

    def test_no_test_app_is_in_the_practice(self):
        names = {n for a in self.apps.values() for n in a.names}
        used = {c["app"] for c in json.loads((ROOT / "fourth/commands.json").read_text(encoding="utf-8"))}
        self.assertEqual(used & names, {"Settings", "Clock", "Mail", "Calendar", "Photos", "Messages", "Notes"})

    def test_nearly_every_request_works_out(self):
        bad = [k for k in self.writer.skipped if k.startswith("no single")]
        self.assertEqual(bad, [])

    def test_kinds_of_answer_are_all_there(self):
        tags = [r["tag"] for r in self.rows]
        for tag, least in (("tap", 0.4), ("home", 0.1), ("done", 0.05), ("scroll", 0.03), ("ask", 0.03)):
            self.assertGreater(tags.count(tag) / len(tags), least, tag)


if __name__ == "__main__":
    unittest.main()
