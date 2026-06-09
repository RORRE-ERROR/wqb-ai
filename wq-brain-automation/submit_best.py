"""Corrected submitter: attempt to submit metric-passing alphas, letting BRAIN's
real submission gate be the arbiter (a spurious SELF_CORRELATION vs your own
UNSUBMITTED copies does NOT block — only a genuine 403 does).

Usage:
  python submit_best.py ALPHA_ID [ALPHA_ID ...]        # submit specific ids
  python submit_best.py --scan --min-sharpe 1.25 --min-fitness 1.0 --limit 100
       # scan your account's UNSUBMITTED alphas, submit those meeting the bar
       # (skips ones that fail the REAL gate, e.g. genuine correlation)

Records every successful submission to the ledger's submitted log.
"""
from __future__ import annotations

import sys
import argparse

from brain_client import BrainClient, SimSettings, SimResult, BrainError, API
import ledger


def _row_from_detail(d: dict, submitted: bool) -> dict:
    s = d.get("settings", {}) or {}
    isd = d.get("is", {}) or {}
    reg = d.get("regular")
    expr = reg.get("code") if isinstance(reg, dict) else reg
    return {
        "expression": expr, "alpha_id": d.get("id"), "status": "COMPLETE",
        "submitted": submitted, "sharpe": isd.get("sharpe"), "fitness": isd.get("fitness"),
        "turnover": isd.get("turnover"), "drawdown": isd.get("drawdown"),
        "grade": d.get("grade"),
        "settings": {"decay": s.get("decay"), "neutralization": s.get("neutralization"),
                     "truncation": s.get("truncation")},
        "source": "submit_best", "category": "submitted",
    }


def attempt(client: BrainClient, alpha_id: str) -> bool:
    """Run real checks (ignoring spurious self-correlation) then submit. True on success."""
    d = client.alpha(alpha_id)
    isd = d.get("is", {}) or {}
    # Block only on REAL failing checks (not SELF_CORRELATION vs own unsubmitted copies).
    checks = isd.get("checks", []) or []
    blocking = [c.get("name") for c in checks
                if c.get("result") == "FAIL" and c.get("name") != "SELF_CORRELATION"]
    if blocking:
        print(f"  {alpha_id}: real in-sample checks fail {blocking} — skip")
        return False
    try:
        client.submit(alpha_id)
    except BrainError as e:
        print(f"  {alpha_id}: submit rejected by BRAIN — {str(e)[:120]}")
        ledger.append([_row_from_detail(d, submitted=False)])
        return False
    print(f"  ✅ SUBMITTED {alpha_id} | sharpe={isd.get('sharpe')} fit={isd.get('fitness')} | "
          f"{(d.get('regular') or {}).get('code') if isinstance(d.get('regular'),dict) else d.get('regular')}")
    row = _row_from_detail(d, submitted=True)
    ledger.append([row]); ledger.record_submitted([row])
    return True


def scan(client: BrainClient, min_sharpe: float, min_fitness: float, limit: int) -> list[str]:
    """Return UNSUBMITTED alpha ids meeting the metric bar, best fitness first."""
    r = client.s.get(f"{API}/users/self/alphas?limit={limit}&order=-dateCreated")
    r.raise_for_status()
    res = r.json().get("results", [])
    cands = []
    for a in res:
        if a.get("status") != "UNSUBMITTED":
            continue
        isd = a.get("is", {}) or {}
        sh, fi = isd.get("sharpe"), isd.get("fitness")
        if sh is None or fi is None:
            continue
        if sh >= min_sharpe and fi >= min_fitness:
            cands.append((fi, a.get("id")))
    cands.sort(reverse=True)
    return [aid for _, aid in cands]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*", help="alpha ids to submit")
    ap.add_argument("--scan", action="store_true", help="scan account for qualifiers")
    ap.add_argument("--min-sharpe", type=float, default=1.25)
    ap.add_argument("--min-fitness", type=float, default=1.0)
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--target", type=int, default=20, help="stop once this many are live total")
    args = ap.parse_args()

    client = BrainClient.login()
    ids = list(args.ids)
    if args.scan:
        ids += scan(client, args.min_sharpe, args.min_fitness, args.limit)
    if not ids:
        print("No candidate alpha ids."); return

    have = ledger.submitted_count()
    print(f"Currently {have} submitted; attempting {len(ids)} candidates toward {args.target}.")
    for aid in ids:
        if ledger.submitted_count() >= args.target:
            print("Target reached."); break
        attempt(client, aid)
    print(f"Done. Submitted total now: {ledger.submitted_count()}")


if __name__ == "__main__":
    main()
