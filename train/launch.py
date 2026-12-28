"""Starts a job on Kaggle's free GPUs, waits for it, and brings back what it wrote.

Runs on GitHub (see .github/workflows/train.yml). It signs in with the KAGGLE_API_TOKEN secret,
which only the owner can set and nobody can read back. Needs: pip install kaggle
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = "https://github.com/bishalOps/phone-picker"
# What runs on Kaggle: fetch this repo at one exact commit, then start the job.
BOOT = """import subprocess, sys
subprocess.run(["git", "clone", "-q", {repo!r}, "/tmp/repo"], check=True)
subprocess.run(["git", "-C", "/tmp/repo", "checkout", "-q", {commit!r}], check=True)
sys.exit(subprocess.run([sys.executable, "-u", "/tmp/repo/train/job.py", *{args!r}], cwd="/tmp/repo").returncode)
"""


def say(*words) -> None:
    print(*words, flush=True)


def patient(call, *args, tries: int = 6, **kwargs):
    """Kaggle's API stumbles now and then. A job that runs for hours shouldn't be lost to that."""
    for n in range(tries):
        try:
            return call(*args, **kwargs)
        except Exception as e:          # noqa: BLE001  the client raises many kinds
            if n == tries - 1:
                raise
            say(f"  Kaggle didn't answer ({type(e).__name__}), trying again")
            time.sleep(20 * (n + 1))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True, help="the job's name on Kaggle")
    p.add_argument("--commit", required=True)
    p.add_argument("--hours", type=float, default=5.5, help="stop waiting after this long; the job itself goes on")
    p.add_argument("--limit", type=float, default=9, help="Kaggle stops the job after this many hours")
    p.add_argument("--out", default="out")
    p.add_argument("--keep", default=r".*\.(json|md|txt|log)$", help="which files to bring back")
    p.add_argument("--collect", action="store_true", help="don't start anything, only fetch the last run")
    p.add_argument("--after", help="a finished job whose files this one needs")
    p.add_argument("--peek", action="store_true", help="only say how the last run is doing")
    p.add_argument("args", nargs="*", help="passed on to job.py")
    o = p.parse_args()

    if not os.environ.get("KAGGLE_API_TOKEN"):
        say("The secret KAGGLE_API_TOKEN isn't set in this repository.")
        return 2
    from kaggle.api.kaggle_api_extended import KaggleApi
    api = KaggleApi()
    api.authenticate()
    user = api.get_config_value("username")
    if not user:
        say("Kaggle didn't accept the token. Make a new one and replace the secret.")
        return 2
    say(f"::add-mask::{user}")
    say("Signed in to Kaggle.")
    subprocess.run(["kaggle", "quota"], check=False)

    job = f"{user}/{o.name}"
    if not o.collect and not o.peek:
        with tempfile.TemporaryDirectory() as d:
            Path(d, "run.py").write_text(BOOT.format(repo=REPO, commit=o.commit, args=o.args), encoding="utf-8")
            Path(d, "kernel-metadata.json").write_text(json.dumps({
                "id": job, "title": o.name, "code_file": "run.py", "language": "python", "kernel_type": "script",
                "is_private": "true", "enable_gpu": "true", "enable_internet": "true",
                "kernel_sources": [f"{user}/{o.after}"] if o.after else [],
            }), encoding="utf-8")
            # Not retried: a second push would start a second job.
            reply = api.kernels_push(d, timeout=str(int(o.limit * 3600)), acc="NvidiaTeslaT4")
        if getattr(reply, "error", ""):
            say(f"Kaggle refused the job: {reply.error}")
            return 1
        say(f"Started {o.name}, version {getattr(reply, 'version_number', '?')}.")
        time.sleep(30)

    end, last = time.time() + o.hours * 3600, ""
    while True:
        status = patient(api.kernels_status, job)
        now = str(getattr(status, "status", status)).rsplit(".", 1)[-1].upper()
        if now != last:
            say(f"{time.strftime('%H:%M:%S')}  {now}  {getattr(status, 'failure_message', '') or ''}")
            last = now
        if now not in ("QUEUED", "RUNNING", "NEW_SCRIPT"):
            break
        if o.peek:
            try:
                show(api.kernels_logs(job) or "", 60)
            except Exception as e:      # noqa: BLE001
                say(f"No log yet: {type(e).__name__}")
            return 0
        if time.time() > end:
            say("Still going. Fetch the results later with --collect.")
            return 3
        time.sleep(30)

    out = Path(o.out)
    out.mkdir(parents=True, exist_ok=True)
    try:
        patient(api.kernels_output, job, path=str(out), file_pattern=o.keep, force=True, page_size=100, tries=3)
    except Exception as e:              # noqa: BLE001
        say(f"Couldn't fetch the files: {e}")
    try:
        log = patient(api.kernels_logs, job, tries=3) or ""
    except Exception as e:              # noqa: BLE001
        log = f"Couldn't fetch the log: {e}"
    (out / "kaggle.log").write_text(log, encoding="utf-8")
    say("\n--- the job's log ---")
    show(log, 400)
    return 0 if now == "COMPLETE" else 1


def show(log: str, most: int) -> None:
    lines = [x for x in readable(log).splitlines() if x.strip() and "%|" not in x]
    say("\n".join(x[:400] for x in lines[-most:]))


def readable(log: str) -> str:
    """Kaggle hands the log back as a JSON list of pieces."""
    try:
        return "".join(piece.get("data", "") for piece in json.loads(log))
    except (ValueError, AttributeError, TypeError):
        return log


if __name__ == "__main__":
    sys.exit(main())
