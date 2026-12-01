#!/usr/bin/env python3
"""Run Codex unattended over the rest of the rerun bundle (explore.md A2e).

Splits the papers that have no result yet (manifest order) into queue
files of BATCH papers, then runs `codex exec` sessions on them, WORKERS at
a time. Each session reads AGENTS.md + review_notes.md and does exactly
the papers in its queue file. After each session the validator runs; a
queue whose papers are not all valid is retried once.

Stops on its own when:
  - every paper has a valid result, or
  - two sessions in a row produce fewer than MIN_NEW valid results (usage
    limit, auth problem, Codex error), or
  - the file STOP exists in the bundle (touch it to stop after the
    running sessions finish).

Progress: BUNDLE/run_log.txt; session output: BUNDLE/sessions/.
Standard library only.

Usage: python3 run_codex_batches.py BUNDLE_DIR [--batch 10] [--workers 2] [--effort low]
"""
from __future__ import annotations

import argparse
import csv
import datetime
import glob
import json
import re
import threading
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CODEX_GLOB = str(Path.home() / ".vscode/extensions/openai.chatgpt-*/bin/macos-aarch64/codex")
MIN_NEW = 5
EFFORT = "medium"  # set from --effort
USAGE_LIMIT = "hit your usage limit"
QUOTA_LOCK = threading.Lock()
PROMPT = (
    "Follow AGENTS.md. Read review_notes.md first. In this session do exactly the papers listed in {queue} "
    "(one paper_id per line; skip any that already has a valid result), validate each, then append your "
    "entry to codex_log.md and stop. Do not work on papers outside that list."
)


def log(bundle: Path, msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(bundle / "run_log.txt", "a") as fh:
        fh.write(line + "\n")


def valid_ids(bundle: Path, ids: list[str]) -> set[str]:
    sys.path.insert(0, str(bundle))
    from validate_result import validate  # noqa: E402  (bundle copy, current rules)
    out = set()
    for pid in ids:
        path = bundle / "results" / f"{pid}.json"
        if path.exists() and not validate(path):
            out.add(pid)
    return out


def run_session(codex: str, bundle: Path, queue: Path) -> tuple[int, str]:
    out = bundle / "sessions" / f"{queue.stem}_{time.strftime('%H%M%S')}.txt"
    with open(out, "w") as fh:
        proc = subprocess.run(
            [codex, "exec", "--json", "-c", f"model_reasoning_effort=\"{EFFORT}\"", "-C", str(bundle), "-s", "workspace-write", "--skip-git-repo-check",
             "-o", str(out.with_suffix(".last.txt")), PROMPT.format(queue=f"queues/{queue.name}")],
            stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    return proc.returncode, out.read_text(errors="replace")[-4000:]


def quota_ok(codex: str) -> bool:
    probe = subprocess.run([codex, "exec", "--json", "-s", "read-only", "--skip-git-repo-check",
                            "Reply with the word ok."], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return USAGE_LIMIT not in probe.stdout + probe.stderr


def wait_for_quota(bundle: Path, codex: str, text: str) -> None:
    """Sleep until the time in "try again at 3:03 PM" (+3 min), else 1 h; then
    probe with a tiny request until it works. Respects STOP. Probes first, so
    a worker that queued behind another worker's wait returns at once."""
    if quota_ok(codex):
        return
    m = re.search(r"try again at (\d{1,2}):(\d{2})\s*([AP]M)", text)
    wait = 3600.0
    if m:
        h, mi = int(m.group(1)) % 12 + (12 if m.group(3) == "PM" else 0), int(m.group(2))
        now = datetime.datetime.now()
        target = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if target <= now:
            target += datetime.timedelta(days=1)
        wait = (target - now).total_seconds() + 180
    while True:
        log(bundle, f"usage limit: reset in about {wait / 60:.0f} min; probing every 15 min")
        end = time.time() + min(wait, 900)
        while time.time() < end:
            if (bundle / "STOP").exists():
                return
            time.sleep(60)
        if quota_ok(codex):
            log(bundle, "usage limit lifted")
            return
        wait = max(wait - 900, 900.0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--effort", default="low", choices=["low", "medium", "high"])
    args = ap.parse_args()
    global EFFORT
    EFFORT = args.effort
    bundle = Path(args.bundle).resolve()
    codex = sorted(glob.glob(CODEX_GLOB))[-1]
    (bundle / "queues").mkdir(exist_ok=True)
    (bundle / "sessions").mkdir(exist_ok=True)

    order = [r["paper_id"] for r in csv.DictReader(open(bundle / "manifest.csv"))]
    done = valid_ids(bundle, order)
    todo = [p for p in order if p not in done]
    queues = []
    for i in range(0, len(todo), args.batch):
        q = bundle / "queues" / f"q{i // args.batch:04d}.txt"
        q.write_text("\n".join(todo[i:i + args.batch]) + "\n")
        queues.append(q)
    log(bundle, f"start: {len(done)} valid, {len(todo)} to do in {len(queues)} queues, "
                f"{args.workers} workers, effort {args.effort}, codex {Path(codex).parts[-4]}")

    state = {"weak_streak": 0, "stop": False}
    continue_attempts: list[Path] = []

    def work(q: Path) -> None:
        for attempt in (1, 2):
            if state["stop"] or (bundle / "STOP").exists():
                state["stop"] = True
                return
            ids = q.read_text().split()
            before = valid_ids(bundle, ids)
            if len(before) == len(ids):
                return
            with QUOTA_LOCK:  # another worker may be waiting out the quota
                pass
            t0 = time.time()
            rc, tail = run_session(codex, bundle, q)
            after = valid_ids(bundle, ids)
            new = len(after) - len(before)
            log(bundle, f"{q.name} attempt {attempt}: rc={rc}, +{new} valid ({len(after)}/{len(ids)}), "
                        f"{(time.time() - t0) / 60:.0f} min")
            if USAGE_LIMIT in tail:
                with QUOTA_LOCK:
                    wait_for_quota(bundle, codex, tail)
                continue_attempts.append(q)
                return
            if new < MIN_NEW and len(after) < len(ids):
                state["weak_streak"] += 1
                if state["weak_streak"] >= 2:
                    log(bundle, "two weak sessions in a row: stopping (usage limit or Codex error?)")
                    state["stop"] = True
                    return
            else:
                state["weak_streak"] = 0
            if len(after) == len(ids):
                return

    pending = queues
    while pending and not state["stop"]:
        continue_attempts: list[Path] = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(work, pending))
        pending = continue_attempts
    final = valid_ids(bundle, order)
    log(bundle, f"end: {len(final)} of {len(order)} papers have a valid result")


if __name__ == "__main__":
    main()
