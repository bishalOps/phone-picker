"""Opens every app once and writes down its first screen: the item list, the raw tree and a picture.

    python3 ios/look.py apps out
"""
import json
import sys
import time
from pathlib import Path

from sim import Sim, boot, bundle_of, sh, write

apps, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
began = time.time()
sim = Sim(boot())
print(f"started after {time.time() - began:.0f} s", flush=True)
sim.start(apps / "wda.app")
print(f"WebDriverAgent answers after {time.time() - began:.0f} s, screen {sim.width}x{sim.height}", flush=True)
bundles = {}
for a in sorted(apps.glob("*.app")):
    if a.name != "wda.app":
        sh("xcrun", "simctl", "install", sim.udid, a)
        bundles[a.stem] = bundle_of(a)
        sh("xcrun", "simctl", "privacy", sim.udid, "grant", "all", bundles[a.stem], check=False)
(out / "bundles.json").write_text(json.dumps(bundles, indent=1))
print(f"{len(bundles)} apps installed after {time.time() - began:.0f} s", flush=True)
for name, bundle in [("home", None), *bundles.items()]:
    try:
        sim.home() if bundle is None else sim.launch(bundle)
        time.sleep(2)
        t = time.time()
        text = write(sim.look())
        took = time.time() - t
        (out / f"{name}.txt").write_text(text)
        (out / f"{name}.icons.json").write_text(json.dumps(sim.icons))
        (out / f"{name}.json").write_text(json.dumps(sim.tree))
        sim.picture(out / f"{name}.png")
        print(f"\n=== {name}: {text.count(chr(10))} items, read in {took:.1f} s, app {sim.app()}\n{text}", flush=True)
    except Exception as e:      # noqa: BLE001
        print(f"\n=== {name}: {type(e).__name__} {e}", flush=True)
