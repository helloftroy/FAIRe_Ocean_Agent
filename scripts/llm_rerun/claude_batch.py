#!/usr/bin/env python3
"""Finish the LLM rerun with the Claude API (Message Batches, Sonnet 5.5),
explore.md A2e, 2026-12-01. Same task, same output format and the same
validator as the Codex sessions (AGENTS.md), one request per paper.

Hard budget: every submit estimates its cost and refuses if the money
already spent plus everything still pending plus this batch would pass
--budget (default 50 USD). Actual cost is computed from each result's
token usage at batch prices and kept in BUNDLE/claude_ledger.json.

Commands (BUNDLE = data/llm_rerun_2026-11-30):
  submit  BUNDLE --n 500 [--out results] [--order reverse|forward] [--ids FILE]
          papers without a valid result in OUT; Claude takes the manifest
          from the END (reverse) so it does not collide with Codex, which
          works from the front. A valid result is never overwritten.
  retry   BUNDLE [--out results]
          papers whose Claude result failed validation, once, with the
          validator's errors shown to the model.
  collect BUNDLE    fetch every ended batch, write + validate results, cost
  status  BUNDLE    batches, spend, papers done
  compare BUNDLE    Claude pilot (results_claude_pilot) vs Codex (results)

The API key is read from ANTHROPIC_API_KEY (environment or .env).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MODEL = "claude-sonnet-5-5"
# Sonnet 5.5 batch prices, USD per million tokens (standard $2 / $10, batch
# 50%; cache reads $0.10 standard -> $0.05; 5-minute cache writes 1.25x).
PRICE = {"input": 1.0, "output": 5.0, "cache_read": 0.05, "cache_write": 1.25}
MAX_TOKENS = 8000
EST_OUTPUT_TOKENS = 1600
BYTES_PER_TOKEN = 3.0  # conservative (Sonnet 5 tokenizer counts more tokens)

INTRO = """You read one eDNA / microbial ecology paper and write what its Methods
report, as one JSON object, for the FAIRe (FAIR eDNA) metadata standard.
Each value must be backed by a verbatim quote from the paper text you are
given. Missing is fine; guessing is not. The paper text starts with a
header and "Regex hints" from a regex search: the hints may be wrong or
incomplete, never copy them without a quote from the paper text.

Reply with the JSON object only (no prose, no code fence). Set "paper_id"
to the paper id given in the header.
"""


def load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(REPO / ".env", override=False)
    except ImportError:
        pass


def system_prompt(bundle: Path) -> str:
    agents = (bundle / "AGENTS.md").read_text()
    rules = agents[agents.index("## Output format"):]
    example = (bundle / "example_result.json").read_text()
    return f"{INTRO}\n{rules}\n\n## Worked example (a finished, valid result)\n\n{example}\n"


def validator(bundle: Path):
    sys.path.insert(0, str(bundle))
    from validate_result import validate  # noqa: E402
    return validate


def ledger_path(bundle: Path) -> Path:
    return bundle / "claude_ledger.json"


def read_ledger(bundle: Path) -> dict:
    p = ledger_path(bundle)
    return json.loads(p.read_text()) if p.exists() else {"batches": [], "spent": 0.0}


def write_ledger(bundle: Path, ledger: dict) -> None:
    tmp = ledger_path(bundle).with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, indent=1))
    tmp.replace(ledger_path(bundle))


def observed_cost_per_paper(bundle: Path) -> float | None:
    """Measured cost of first-pass papers so far, with a 15% margin."""
    done = [b for b in read_ledger(bundle)["batches"] if b.get("collected") and b["kind"] == "first"]
    n = sum(len(b["papers"]) for b in done)
    return 1.15 * sum(b["cost"] for b in done) / n if n >= 200 else None


def estimate(bundle: Path, pids: list[str], sys_bytes: int) -> float:
    per = observed_cost_per_paper(bundle)
    if per is not None:
        return per * len(pids)
    paper_tokens = sum((bundle / "papers" / f"{p}.md").stat().st_size for p in pids) / BYTES_PER_TOKEN
    sys_tokens = sys_bytes / BYTES_PER_TOKEN
    # worst case: the shared prompt is written to cache once per request
    return (paper_tokens * PRICE["input"] + len(pids) * sys_tokens * PRICE["cache_write"]
            + len(pids) * EST_OUTPUT_TOKENS * PRICE["output"]) / 1e6


def cost_of(usage) -> float:
    return (usage.input_tokens * PRICE["input"] + usage.output_tokens * PRICE["output"]
            + (getattr(usage, "cache_read_input_tokens", 0) or 0) * PRICE["cache_read"]
            + (getattr(usage, "cache_creation_input_tokens", 0) or 0) * PRICE["cache_write"]) / 1e6


def request(pid: str, bundle: Path, system: str, extra: list | None = None):
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    messages = [{"role": "user", "content": (bundle / "papers" / f"{pid}.md").read_text()}]
    messages += extra or []
    return Request(custom_id=pid[:64], params=MessageCreateParamsNonStreaming(
        model=MODEL, max_tokens=MAX_TOKENS,
        thinking={"type": "between_tools"},  # Sonnet 5.5: no thinking before the answer
        output_config={"effort": "medium"},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=messages))


def guard(bundle: Path, ledger: dict, est: float, budget: float) -> None:
    pending = sum(b["estimate"] for b in ledger["batches"] if not b.get("collected"))
    total = ledger["spent"] + pending + est
    print(f"spent ${ledger['spent']:.2f}, pending estimate ${pending:.2f}, this batch ${est:.2f} "
          f"-> ${total:.2f} of ${budget:.2f}")
    if total > budget:
        sys.exit("refused: would pass the budget. Submit fewer papers (--n) or raise --budget.")


def submit(args) -> None:
    bundle = Path(args.bundle).resolve()
    out = bundle / args.out
    out.mkdir(exist_ok=True)
    validate = validator(bundle)
    ledger = read_ledger(bundle)
    in_flight = {p for b in ledger["batches"] if not b.get("collected") for p in b["papers"]}
    if args.ids:
        order = [line.strip() for line in open(args.ids) if line.strip()]
    else:
        order = [r["paper_id"] for r in csv.DictReader(open(bundle / "manifest.csv"))]
        if args.order == "reverse":
            order = order[::-1]
    todo = []
    for pid in order:
        if pid in in_flight:
            continue
        res = out / f"{pid}.json"
        if res.exists() and not validate(res):
            continue
        # Claude never redoes a paper that already has a valid Codex result
        main = bundle / "results" / f"{pid}.json"
        if args.out == "results" and main.exists() and not validate(main):
            continue
        todo.append(pid)
        if len(todo) >= args.n:
            break
    if not todo:
        print("nothing to submit")
        return
    system = system_prompt(bundle)
    est = estimate(bundle, todo, len(system.encode()))
    guard(bundle, ledger, est, args.budget)
    import anthropic
    batch = anthropic.Anthropic().messages.batches.create(requests=[request(p, bundle, system) for p in todo])
    ledger["batches"].append({"id": batch.id, "kind": "first", "out": args.out, "papers": todo, "estimate": est,
                              "submitted": time.strftime("%Y-%m-%d %H:%M:%S"), "collected": False})
    write_ledger(bundle, ledger)
    print(f"submitted {batch.id}: {len(todo)} papers, estimate ${est:.2f}")


def retry(args) -> None:
    bundle = Path(args.bundle).resolve()
    validate = validator(bundle)
    ledger = read_ledger(bundle)
    done_retry = {p for b in ledger["batches"] if b["kind"] == "retry" for p in b["papers"]}
    raw_dir = bundle / "claude_raw"
    todo, extras = [], {}
    for raw in sorted(raw_dir.glob("*.txt")):
        pid = raw.stem
        res = bundle / args.out / f"{pid}.json"
        if pid in done_retry or (res.exists() and not validate(res)):
            continue
        errs = (raw_dir / f"{pid}.errors").read_text() if (raw_dir / f"{pid}.errors").exists() else ""
        if not errs:
            continue
        todo.append(pid)
        extras[pid] = [{"role": "assistant", "content": raw.read_text()},
                       {"role": "user", "content": "The validator rejected this result:\n" + errs +
                        "\nFix every error and reply with the complete corrected JSON object only."}]
    if not todo:
        print("nothing to retry")
        return
    system = system_prompt(bundle)
    est = 2 * estimate(bundle, todo, len(system.encode()))
    guard(bundle, ledger, est, args.budget)
    import anthropic
    batch = anthropic.Anthropic().messages.batches.create(
        requests=[request(p, bundle, system, extras[p]) for p in todo])
    ledger["batches"].append({"id": batch.id, "kind": "retry", "out": args.out, "papers": todo, "estimate": est,
                              "submitted": time.strftime("%Y-%m-%d %H:%M:%S"), "collected": False})
    write_ledger(bundle, ledger)
    print(f"submitted retry {batch.id}: {len(todo)} papers, estimate ${est:.2f}")


def parse(text: str, pid: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    data = json.loads(text[start:end + 1])
    data["paper_id"] = pid
    return data


def collect(args) -> None:
    import anthropic
    client = anthropic.Anthropic()
    bundle = Path(args.bundle).resolve()
    validate = validator(bundle)
    ledger = read_ledger(bundle)
    raw_dir = bundle / "claude_raw"
    raw_dir.mkdir(exist_ok=True)
    full_ids = {}
    for b in ledger["batches"]:
        for p in b["papers"]:
            full_ids[p[:64]] = p
    for b in ledger["batches"]:
        if b.get("collected"):
            continue
        status = client.messages.batches.retrieve(b["id"])
        if status.processing_status != "ended":
            c = status.request_counts
            print(f"{b['id']}: {status.processing_status} (processing {c.processing}, succeeded {c.succeeded})")
            continue
        cost = 0.0
        counts = {"valid": 0, "invalid": 0, "unparseable": 0, "kept_existing": 0, "failed": 0}
        out = bundle / b["out"]
        out.mkdir(exist_ok=True)
        for item in client.messages.batches.results(b["id"]):
            pid = full_ids.get(item.custom_id, item.custom_id)
            if item.result.type != "succeeded":
                counts["failed"] += 1
                continue
            msg = item.result.message
            cost += cost_of(msg.usage)
            text = next((blk.text for blk in msg.content if blk.type == "text"), "")
            (raw_dir / f"{pid}.txt").write_text(text)
            target = out / f"{pid}.json"
            if target.exists() and not validate(target):
                counts["kept_existing"] += 1
                continue
            try:
                data = parse(text, pid)
            except (ValueError, json.JSONDecodeError):
                (raw_dir / f"{pid}.errors").write_text("- the reply was not one valid JSON object\n")
                counts["unparseable"] += 1
                continue
            target.write_text(json.dumps(data, ensure_ascii=False, indent=2))
            errors = validate(target)
            if errors:
                (raw_dir / f"{pid}.errors").write_text("".join(f"- {e}\n" for e in errors))
                target.unlink()  # never leave an invalid result where the loader or Codex would read it
                counts["invalid"] += 1
            else:
                (raw_dir / f"{pid}.errors").unlink(missing_ok=True)
                counts["valid"] += 1
        b.update(collected=True, cost=cost, counts=counts)
        ledger["spent"] += cost
        write_ledger(bundle, ledger)
        print(f"{b['id']} ({b['kind']}, {len(b['papers'])} papers): {counts}, cost ${cost:.2f}; "
              f"total spent ${ledger['spent']:.2f}")


def revalidate(args) -> None:
    """Re-check stored replies that failed validation (no API calls), e.g.
    after the validator learned to ignore manuscript line numbers."""
    bundle = Path(args.bundle).resolve()
    validate = validator(bundle)
    ledger = read_ledger(bundle)
    out_of = {p: b["out"] for b in ledger["batches"] for p in b["papers"]}
    fixed = still = 0
    for err in sorted((bundle / "claude_raw").glob("*.errors")):
        pid = err.stem
        target = bundle / out_of.get(pid, args.out) / f"{pid}.json"
        if target.exists() and not validate(target):
            err.unlink()
            continue
        try:
            data = parse((bundle / "claude_raw" / f"{pid}.txt").read_text(), pid)
        except (ValueError, json.JSONDecodeError):
            still += 1
            continue
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        errors = validate(target)
        if errors:
            target.unlink()
            err.write_text("".join(f"- {e}\n" for e in errors))
            still += 1
        else:
            err.unlink()
            fixed += 1
    print(f"revalidated: {fixed} now valid, {still} still failing")


def status(args) -> None:
    bundle = Path(args.bundle).resolve()
    ledger = read_ledger(bundle)
    for b in ledger["batches"]:
        print(b["id"], b["kind"], b["out"], len(b["papers"]), f"est ${b['estimate']:.2f}",
              "collected" if b.get("collected") else "pending", f"cost ${b.get('cost', 0):.2f}", b.get("counts", ""))
    print(f"spent ${ledger['spent']:.2f}")


def compare(args) -> None:
    """Field-by-field agreement, Claude pilot vs Codex, on the same papers."""
    bundle = Path(args.bundle).resolve()
    pilot = bundle / "results_claude_pilot"

    def norm(v):
        return re.sub(r"[^a-z0-9]+", "", (v or "").lower())

    agree = {}
    kinds = []
    for p in sorted(pilot.glob("*.json")):
        codex = bundle / "results" / p.name
        if not codex.exists():
            continue
        a, b = json.loads(codex.read_text()), json.loads(p.read_text())
        kinds.append((a["study_kind"]["value"], b["study_kind"]["value"]))
        for k in a["fields"]:
            va, vb = (a["fields"][k] or {}).get("value"), (b["fields"][k] or {}).get("value")
            s = agree.setdefault(k, [0, 0, 0, 0])  # both empty, same, only one has it, differ
            s[0 if not va and not vb else 2 if bool(va) != bool(vb) else 1 if norm(va) == norm(vb) else 3] += 1
        for key in ("pcr_primer_name_forward", "pcr_primer_name_reverse", "pcr_primer_forward", "target_gene"):
            sa = {norm((x[key] or {}).get("value")) for x in a["assays"]} - {""}
            sb = {norm((x[key] or {}).get("value")) for x in b["assays"]} - {""}
            s = agree.setdefault("assays." + key, [0, 0, 0, 0])
            s[0 if not sa and not sb else 2 if bool(sa) != bool(sb) else 1 if sa == sb else 3] += 1
    print(f"papers compared: {len(kinds)}; study_kind agrees {sum(x == y for x, y in kinds)}")
    for x, y in kinds:
        if x != y:
            print("  study_kind codex", x, "claude", y)
    print("field: both empty / same value / only one has it / different value")
    for k, s in agree.items():
        print(f"  {k:32s} {s[0]:3d} {s[1]:3d} {s[2]:3d} {s[3]:3d}")


def main() -> None:
    load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["submit", "retry", "collect", "status", "compare", "revalidate"])
    ap.add_argument("bundle")
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--out", default="results")
    ap.add_argument("--order", default="reverse", choices=["reverse", "forward"])
    ap.add_argument("--ids")
    ap.add_argument("--budget", type=float, default=50.0)
    args = ap.parse_args()
    {"submit": submit, "retry": retry, "collect": collect, "status": status, "compare": compare, "revalidate": revalidate}[args.command](args)


if __name__ == "__main__":
    main()
