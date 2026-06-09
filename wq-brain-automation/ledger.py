"""Persistent, append-only record of every alpha simulation.

Round results (results_*.json) get overwritten each run; this ledger does NOT.
Every simulation ever run is appended as one JSON line to `ledger.jsonl`, tagged
with its source (paper + alpha #), economic thesis, and category, so we can:

  1. Never re-test the same (expression, settings) twice.
  2. Feed the in-session model a compact "experience" summary when refining —
     "we tried X -> Sharpe 0.7 / failed LOW_FITNESS; corr-based beat reversal".
  3. Track progress toward the submitted-alpha target across many rounds.

The ledger is the long-term memory; literature_alphas.py is the seed library.
"""

from __future__ import annotations

import os
import json
import time
from typing import Any, Iterable

LEDGER = "ledger.jsonl"            # every simulation, append-only
SUBMITTED_LOG = "submitted_alphas.jsonl"   # only the ones submitted to BRAIN
SUBMITTED_MD = "submitted_alphas.md"       # human-readable table of submissions


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def append(rows: Iterable[dict]) -> int:
    """Append result rows (as written by run_alphas.result_row) to the ledger.

    Each row is enriched with a timestamp. Caller may also pass `source`,
    `thesis`, `category`, `round` keys; they're preserved verbatim.
    """
    n = 0
    with open(LEDGER, "a") as fh:
        for r in rows:
            r = dict(r)
            r.setdefault("logged_at", _now())
            fh.write(json.dumps(r) + "\n")
            n += 1
    return n


def load() -> list[dict]:
    if not os.path.exists(LEDGER):
        return []
    out = []
    with open(LEDGER) as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return out


def tried_expressions() -> set[str]:
    """Every expression we've ever simulated (any settings)."""
    return {r["expression"] for r in load() if r.get("expression")}


def submitted_count() -> int:
    return sum(1 for r in load() if r.get("submitted"))


def _fmt(r: dict) -> str:
    sh = r.get("sharpe")
    fi = r.get("fitness")
    to = r.get("turnover")
    dd = r.get("drawdown")
    g = r.get("grade") or "?"
    fc = ",".join(r.get("failing_checks") or []) or "—"
    src = r.get("source") or "?"
    sh = f"{sh:+.2f}" if isinstance(sh, (int, float)) else "—"
    fi = f"{fi:+.2f}" if isinstance(fi, (int, float)) else "—"
    to = f"{to:.3f}" if isinstance(to, (int, float)) else "—"
    dd = f"{dd:.3f}" if isinstance(dd, (int, float)) else "—"
    return (f"[{src}] sharpe={sh} fit={fi} turn={to} dd={dd} grade={g} "
            f"fail={fc} :: {r['expression']}")


def experience_brief(top: int = 25) -> str:
    """A compact, model-readable history for refinement prompts.

    Shows the best performers (to imitate) and the worst/erroring (to avoid),
    plus aggregate stats on what categories/sources have worked.
    """
    rows = [r for r in load() if r.get("status") == "COMPLETE" and r.get("sharpe") is not None]
    errs = [r for r in load() if r.get("status") == "ERROR"]
    if not rows and not errs:
        return "No prior simulations recorded yet."

    rows.sort(key=lambda r: (r.get("fitness") or -9, r.get("sharpe") or -9), reverse=True)
    submitted = [r for r in rows if r.get("submitted")]
    best = rows[:top]
    worst = rows[-min(8, len(rows)):]

    # Per-category aggregate (mean |sharpe|) to see which themes pay off.
    by_cat: dict[str, list[float]] = {}
    for r in rows:
        cat = r.get("category") or "uncategorized"
        by_cat.setdefault(cat, []).append(r.get("sharpe") or 0.0)
    cat_lines = sorted(
        ((c, sum(v) / len(v), len(v)) for c, v in by_cat.items()),
        key=lambda t: t[1], reverse=True,
    )

    parts = []
    parts.append(f"LEDGER: {len(rows)} completed sims, {len(errs)} errored, "
                 f"{len(submitted)} SUBMITTED.")
    if submitted:
        parts.append("\nALREADY SUBMITTED (do not duplicate, avoid correlating):")
        parts += [f"  {_fmt(r)}" for r in submitted]
    parts.append("\nCATEGORY PERFORMANCE (mean Sharpe, n):")
    parts += [f"  {c}: {m:+.2f} (n={n})" for c, m, n in cat_lines]
    parts.append("\nTOP PERFORMERS so far (imitate this structure):")
    parts += [f"  {_fmt(r)}" for r in best]
    parts.append("\nWORST / failures (avoid):")
    parts += [f"  {_fmt(r)}" for r in worst]
    if errs:
        parts.append("\nRECENT ERRORS (invalid syntax/operators/fields — avoid these constructs):")
        seen = set()
        for r in errs[-8:]:
            key = (r.get("error") or "")[:80]
            if key in seen:
                continue
            seen.add(key)
            parts.append(f"  {r['expression']}  ->  {(r.get('error') or '')[:120]}")
    return "\n".join(parts)


def _settings_str(s: dict | None) -> str:
    s = s or {}
    return (f"decay={s.get('decay')} neut={s.get('neutralization')} "
            f"trunc={s.get('truncation')}")


def record_submitted(rows: list[dict]) -> int:
    """Append submitted alphas to a dedicated log + regenerate a markdown table.

    Idempotent on alpha_id: a submission already recorded is not duplicated."""
    existing = []
    if os.path.exists(SUBMITTED_LOG):
        with open(SUBMITTED_LOG) as fh:
            existing = [json.loads(l) for l in fh if l.strip()]
    seen = {r.get("alpha_id") for r in existing}

    added = 0
    with open(SUBMITTED_LOG, "a") as fh:
        for r in rows:
            if not r.get("submitted"):
                continue
            if r.get("alpha_id") in seen:
                continue
            r = dict(r)
            r.setdefault("logged_at", _now())
            fh.write(json.dumps(r) + "\n")
            existing.append(r)
            seen.add(r.get("alpha_id"))
            added += 1

    # Rewrite the human-readable table from the full submitted set.
    lines = [
        "# Submitted alphas (BRAIN account)", "",
        f"Total submitted: **{len(existing)}** / 20  ·  updated {_now()}", "",
        "| # | name | alpha_id | Sharpe | fitness | turnover | settings | expression |",
        "|---|------|----------|--------|---------|----------|----------|------------|",
    ]

    def f(x, p="+.2f"):
        return format(x, p) if isinstance(x, (int, float)) else "—"

    for i, r in enumerate(existing, 1):
        lines.append(
            f"| {i} | {r.get('name') or '—'} | {r.get('alpha_id')} "
            f"| {f(r.get('sharpe'))} | {f(r.get('fitness'))} "
            f"| {f(r.get('turnover'), '.3f')} | {_settings_str(r.get('settings'))} "
            f"| `{r.get('expression')}` |"
        )
    with open(SUBMITTED_MD, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return added


def ingest_results(results_path: str, round_no: int | None = None,
                   meta_by_expr: dict[str, dict] | None = None) -> int:
    """Read a run_alphas results.json and append its rows to the ledger,
    enriching each with source/thesis/category metadata if available."""
    data = json.load(open(results_path))
    rows = data.get("results", []) if isinstance(data, dict) else data
    meta_by_expr = meta_by_expr or {}
    enriched = []
    for r in rows:
        m = meta_by_expr.get(r.get("expression"), {})
        rr = dict(r)
        if round_no is not None:
            rr["round"] = round_no
        rr.setdefault("source", m.get("source"))
        rr.setdefault("thesis", m.get("thesis"))
        rr.setdefault("category", m.get("category"))
        enriched.append(rr)
    n = append(enriched)
    record_submitted(enriched)   # keep the submittable-alpha log in sync
    return n


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "brief":
        print(experience_brief())
    else:
        rows = load()
        print(f"{len(rows)} rows; {submitted_count()} submitted.")
        print(experience_brief())
