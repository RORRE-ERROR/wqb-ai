"""Subscription-mode runner: Claude (this session) generates the alphas; this
script only talks to BRAIN. No Anthropic API key is used.

Two subcommands:

  fields   Log in to BRAIN and dump available non-price/volume data fields as
           JSON, so the generator (Claude, in-session) can craft valid alphas.

  run      Read a JSON batch of expressions, simulate them, fine-tune the
           strongest, apply the full quality gate, SUBMIT those that clear it,
           and write per-alpha results back as JSON. State (submitted / tried)
           is checkpointed to autorun_state.json so reruns never duplicate work.

Credentials come from BRAIN_EMAIL / BRAIN_PASSWORD in the environment (source
secrets.env first). Nothing here needs ANTHROPIC_API_KEY.
"""

from __future__ import annotations

import sys
import json
import argparse
import logging

from brain_client import BrainClient, SimSettings, SimResult
from pipeline import run_batch, score, fine_tune
from claude_alphas import collect_fields
from autorun import Quality, try_submit, load_state, save_state

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("runner")


def result_row(r: SimResult) -> dict:
    """Compact, JSON-safe view of a simulation result for the generator to read."""
    return {
        "expression": r.expression,
        "alpha_id": r.alpha_id,
        "status": r.status,
        "error": r.error,
        "sharpe": r.sharpe,
        "fitness": r.fitness,
        "turnover": r.turnover,
        "drawdown": r.metrics.get("drawdown"),
        "returns": r.metrics.get("returns"),
        "margin": r.metrics.get("margin"),
        "grade": r.grade,
        "failing_checks": r.failing_checks(),
        "settings": {
            "decay": r.settings.decay,
            "neutralization": r.settings.neutralization,
            "truncation": r.settings.truncation,
        },
        "submitted": r.submitted,
    }


def cmd_fields(args: argparse.Namespace) -> None:
    settings = SimSettings(region=args.region, universe=args.universe, delay=args.delay)
    client = BrainClient.login()
    fields = collect_fields(client, settings)
    json.dump({"region": args.region, "universe": args.universe,
               "delay": args.delay, "fields": fields},
              open(args.out, "w"), indent=2)
    log.info("Wrote %d fields to %s", len(fields), args.out)


def cmd_run(args: argparse.Namespace) -> None:
    settings = SimSettings(region=args.region, universe=args.universe, delay=args.delay)
    q = Quality(args.min_sharpe, args.min_fitness, args.max_drawdown, args.min_grade)

    batch_in = json.load(open(args.infile))
    expressions = batch_in["expressions"] if isinstance(batch_in, dict) else batch_in

    state = load_state()
    tried = set(state["tried"])
    submitted_ids = list(state["submitted"])

    # Skip anything we've already simulated in a previous round.
    fresh = [e for e in expressions if e and e not in tried]
    log.info("%d expressions in batch, %d fresh (after dedup vs state)",
             len(expressions), len(fresh))
    if not fresh:
        json.dump({"submitted_this_run": [], "results": [],
                   "submitted_total": submitted_ids}, open(args.out, "w"), indent=2)
        return

    client = BrainClient.login()
    tried.update(fresh)

    results = run_batch(client, fresh, settings, workers=args.workers)
    ok = [r for r in results if r.status == "COMPLETE"]
    ok.sort(key=score, reverse=True)

    # Fine-tune the strongest few — a settings sweep often lifts a near-miss over.
    tuned: list[SimResult] = []
    for base in ok[: args.tune_top]:
        swept = fine_tune(client, base, workers=args.workers)
        best = max((t for t in swept if t.status == "COMPLETE"),
                   key=score, default=base)
        tuned.append(best)

    # Judge everything; submit those clearing the full bar (metrics + BRAIN checks).
    candidates = sorted(tuned + ok, key=score, reverse=True)
    submitted_this_run: list[str] = []
    seen_ids: set[str] = set()
    rows: list[dict] = []
    for r in candidates:
        if r.alpha_id and r.alpha_id in seen_ids:
            continue
        if r.alpha_id:
            seen_ids.add(r.alpha_id)
        if r.alpha_id and r.alpha_id not in submitted_ids and try_submit(client, r, q):
            submitted_ids.append(r.alpha_id)
            submitted_this_run.append(r.alpha_id)
            state.update(submitted=submitted_ids, tried=sorted(tried))
            save_state(state)
        rows.append(result_row(r))

    state["tried"] = sorted(tried)
    state.update(submitted=submitted_ids)
    save_state(state)

    # Near-misses: completed, not submitted — the generator refines these next.
    near = [row for row in rows if row["status"] == "COMPLETE" and not row["submitted"]]
    near.sort(key=lambda x: (x["fitness"] or -9, x["sharpe"] or -9), reverse=True)

    out = {
        "submitted_this_run": submitted_this_run,
        "submitted_total": submitted_ids,
        "target": args.target,
        "results": rows,
        "near_misses": near[:8],
    }
    json.dump(out, open(args.out, "w"), indent=2)
    log.info("Round done. Submitted this run: %d (%s). Total submitted: %d/%d.",
             len(submitted_this_run), submitted_this_run,
             len(submitted_ids), args.target)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--region", default="USA")
    common.add_argument("--universe", default="TOP3000")
    common.add_argument("--delay", type=int, default=1)

    pf = sub.add_parser("fields", parents=[common], help="dump available data fields")
    pf.add_argument("--out", default="fields.json")
    pf.set_defaults(func=cmd_fields)

    pr = sub.add_parser("run", parents=[common], help="simulate + gate + submit a batch")
    pr.add_argument("--in", dest="infile", required=True, help="batch JSON (expressions)")
    pr.add_argument("--out", default="results.json")
    pr.add_argument("--tune-top", type=int, default=3)
    pr.add_argument("--workers", type=int, default=3)
    pr.add_argument("--target", type=int, default=20)
    pr.add_argument("--min-sharpe", type=float, default=1.25)
    pr.add_argument("--min-fitness", type=float, default=1.0)
    pr.add_argument("--max-drawdown", type=float, default=0.10)
    pr.add_argument("--min-grade", default="GOOD",
                    choices=["AVERAGE", "GOOD", "EXCELLENT", "SPECTACULAR"])
    pr.set_defaults(func=cmd_run)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
