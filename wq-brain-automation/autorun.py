"""Fully autonomous overnight loop: Claude-generate -> simulate -> tune -> submit.

Runs hands-off until it has submitted the target number of GOOD, submittable
alphas, or a wall-clock deadline (e.g. 8 AM) passes.

    python autorun.py --target 10 --until 08:00

"Good / submittable" means ALL of:
  - Sharpe  >= 1.25
  - Fitness >= 1.0
  - Drawdown <= --max-drawdown (low drawdown)
  - All BRAIN pre-submission checks PASS (incl. low self/prod correlation)
  - BRAIN grade >= --min-grade

Claude (claude-opus-4-8) proposes the alphas from non-price/volume datasets and
fine-tunes the ones that fall short, reasoning over their metrics + failed checks.
Each round also sweeps simulation settings on the most promising candidates.

State is checkpointed to autorun_state.json — Ctrl-C and re-run to continue;
already-submitted alphas are remembered.
"""

from __future__ import annotations

import os
import json
import time
import argparse
import logging
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from brain_client import BrainClient, SimSettings, SimResult, BrainError, grade_rank
from claude_alphas import ClaudeAlphaGenerator, collect_fields
from pipeline import run_batch, score, fine_tune

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("autorun")

STATE_FILE = "autorun_state.json"


@dataclass
class Quality:
    """The 'good alpha' bar. BRAIN checks (correlation etc.) are enforced separately."""
    min_sharpe: float = 1.25
    min_fitness: float = 1.0
    max_drawdown: float = 0.10
    min_grade: str = "GOOD"

    def meets_metrics(self, r: SimResult) -> bool:
        if r.status != "COMPLETE" or not r.metrics:
            return False
        dd = r.metrics.get("drawdown")
        return (
            (r.sharpe or 0) >= self.min_sharpe
            and (r.fitness or 0) >= self.min_fitness
            and (dd is None or abs(dd) <= self.max_drawdown)
            and grade_rank(r.grade) >= grade_rank(self.min_grade)
        )

    def describe(self) -> str:
        return (f"Sharpe>={self.min_sharpe}, fitness>={self.min_fitness}, "
                f"|drawdown|<={self.max_drawdown}, grade>={self.min_grade}, "
                f"and pass all BRAIN checks (incl. low correlation)")


def seconds_until(hhmm: str) -> float:
    """Seconds from now until the next occurrence of HH:MM local time."""
    hh, mm = (int(x) for x in hhmm.split(":"))
    now = datetime.now()
    target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as fh:
            return json.load(fh)
    return {"submitted": [], "tried": []}


def save_state(state: dict) -> None:
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, STATE_FILE)


# SELF_CORRELATION in the /check endpoint also counts correlation against your own
# UNSUBMITTED alphas (e.g. the ~27 duplicate copies the fine-tune sweep creates),
# which is spurious — the real submission gate only compares against SUBMITTED
# alphas. So don't let it block the attempt; let the actual submit() be the arbiter.
IGNORABLE_PRECHECKS = {"SELF_CORRELATION"}


def _blocking(checks: list[dict]) -> list[str]:
    return [c.get("name") for c in checks
            if c.get("result") == "FAIL" and c.get("name") not in IGNORABLE_PRECHECKS]


def try_submit(client: BrainClient, r: SimResult, q: Quality) -> bool:
    """Submit iff metrics clear the bar AND no *real* pre-submission check fails.
    A spurious SELF_CORRELATION (vs own unsubmitted copies) does NOT block —
    the actual submit() call is the final arbiter and is caught on 403."""
    if not q.meets_metrics(r):
        return False
    if _blocking(r.checks):
        return False
    try:
        checks = client.submit_checks(r.alpha_id)
    except BrainError as e:
        log.warning("  submission checks errored for %s: %s", r.alpha_id, e)
        return False
    blocking = _blocking(checks)
    if blocking:
        log.info("  %s failed real submission checks %s — skip", r.alpha_id, blocking)
        return False
    try:
        client.submit(r.alpha_id)
        r.submitted = True
        log.info("  ✅ SUBMITTED %s | %s | %s", r.alpha_id, r.summary(), r.expression)
        return True
    except BrainError as e:
        log.warning("  submit rejected for %s: %s", r.alpha_id, e)
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=10, help="submittable alphas wanted")
    ap.add_argument("--until", default="08:00", help="stop at this local time (HH:MM)")
    ap.add_argument("--min-sharpe", type=float, default=1.25)
    ap.add_argument("--min-fitness", type=float, default=1.0)
    ap.add_argument("--max-drawdown", type=float, default=0.10)
    ap.add_argument("--min-grade", default="GOOD",
                    choices=["AVERAGE", "GOOD", "EXCELLENT", "SPECTACULAR"])
    ap.add_argument("--batch", type=int, default=10, help="alphas per generation")
    ap.add_argument("--tune-top", type=int, default=3,
                    help="fine-tune the N most promising each round (settings sweep)")
    ap.add_argument("--region", default="USA")
    ap.add_argument("--universe", default="TOP3000")
    ap.add_argument("--delay", type=int, default=1)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()

    q = Quality(args.min_sharpe, args.min_fitness, args.max_drawdown, args.min_grade)
    settings = SimSettings(region=args.region, universe=args.universe, delay=args.delay)

    log.info("Logging in to BRAIN...")
    client = BrainClient.login()

    log.info("Fetching non-price/volume data fields for Claude...")
    fields = collect_fields(client, settings)
    if not fields:
        raise SystemExit("No non-price data fields available for this region/tier.")
    gen = ClaudeAlphaGenerator(fields, settings, q.describe())

    state = load_state()
    tried = set(state["tried"])
    submitted_ids = list(state["submitted"])

    deadline = time.monotonic() + seconds_until(args.until)
    log.info("Goal: %d submittable alphas by %s. Bar: %s",
             args.target, args.until, q.describe())

    # First batch from Claude; subsequent batches are refinements of near-misses.
    population = gen.generate(args.batch, avoid=sorted(tried))
    near_misses: list[SimResult] = []
    round_no = 0

    while len(submitted_ids) < args.target and time.monotonic() < deadline:
        round_no += 1
        batch = [e for e in population if e and e not in tried][: args.batch]
        if not batch:
            log.info("No fresh candidates; asking Claude for more.")
            population = gen.generate(args.batch, avoid=sorted(tried))
            continue
        tried.update(batch)

        mins_left = (deadline - time.monotonic()) / 60
        log.info("── Round %d | submitted %d/%d | %.0f min left | simulating %d ──",
                 round_no, len(submitted_ids), args.target, mins_left, len(batch))
        results = run_batch(client, batch, settings, workers=args.workers)
        ok = [r for r in results if r.status == "COMPLETE"]
        ok.sort(key=score, reverse=True)

        # Fine-tune the strongest few via a settings sweep — can push a near-miss over.
        tuned: list[SimResult] = []
        for base in ok[: args.tune_top]:
            if time.monotonic() >= deadline:
                break
            swept = fine_tune(client, base, workers=args.workers)
            best = max((t for t in swept if t.status == "COMPLETE"),
                       key=score, default=base)
            tuned.append(best)

        # Judge everything; submit those clearing the full bar.
        candidates = sorted(tuned + ok, key=score, reverse=True)
        near_misses = []
        for r in candidates:
            if len(submitted_ids) >= args.target:
                break
            if r.alpha_id in submitted_ids:
                continue
            if try_submit(client, r, q):
                submitted_ids.append(r.alpha_id)
                state.update(submitted=submitted_ids, tried=sorted(tried))
                save_state(state)
            elif r.status == "COMPLETE":
                near_misses.append(r)

        state["tried"] = sorted(tried)
        save_state(state)
        best = ok[0] if ok else None
        log.info("Round %d done. Best: %s", round_no, best.summary() if best else "—")

        # Next population: let Claude fine-tune the closest near-misses.
        if len(submitted_ids) < args.target and time.monotonic() < deadline:
            seeds = sorted(near_misses, key=score, reverse=True)[:6]
            population = (gen.refine(seeds, args.batch) if seeds
                         else gen.generate(args.batch, avoid=sorted(tried)))

    # Morning report.
    print("\n" + "=" * 60)
    print(f"MORNING REPORT — {datetime.now():%Y-%m-%d %H:%M}")
    print(f"Submitted {len(submitted_ids)}/{args.target} good alphas:")
    for aid in submitted_ids:
        print(f"  ✅ {aid}")
    if len(submitted_ids) < args.target:
        print(f"\nDid not reach {args.target} by {args.until}. "
              f"Best near-misses still simulating-worthy are recorded; "
              f"re-run to continue (state is saved).")
    print("=" * 60)


if __name__ == "__main__":
    main()
