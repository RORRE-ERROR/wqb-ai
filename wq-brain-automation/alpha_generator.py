"""Generate candidate FAST-expression alphas from data fields + templates.

The idea: pull real data fields from your account's available datasets, then
plug them into a small library of well-known alpha "shapes" (reversal,
momentum, ranked ratios, etc.). This gives you sensible starting points to
simulate, not random noise.
"""

from __future__ import annotations

import re
import logging
from itertools import cycle

from brain_client import BrainClient, SimSettings

log = logging.getLogger("gen")

# Each template takes one or two MATRIX field names. {f} = primary field,
# {g} = secondary field. These are classic, simulation-safe shapes.
TEMPLATES = [
    "rank({f})",
    "-ts_delta({f}, 5)",                       # short-term reversal
    "ts_delta({f}, 20)",                       # momentum
    "rank(ts_delta({f}, 5))",
    "-ts_rank({f}, 22)",
    "rank({f} / (ts_mean({f}, 20) + 1e-6))",
    "ts_zscore({f}, 20)",
    "-rank(ts_std_dev({f}, 20))",
    "rank({f}) - rank({g})",
    "ts_corr(rank({f}), rank({g}), 10)",
    "group_rank({f}, industry)",
    "winsorize(ts_backfill({f}, 20), std=4)",
]


def pick_fields(client: BrainClient, settings: SimSettings,
                dataset_id: str = "fundamental6", n: int = 8) -> list[str]:
    """Fetch usable MATRIX data fields for the configured region/delay."""
    fields = client.data_fields(settings, dataset_id=dataset_id, limit=n * 4)
    matrix = [f["id"] for f in fields if f.get("type") == "MATRIX"]
    if not matrix:
        # Fallback to always-available price/volume fields.
        log.warning("No MATRIX fields from dataset %s; using price/volume.", dataset_id)
        matrix = ["close", "open", "high", "low", "volume", "vwap", "returns", "cap"]
    log.info("Using %d data fields: %s", len(matrix[:n]), matrix[:n])
    return matrix[:n]


def generate(fields: list[str], count: int = 10) -> list[str]:
    """Build `count` distinct alpha expressions from fields + templates."""
    exprs: list[str] = []
    seen: set[str] = set()
    field_cycle = cycle(fields)
    template_cycle = cycle(TEMPLATES)

    # Walk templates; for two-field templates pair adjacent fields.
    attempts = 0
    while len(exprs) < count and attempts < count * 20:
        attempts += 1
        tmpl = next(template_cycle)
        f = next(field_cycle)
        g = next(field_cycle)
        expr = tmpl.format(f=f, g=g)
        if expr not in seen:
            seen.add(expr)
            exprs.append(expr)
    return exprs


# Deterministic-but-varied mutations so a fixed seed expr yields a spread of
# children without random.* (and without depending on run order).
_WINDOW_DELTAS = (-5, -2, 2, 5, 10)
_WRAPPERS = ("rank({})", "-{}", "ts_rank({}, 22)", "winsorize({}, std=4)", "zscore({})")


def mutate(expr: str, fields: list[str], variant: int) -> str:
    """Produce one child of `expr`. `variant` selects a deterministic tweak:
    shift a time-window integer, wrap in another operator, or swap a field."""
    kind = variant % 3

    if kind == 0:  # nudge the first integer window found
        m = re.search(r"\b(\d{1,3})\b", expr)
        if m:
            w = int(m.group(1))
            delta = _WINDOW_DELTAS[variant % len(_WINDOW_DELTAS)]
            new_w = max(2, w + delta)
            return expr[: m.start(1)] + str(new_w) + expr[m.end(1):]

    if kind == 1:  # wrap the whole expression
        wrapper = _WRAPPERS[variant % len(_WRAPPERS)]
        return wrapper.format(expr)

    # kind == 2: swap one field token for another available field
    if fields:
        for fld in fields:
            if re.search(rf"\b{re.escape(fld)}\b", expr):
                repl = fields[variant % len(fields)]
                if repl != fld:
                    return re.sub(rf"\b{re.escape(fld)}\b", repl, expr, count=1)
    return expr  # nothing to change; caller dedups


def evolve(parents: list[str], fields: list[str], children_each: int = 4) -> list[str]:
    """Generate a fresh batch of mutated children from the best parents."""
    out: list[str] = []
    seen: set[str] = set(parents)
    for p in parents:
        for v in range(children_each):
            child = mutate(p, fields, v)
            if child not in seen:
                seen.add(child)
                out.append(child)
    return out
