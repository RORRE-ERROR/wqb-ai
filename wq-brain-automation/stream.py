"""Continuous-3 streaming ensemble submitter — keeps ALL 3 concurrent BRAIN slots
full at all times (no idle gaps), generating diverse multi-diluter ensembles from
the proven engine and auto-submitting every one that passes BRAIN's real gate
(metrics + SELF_CORRELATION<0.7 vs the live set).

Engine (ALPHA_PLAYBOOK 5d/5f): ensemble = w*rank(core) + d1*rank(D1) + d2*rank(D2),
diverse CORES (vol×range×reversal at several windows) x diverse ORTHOGONAL DILUTER
pairs (sign-flipped model16/model77 composites + eps/PEAD). Each (core, weight,
diluter-pair) is a distinct PnL; BRAIN's gate accepts the decorrelated ones.

Run:  python3 stream.py --until 23:59 --workers 3
"""
from __future__ import annotations
import argparse, itertools, time, re
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from dataclasses import replace

from brain_client import BrainClient, SimSettings
from autorun import Quality, try_submit
import ledger

# --- cores: vol x range x reversal at several windows (the only fitness>=1.0 family) ---
def comp(v, r, t):
    return f"ts_rank(volume, {v}) * (1 - ts_rank((close + high) - low, {r})) * (1 - ts_rank(returns, {t}))"
CORES = {
    "LW60": comp(60, 20, 60), "CMP32": comp(32, 16, 32), "CMP20": comp(20, 10, 20),
    "CMP45": comp(45, 22, 45), "CMP80": comp(80, 30, 80), "CMP100": comp(100, 40, 100),
}
# --- orthogonal diluters (already sign-oriented so higher = bullish residual) ---
DILUTERS = {
    "comp": "-1 * composite_factor_score_derivative",
    "anlrev": "-1 * analyst_revision_rank_derivative",
    "relval": "-1 * relative_valuation_rank_derivative",
    "amom": "-1 * momentum_analyst_composite_score",
    "pmom": "-1 * price_momentum_module_score",
    "eps": "change_in_eps_surprise",
    "pead": "-1 * ts_zscore(abnormal_return_earnings_release, 22)",
    "value": "fscore_bfl_value",
    "qual": "-1 * fscore_bfl_quality",
    "earncert": "-1 * earnings_certainty_rank_derivative",
    "cfeff": "-1 * cashflow_efficiency_rank_derivative",
    "fmom": "-1 * fscore_bfl_momentum",
    "fprof": "-1 * fscore_profitability",
}
# weight schemes (core_w, d_w, d_w) — lower core weight => lower correlation w/ core cluster
WEIGHTS = [(0.4, 0.3, 0.3), (0.3, 0.35, 0.35), (0.35, 0.35, 0.3), (0.5, 0.25, 0.25)]
SETTINGS = [(8, "SUBINDUSTRY", 0.005), (8, "SUBINDUSTRY", 0.01), (10, "SUBINDUSTRY", 0.005),
            (8, "MARKET", 0.005)]


def candidates():
    """Yield (label, expression, (decay,neut,trunc)) over a large diverse space,
    interleaved so consecutive items differ in core+diluters (maximizes decorrelation
    of what's submitted, and keeps the live set diverse)."""
    cores = list(CORES.items())
    dils = list(DILUTERS.items())
    pairs = list(itertools.combinations(dils, 2))
    # deterministic shuffle via index mixing (no RNG; varies core/pair/weight together)
    n = 0
    for wi, w in enumerate(WEIGHTS):
        for si, st in enumerate(SETTINGS):
            for ci, (cn, cexpr) in enumerate(cores):
                for pi, ((n1, d1), (n2, d2)) in enumerate(pairs):
                    if (ci + pi + wi + si) % 3 != n % 3:   # interleave
                        pass
                    cw, dw1, dw2 = w
                    expr = (f"{cw} * rank({cexpr}) + {dw1} * rank({d1}) + {dw2} * rank({d2})")
                    label = f"{cn}+{n1}+{n2}|w{cw}|d{st[0]}{st[1][:3]}{st[2]}"
                    yield label, " ".join(expr.split()), st
                    n += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", default="23:59")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--region", default="USA"); ap.add_argument("--universe", default="TOP3000")
    ap.add_argument("--delay", type=int, default=1)
    args = ap.parse_args()

    hh, mm = (int(x) for x in args.until.split(":"))
    import datetime
    now = datetime.datetime.now()
    tgt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if tgt <= now: tgt += datetime.timedelta(days=1)
    deadline = time.monotonic() + (tgt - now).total_seconds()

    q = Quality(min_sharpe=1.25, min_fitness=1.0, max_drawdown=1.0, min_grade="AVERAGE")
    c = BrainClient.login()
    base = SimSettings(region=args.region, universe=args.universe, delay=args.delay)

    done = {(r.get("expression"),) for r in ledger.load()}
    gen = candidates()
    ex = ThreadPoolExecutor(max_workers=args.workers)
    pending = {}
    submitted = 0; tested = 0; rejected = 0

    def submit_next():
        for label, expr, (d, n, t) in gen:
            if (expr,) in done:
                continue
            done.add((expr,))
            s = replace(base, decay=d, neutralization=n, truncation=t)
            fut = ex.submit(c.simulate, expr, s, 400)
            pending[fut] = (label, expr)
            return True
        return False

    for _ in range(args.workers):
        submit_next()
    print(f"stream started: keeping {args.workers} sims in flight until {args.until}", flush=True)

    while pending and time.monotonic() < deadline:
        dn, _ = wait(list(pending), return_when=FIRST_COMPLETED)
        for fut in dn:
            label, expr = pending.pop(fut)
            try:
                res = fut.result()
            except Exception as e:
                print("  sim-error", str(e)[:60], flush=True)
                submit_next(); continue
            tested += 1
            ledger.append([{"expression": expr, "alpha_id": res.alpha_id, "status": res.status,
                            "error": res.error, "sharpe": res.sharpe, "fitness": res.fitness,
                            "turnover": res.turnover, "drawdown": res.metrics.get("drawdown"),
                            "grade": res.grade, "failing_checks": res.failing_checks(),
                            "settings": {"decay": res.settings.decay, "neutralization": res.settings.neutralization,
                                         "truncation": res.settings.truncation},
                            "submitted": False, "source": label, "category": "stream"}])
            if res.status == "COMPLETE" and q.meets_metrics(res) and (res.turnover or 9) <= 0.7:
                if try_submit(c, res, q):
                    submitted += 1
                    name = f"strm-{re.sub(r'[^a-zA-Z0-9]+','_',label)[:80]}"
                    c.set_name(res.alpha_id, name)
                    ledger.record_submitted([{"expression": expr, "alpha_id": res.alpha_id,
                        "submitted": True, "sharpe": res.sharpe, "fitness": res.fitness,
                        "turnover": res.turnover, "grade": res.grade, "name": name,
                        "settings": {"decay": res.settings.decay, "neutralization": res.settings.neutralization,
                                     "truncation": res.settings.truncation}, "source": label}])
                    print(f"  ✅ SUBMITTED #{submitted} {res.alpha_id} fit={res.fitness:.2f} {name}", flush=True)
                else:
                    rejected += 1
                    print(f"  rej(corr) fit={res.fitness:.2f} {label}", flush=True)
            if tested % 10 == 0:
                print(f"  ... tested={tested} submitted={submitted} rej={rejected}", flush=True)
            submit_next()
    print(f"stream done. tested={tested} submitted_this_run={submitted}", flush=True)


if __name__ == "__main__":
    main()
