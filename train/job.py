"""What runs on the GPU machine.

    look                         report what the machine has
    train 2b 4b                  train these models side by side, one per GPU, then score each
    train 4b --cards 2 --real 20000   one model on two GPUs, with that many taps from real recordings
    score 2b 4b --base           score the models as they come, for comparison
    check a.gguf --sets fifth    score a file that's already trained, no GPU needed
    --trial                      a few steps with a small model on a CPU, to test this file

Everything worth keeping ends up in /kaggle/working (or --out).
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import os
import random
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MODELS = {"0.8b": "Qwen/Qwen3.5-0.8B", "2b": "Qwen/Qwen3.5-2B", "4b": "Qwen/Qwen3.5-4B"}
BATCH = {"0.8b": 8, "2b": 8, "4b": 4}
WORK = Path("/tmp/work")
PORT = 8090
# One fixed build, so two runs can be compared.
LLAMA = "b13368"
CUDA = ("cuda-12.8", "cuda-13.5")


def say(*words) -> None:
    print(time.strftime("%H:%M:%S"), *words, flush=True)


def run(cmd: list, check: bool = True, **kw) -> int:
    say("$", " ".join(str(c) for c in cmd)[:300])
    code = subprocess.run([str(c) for c in cmd], **kw).returncode
    if check and code:
        raise SystemExit(f"That failed with code {code}.")
    return code


def look() -> None:
    for cmd in ("nvidia-smi", "python --version", "nproc", "free -g", "df -h /kaggle/working /tmp",
                "pip list 2>/dev/null | grep -iE '^(torch|transformers|peft|accelerate|trl|gguf|tokenizers|numpy|triton) '",
                "curl -sSI https://huggingface.co/Qwen/Qwen3.5-2B/resolve/main/config.json | head -1",
                "curl -s https://api.github.com/repos/ggml-org/llama.cpp/releases/latest | grep browser_download_url | grep ubuntu"):
        print(f"\n$ {cmd}", flush=True)
        subprocess.run(cmd, shell=True)


# ---- llama.cpp: turns the trained model into a phone-sized file and serves it

def llama() -> tuple[Path, Path]:
    """The official build and its source, both from the same release."""
    home = WORK / "llama"
    if (home / "ready").exists():
        return Path((home / "ready").read_text()), home / "src"
    home.mkdir(parents=True, exist_ok=True)
    gpu = shutil.which("nvidia-smi") is not None
    tries = [[f"{kind}llama-{LLAMA}-bin-ubuntu-{v}-x64.tar.gz" for kind in ("", "cudart-")] for v in CUDA if gpu]
    tries.append([f"llama-{LLAMA}-bin-ubuntu-x64.tar.gz"])
    folder = None
    for names in tries:
        spot = home / names[0].removesuffix(".tar.gz")
        try:
            for name in names:
                say("Getting", name)
                urllib.request.urlretrieve(f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA}/{name}", home / name)
                with tarfile.open(home / name) as t:
                    t.extractall(spot, filter="data")
        except OSError as e:
            say("Couldn't get it:", e)
            continue
        found = list(spot.rglob("llama-server"))
        if not found:
            continue
        folder = found[0].parent
        for lib in {p.parent for p in spot.rglob("*.so*")}:
            if lib != folder:
                for f in lib.glob("*.so*"):
                    shutil.copy(f, folder)
        if subprocess.run([folder / "llama-server", "--version"], env=paths(folder)).returncode == 0:
            break
        say("That build doesn't run here.")
        folder = None
    if folder is None:
        raise SystemExit("No llama.cpp build runs on this machine.")
    run(["git", "clone", "-q", "--depth", "1", "--branch", LLAMA, "https://github.com/ggml-org/llama.cpp", home / "src"])
    (home / "ready").write_text(str(folder))
    return folder, home / "src"


def paths(folder: Path) -> dict:
    return os.environ | {"LD_LIBRARY_PATH": f"{folder}:{os.environ.get('LD_LIBRARY_PATH', '')}"}


def shrink(model: Path, out: Path) -> Path:
    """The whole model as one 4-bit file, the size a phone can hold."""
    folder, src = llama()
    big = WORK / f"{out.stem}-f16.gguf"
    run([sys.executable, src / "convert_hf_to_gguf.py", model, "--outfile", big, "--outtype", "f16"],
        env=os.environ | {"PYTHONPATH": str(src / "gguf-py")})
    run([folder / "llama-quantize", big, out, "Q4_K_M"], env=paths(folder), stdout=subprocess.DEVNULL)
    big.unlink()
    say(f"{out.name}: {out.stat().st_size / 1e9:.2f} GB")
    return out


def score(gguf: Path, name: str, out: Path, port: int, extra: list[str], sets: list[str], code: str = "on") -> None:
    """Serves the file and runs the picker's own test over it."""
    folder, _ = llama()
    log = open(out / f"server-{name}.log", "w")
    gpu = ["-ngl", "99"] if shutil.which("nvidia-smi") else []
    server = subprocess.Popen([folder / "llama-server", "-m", gguf, "--port", str(port), "-c", "8192", "-np", "1", "--jinja",
                               "--chat-template-kwargs", '{"enable_thinking": false}', *gpu], env=paths(folder), stdout=log, stderr=log)
    try:
        for _ in range(180):
            try:
                if urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5).status == 200:
                    break
            except OSError:
                time.sleep(2)
            if server.poll() is not None:
                raise SystemExit(f"The server stopped. See server-{name}.log.")
        check_prompt(port)
        run([sys.executable, "-m", "picker", "compare", "--model", name, "--url", f"http://127.0.0.1:{port}/v1",
             "--data", *sets, "--help-from-code", code, "--summary", out / f"{name}.md", "--save", out / f"{name}.json", *extra], cwd=REPO, check=False)
    finally:
        server.terminate()
        server.wait(30)


def check_prompt(port: int) -> None:
    """The server must build the prompt the way training did, thinking switched off."""
    body = json.dumps({"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]}).encode()
    try:
        ask = urllib.request.Request(f"http://127.0.0.1:{port}/apply-template", body, {"Content-Type": "application/json"})
        say("The server's prompt:", json.dumps(json.load(urllib.request.urlopen(ask, timeout=30)).get("prompt")))
    except OSError as e:
        say("Couldn't check the prompt:", e)


def sets() -> list[str]:
    """The newest set first: it's the one that decides."""
    return [str(REPO / s) for s in ("android", "real", "top", "fifth", "fourth", "third", "fresh", "sample") if (REPO / s / "commands.json").exists()]


def add_real(folder: Path, most: int) -> None:
    """Mixes taps from real recordings (train/android.py, kept on the branch `data`) into the practice."""
    sys.path.insert(0, str(REPO))
    from picker.brain import SYSTEM_NAMES
    from make import TESTS, words       # next to this file
    tests = [words(c["say"]) for s in TESTS for c in json.loads((REPO / s / "commands.json").read_text(encoding="utf-8"))]
    run(["git", "-C", REPO, "fetch", "-q", "--depth", "1", "origin", "data"])
    packed = subprocess.run(["git", "-C", str(REPO), "show", "FETCH_HEAD:android.jsonl.gz"], check=True, capture_output=True).stdout
    # The test on apps set aside comes along too.
    shelf = subprocess.run(["git", "-C", str(REPO), "archive", "FETCH_HEAD", "android"], check=True, capture_output=True).stdout
    subprocess.run(["tar", "x", "-C", str(REPO)], input=shelf, check=True)
    rows = [json.loads(line) for line in gzip.decompress(packed).decode().splitlines()]
    rng = random.Random(5)
    rng.shuffle(rows)
    per_app, close, keep = collections.Counter(), {}, []
    for r in rows:
        say_ = r["user"].split("\n", 1)[0].removeprefix("Request: ")
        if say_ not in close:
            w = words(say_)
            close[say_] = any(w and len(w & t) / len(w | t) >= 0.6 for t in tests)
        if close[say_] or per_app[r["app"]] >= 100 or len(r["user"]) > 3200:
            continue            # too near a test command, enough of this app, or very long
        per_app[r["app"]] += 1
        keep.append({k: r[k] for k in ("user", "answer", "tag")})
    say(f"{len(rows)} real taps, {len(keep)} after leaving out {sum(close.values())} requests like a test's and capping each of {len(per_app)} apps")
    rows = keep
    ours = (folder / "train.jsonl").read_text(encoding="utf-8").splitlines()
    say(f"{len(ours)} iPhone examples and {min(most, len(rows))} of {len(rows)} real taps")
    lines = ours + [json.dumps({"system": SYSTEM_NAMES} | r, ensure_ascii=False) for r in rows[:most]]
    rng.shuffle(lines)
    (folder / "train.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def download(repo: str) -> Path:
    from huggingface_hub import snapshot_download
    return Path(snapshot_download(repo, allow_patterns=["*.json", "*.safetensors", "*.txt", "*.jinja"]))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=("look", "train", "score", "check"))
    p.add_argument("models", nargs="*")
    p.add_argument("--out", default="/kaggle/working")
    p.add_argument("--sets", nargs="*", default=[], help="for check: which test sets")
    p.add_argument("--code", default="both", help="for check: the map and rules, on, off or both")
    p.add_argument("--notes", default="off", help="for check: notes on what each app is for, on, off or both")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--real", type=int, default=0, help="how many taps from real recordings to add")
    p.add_argument("--cards", type=int, default=1, help="GPUs per model")
    p.add_argument("--epochs", type=float, default=2)
    p.add_argument("--hours", type=float, default=3)
    p.add_argument("--lr", type=float, default=1e-4)
    p.add_argument("--more", action="store_true", help="go on from the adapter an earlier job left (launch.py --after)")
    p.add_argument("--skip", type=int, default=0, help="how many examples that job already saw")
    p.add_argument("--base", action="store_true", help="afterwards, score the untrained models on the newest set too")
    p.add_argument("--trial", action="store_true")
    o = p.parse_args()
    if o.what == "look":
        look()
        return 0
    out = Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    if o.what == "check":
        for file in o.models:
            score(Path(file).resolve(), Path(file).stem, out, PORT, ["--no-examples", "--app-notes", o.notes], [str(REPO / s) for s in o.sets] or sets()[:1], o.code)
        return 0
    run([sys.executable, "-m", "pip", "install", "-q", "transformers==5.27.1", "peft==0.22.0", "huggingface_hub", "sentencepiece", "safetensors"])

    if o.what == "score":
        for m in o.models:
            gguf = shrink(download(MODELS[m]), WORK / f"base-{m}.gguf")
            score(gguf, f"base-{m}", out, PORT, [], sets())
        return 0

    run([sys.executable, REPO / "train/make.py", "--out", WORK / "data", "--rounds", "1" if o.trial else o.rounds])
    if o.real:
        add_real(WORK / "data", o.real)

    old = {m: next(iter(sorted(Path("/kaggle/input").rglob(f"adapter-{m}"))), None) for m in o.models} if o.more else {}
    if o.more and None in old.values():
        raise SystemExit("The earlier job's adapter isn't here: " + ", ".join(map(str, Path("/kaggle/input").glob("*/*/*"))))

    def begin(i: int, m: str, cards: int) -> subprocess.Popen:
        log = open(out / f"train-{m}.log", "a")
        start = ["-m", "torch.distributed.run", "--nproc_per_node", cards] if cards > 1 else ["-u"]
        cmd = [sys.executable, *start, REPO / "train/train.py", "--model", MODELS[m], "--data", WORK / "data", "--out", WORK / f"tuned-{m}",
               "--batch", BATCH[m], "--group", 16 // BATCH[m] // cards, "--epochs", o.epochs, "--hours", o.hours, "--lr", o.lr]
        if o.more:
            cmd[-10:-10] = ["--adapter", old[m], "--skip", o.skip]
        if o.trial:
            cmd = cmd[:-8] + ["--batch", 2, "--group", 1, "--steps", 6]
        say(f"Training {m} on {cards} GPU{'s' if cards > 1 else ''}")
        return subprocess.Popen([str(c) for c in cmd], stdout=log, stderr=subprocess.STDOUT, env=os.environ | {
            "CUDA_VISIBLE_DEVICES": ",".join(str(i * cards + c) for c in range(cards)), "NCCL_P2P_DISABLE": "1", "PYTHONUNBUFFERED": "1",
            "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True", "TOKENIZERS_PARALLELISM": "false"})

    jobs, shown, began = {m: begin(i, m, o.cards) for i, m in enumerate(o.models)}, {m: 0 for m in o.models}, time.time()
    while True:
        busy = [m for m, j in jobs.items() if j.poll() is None]
        for m in jobs:
            text = (out / f"train-{m}.log").read_text(errors="replace")
            for line in text[shown[m]:].splitlines():
                if line[:2].isdigit() and "%|" not in line:
                    print(f"[{m}] {line}", flush=True)
            shown[m] = len(text)
        if o.cards > 1 and time.time() - began < 3600 and any(jobs[m].returncode for m in jobs if m not in busy):
            say("Two GPUs together didn't work here. The end of the log, then again on one:")
            print((out / f"train-{o.models[0]}.log").read_text(errors="replace")[-3500:], flush=True)
            o.cards = 1
            jobs = {o.models[0]: begin(0, o.models[0], 1)}
            continue
        if not busy:
            break
        time.sleep(20)
    good = True
    for m, j in jobs.items():
        if j.returncode:
            good = False
            say(f"Training {m} failed. The end of its log:")
            print((out / f"train-{m}.log").read_text(errors="replace")[-3500:], flush=True)
            continue
        gguf = shrink(WORK / f"tuned-{m}", out / f"picker-{m}.gguf")
        shutil.copy(WORK / f"tuned-{m}" / "how.json", out / f"how-{m}.json")
        if (WORK / f"tuned-{m}" / "adapter").exists():      # small, and lets a later job go on from here
            shutil.copytree(WORK / f"tuned-{m}" / "adapter", out / f"adapter-{m}", dirs_exist_ok=True)
        shutil.rmtree(WORK / f"tuned-{m}")
        score(gguf, f"picker-{m}", out, PORT, ["--no-examples", "--app-notes", "on"], sets()[-1:] if o.trial else sets(), "both")
    if o.base:
        for m in o.models:
            gguf = shrink(download(MODELS[m]), WORK / f"base-{m}.gguf")
            score(gguf, f"base-{m}", out, PORT, [], sets()[:1])
            gguf.unlink()
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
