"""Derive empirical 'what actually works' stats from the ledger and write them to
ALPHA_STATS.md. Run anytime: `python3 playbook_stats.py`. This is the data-driven
companion to ALPHA_PLAYBOOK.md — it accumulates wisdom from every simulation run.
"""
from __future__ import annotations

import time
from collections import defaultdict

import ledger

PASS = lambda r: ((r.get("sharpe") or 0) >= 1.25 and (r.get("fitness") or 0) >= 1.0
                  and 0.01 <= (r.get("turnover") or 9) <= 0.70)


def _rate(rows):
    done = [r for r in rows if r.get("status") == "COMPLETE" and r.get("sharpe") is not None]
    if not done:
        return 0, 0, 0.0
    p = sum(1 for r in done if PASS(r))
    return p, len(done), (p / len(done) * 100)


def main() -> None:
    rows = [r for r in ledger.load() if r.get("status") == "COMPLETE" and r.get("sharpe") is not None]
    out = ["# Empirical alpha stats (auto-generated from ledger.jsonl)", "",
           f"Generated {time.strftime('%Y-%m-%d %H:%M:%S')} · {len(rows)} completed sims · "
           f"{ledger.submitted_count()} submitted.", "",
           "Criterion: PASS = Sharpe≥1.25 & fitness≥1.0 & 0.01≤turnover≤0.70.", ""]

    if not rows:
        out.append("_No completed simulations recorded yet._")
        open("ALPHA_STATS.md", "w").write("\n".join(out) + "\n")
        print("No data yet."); return

    # by category
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r.get("category") or "?"].append(r)
    out += ["## Pass-rate by category (which theses clear the bar)", "",
            "| category | pass | n | pass% | best fitness |",
            "|---|---|---|---|---|"]
    cats = []
    for c, rs in by_cat.items():
        p, n, pct = _rate(rs)
        bf = max((x.get("fitness") or -9) for x in rs)
        cats.append((pct, p, n, c, bf))
    for pct, p, n, c, bf in sorted(cats, reverse=True):
        out.append(f"| {c} | {p} | {n} | {pct:.0f}% | {bf:+.2f} |")

    # by settings (decay, neut, trunc)
    by_set = defaultdict(list)
    for r in rows:
        s = r.get("settings") or {}
        by_set[(s.get("decay"), s.get("neutralization"), s.get("truncation"))].append(r)
    out += ["", "## Pass-rate by settings (decay / neut / trunc)", "",
            "| decay | neut | trunc | pass | n | pass% |", "|---|---|---|---|---|---|"]
    sets = []
    for (d, nz, t), rs in by_set.items():
        p, n, pct = _rate(rs)
        sets.append((pct, p, n, d, nz, t))
    for pct, p, n, d, nz, t in sorted(sets, reverse=True)[:20]:
        out.append(f"| {d} | {nz} | {t} | {p} | {n} | {pct:.0f}% |")

    # top structures by best fitness achieved
    best_by_expr = {}
    for r in rows:
        e = r.get("expression")
        if e not in best_by_expr or (r.get("fitness") or -9) > (best_by_expr[e].get("fitness") or -9):
            best_by_expr[e] = r
    top = sorted(best_by_expr.values(), key=lambda r: (r.get("fitness") or -9), reverse=True)[:25]
    out += ["", "## Top structures by best fitness achieved", "",
            "| fitness | sharpe | turnover | settings | source | expression |",
            "|---|---|---|---|---|---|"]
    for r in top:
        s = r.get("settings") or {}
        out.append(f"| {r.get('fitness'):+.2f} | {r.get('sharpe'):+.2f} | "
                   f"{(r.get('turnover') or 0):.3f} | d{s.get('decay')}/{s.get('neutralization')}/"
                   f"{s.get('truncation')} | {r.get('source') or '?'} | `{(r.get('expression') or '')[:70]}` |")

    open("ALPHA_STATS.md", "w").write("\n".join(out) + "\n")
    print(f"Wrote ALPHA_STATS.md ({len(rows)} sims, {ledger.submitted_count()} submitted).")


if __name__ == "__main__":
    main()
