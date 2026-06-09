"""End-to-end pipeline: generate -> simulate -> rank -> fine-tune.

Run:  python pipeline.py            # generate & simulate 10 alphas, tune top 3
      python pipeline.py --count 10 --tune 3 --region USA --universe TOP3000

You'll be prompted for your BRAIN email/password at runtime (never stored).
"""

from __future__ import annotations

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace

from brain_client import BrainClient, SimSettings, SimResult
import alpha_generator as gen

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("pipeline")


def run_batch(client: BrainClient, expressions: list[str], settings: SimSettings,
              workers: int = 3) -> list[SimResult]:
    """Simulate many expressions concurrently. BRAIN limits concurrent sims,
    so keep `workers` modest (3 is safe for most tiers)."""
    results: list[SimResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(client.simulate, e, settings): e for e in expressions}
        for fut in as_completed(futs):
            res = fut.result()
            tag = res.alpha_id or "—"
            log.info("[%s] %s  ->  %s", tag, res.expression, res.summary())
            results.append(res)
    return results


def score(res: SimResult) -> float:
    """Single scalar to rank by. Fitness is BRAIN's headline quality metric;
    fall back to |sharpe| when fitness is missing."""
    if res.status != "COMPLETE":
        return float("-inf")
    if res.fitness is not None:
        return res.fitness
    return abs(res.sharpe or 0.0)


def fine_tune(client: BrainClient, base: SimResult, workers: int = 3) -> list[SimResult]:
    """Sweep the knobs that most affect a fixed expression and re-simulate.

    We vary decay, neutralization, and truncation around `base.settings`,
    keeping the expression fixed — this is the practical 'fine-tuning' step
    on BRAIN, since the expression is locked but settings move the metrics."""
    grid = []
    for decay in (0, 4, 8):
        for neut in ("INDUSTRY", "SUBINDUSTRY", "MARKET"):
            for trunc in (0.05, 0.08, 0.10):
                grid.append(replace(base.settings, decay=decay,
                                    neutralization=neut, truncation=trunc))
    log.info("Fine-tuning %r across %d setting combos", base.expression, len(grid))

    tuned: list[SimResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(client.simulate, base.expression, s): s for s in grid}
        for fut in as_completed(futs):
            res = fut.result()
            tuned.append(res)
            log.info("  tune decay=%s neut=%s trunc=%s -> %s",
                     res.settings.decay, res.settings.neutralization,
                     res.settings.truncation, res.summary())
    return tuned


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=10, help="how many alphas to generate")
    ap.add_argument("--tune", type=int, default=3, help="how many top alphas to fine-tune")
    ap.add_argument("--region", default="USA")
    ap.add_argument("--universe", default="TOP3000")
    ap.add_argument("--delay", type=int, default=1)
    ap.add_argument("--dataset", default="fundamental6")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()

    settings = SimSettings(region=args.region, universe=args.universe, delay=args.delay)

    client = BrainClient.login()

    # 1) generate
    fields = gen.pick_fields(client, settings, dataset_id=args.dataset)
    expressions = gen.generate(fields, count=args.count)
    log.info("Generated %d alphas:\n%s", len(expressions),
             "\n".join(f"  {e}" for e in expressions))

    # 2) simulate
    results = run_batch(client, expressions, settings, workers=args.workers)
    ok = [r for r in results if r.status == "COMPLETE"]
    ok.sort(key=score, reverse=True)

    print("\n=== Simulation results (best first) ===")
    for r in ok:
        print(f"{score(r):+.3f}  {r.expression}\n        {r.summary()}  id={r.alpha_id}")
    if len(ok) < len(results):
        print(f"({len(results) - len(ok)} failed to simulate)")

    # 3) fine-tune the top N
    print("\n=== Fine-tuning top performers ===")
    leaderboard: list[SimResult] = []
    for base in ok[: args.tune]:
        tuned = fine_tune(client, base, workers=args.workers)
        best = max((t for t in tuned if t.status == "COMPLETE"),
                   key=score, default=base)
        leaderboard.append(best)
        print(f"\nBest tuning for {base.expression}:")
        print(f"  {best.summary()}")
        print(f"  decay={best.settings.decay} neut={best.settings.neutralization} "
              f"trunc={best.settings.truncation}  id={best.alpha_id}")

    leaderboard.sort(key=score, reverse=True)
    print("\n=== Final leaderboard (tuned) ===")
    for r in leaderboard:
        print(f"{score(r):+.3f}  {r.expression}  [{r.settings.neutralization}, "
              f"decay {r.settings.decay}]  id={r.alpha_id}")
    print("\nReview these in the BRAIN web UI and submit the ones that pass all "
          "checks. (Submission is intentionally left manual — see README.)")


if __name__ == "__main__":
    main()
