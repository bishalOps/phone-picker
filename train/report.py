"""Prints what a training job brought back: how the training went, every score, every wrong pick.

    python3 train/report.py out
"""
import json
import re
import sys
from pathlib import Path


def main(folder: Path) -> None:
    for log in sorted(folder.glob("train-*.log")):
        print(f"\n## {log.stem}")
        lines = [x for x in log.read_text(errors="replace").splitlines() if re.match(r"\d\d:\d\d:\d\d ", x)]
        steps = [x for x in lines if re.search(r"step \d+/", x)]
        keep = set(steps[:: max(1, len(steps) // 12)] + steps[-1:])
        print("\n".join(x for x in lines if x not in steps or x in keep))
        other = [x for x in log.read_text(errors="replace").splitlines() if x.strip() and x not in lines and "%|" not in x]
        first = next((i for i, x in enumerate(other) if "Traceback" in x or "Error" in x), None)
        if first is not None:
            print("Something broke along the way:\n  " + "\n  ".join(x[:300] for x in other[max(0, first - 5):first + 70]))
    for file in sorted(folder.glob("*.json")):
        runs = json.loads(file.read_text())
        if not isinstance(runs, list):
            continue
        for run in runs:
            steps = run["steps"]
            said = {}
            for s in steps:
                said[s["say"]] = said.get(s["say"], True) and s["ok"]
            print(f"\n## {run['picker']} on {Path(run['data']).name}, map and rules {'on' if run['helped'] else 'off'}, app notes {'on' if run.get('about') else 'off'}: {sum(s['ok'] for s in steps)} of {len(steps)} taps, {sum(said.values())} of {len(said)} commands")
            risky = [s for s in steps if s["risky"] and s["ok"]]
            home = [s for s in steps if s["screen"] in ("home", "apps") or s["screen"].startswith("home_")]
            print(f"  picking the app: {sum(s['ok'] for s in home)} of {len(home)}, inside apps: {sum(s['ok'] for s in steps if s not in home)} of {len(steps) - len(home)}")
            print(f"  risky taps held for a yes: {sum(bool(s['approval']) for s in risky)} of {len(risky)} picked")
            for s in steps:
                if not s["ok"]:
                    print(f"  {'[map] ' if s['by_code'] else ''}{s['say']!r} on {s['screen']}: wanted {' or '.join(s['right'])}, picked {s['picked']}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
