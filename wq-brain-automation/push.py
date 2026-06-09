"""Claude-in-the-loop refinement: simulate a hand-picked batch of variations of a
close alpha, log them, print metrics, and SUBMIT (real gate) + name any that clear
BRAIN's benchmarks. I read the output, decide the next batch, and re-run.

Usage: python push.py '<JSON list of {expr,decay,neut,trunc,source,category}>'
"""
import sys, json, re
from concurrent.futures import ThreadPoolExecutor
from brain_client import BrainClient, SimSettings
from autorun import Quality, try_submit
import ledger

import os
arg = sys.argv[1]
variations = json.load(open(arg)) if os.path.exists(arg) else json.loads(arg)
q = Quality(min_sharpe=1.25, min_fitness=1.0, max_drawdown=1.0, min_grade="AVERAGE")
c = BrainClient.login()

def run(v):
    s = SimSettings(region=v.get("region", "USA"), universe=v.get("universe", "TOP3000"),
                    delay=v.get("delay", 1), decay=v["decay"],
                    neutralization=v["neut"], truncation=v["trunc"])
    return v, c.simulate(v["expr"], s, timeout=400)

results = []
with ThreadPoolExecutor(max_workers=3) as ex:
    for v, res in ex.map(run, variations):
        results.append((v, res))

rows = []
for v, res in results:
    rows.append({"expression": res.expression, "alpha_id": res.alpha_id, "status": res.status,
                 "error": res.error, "sharpe": res.sharpe, "fitness": res.fitness,
                 "turnover": res.turnover, "drawdown": res.metrics.get("drawdown"),
                 "returns": res.metrics.get("returns"), "grade": res.grade,
                 "failing_checks": res.failing_checks(),
                 "region": v.get("region", "USA"), "universe": v.get("universe", "TOP3000"),
                 "delay": v.get("delay", 1),
                 "settings": {"decay": v["decay"], "neutralization": v["neut"], "truncation": v["trunc"]},
                 "submitted": False, "source": v.get("source", "push"),
                 "category": v.get("category", "push")})
ledger.append(rows)

print(f"{'fit':>6} {'sh':>6} {'turn':>6} {'dd':>6}  settings            status  expr")
results.sort(key=lambda x: (x[1].fitness or -9), reverse=True)
for v, res in results:
    if res.status != "COMPLETE":
        print(f"  ERROR: {str(res.error)[:70]} :: {v['expr'][:40]}"); continue
    fit, sh, to = res.fitness or 0, res.sharpe or 0, res.turnover or 9
    dd = res.metrics.get("drawdown") or 0
    fc = ",".join(res.failing_checks()) or "-"
    print(f"{fit:6.2f} {sh:6.2f} {to:6.2f} {dd:6.3f}  d{v['decay']}/{v['neut'][:4]}/{v['trunc']}  [{fc}] :: {v['expr'][:45]}")
    # submit if it clears the metric bar
    if q.meets_metrics(res) and to <= 0.7:
        if try_submit(c, res, q):
            slug = re.sub(r"[^a-zA-Z0-9]+", "_", v.get("source", "push")).strip("_")
            name = f"{v.get('universe','TOP3000')}-{v.get('category','push')}-{slug}"[:90]
            c.set_name(res.alpha_id, name)
            row = dict(rows[results.index((v, res))]); row["submitted"] = True; row["name"] = name
            ledger.record_submitted([row])
            print(f"   ✅✅ SUBMITTED {res.alpha_id} as '{name}'")
        else:
            print(f"   metrics pass but submit REJECTED (correlation/quota) {res.alpha_id}")
print("submitted total:", ledger.submitted_count())
