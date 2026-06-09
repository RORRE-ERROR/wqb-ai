"""Claude-assisted alpha generation and fine-tuning.

Uses the Anthropic API (claude-opus-4-8) to (a) propose FAST-expression alphas
from real, non-price/volume data fields, and (b) refine alphas that simulated
but missed the quality bar — feeding their metrics + failing checks back so
Claude reasons about what to change.

Prompt caching: the big static reference (operator cheat-sheet + the account's
real data fields) lives in a cached system block, so the many refine calls
across an overnight run reuse it at ~0.1x cost instead of re-sending it.
"""

from __future__ import annotations

import os
import json
import logging
from getpass import getpass

import anthropic
from pydantic import BaseModel

from brain_client import BrainClient, SimSettings, SimResult

log = logging.getLogger("claude")

MODEL = "claude-opus-4-8"

# Datasets to draw fields from. Deliberately EXCLUDES price/volume (pv*).
# fundamental* = balance-sheet/income; analyst* = estimates; news*/sentiment* = alt.
DEFAULT_DATASETS = ["fundamental6", "fundamental2", "analyst4", "analyst11"]

# A compact, accurate FASTEXPR operator cheat-sheet. Augmented at runtime with
# the operators actually available on the user's account.
FASTEXPR_GUIDE = """\
You write alphas in WorldQuant BRAIN's FAST expression language (FASTEXPR).
An alpha is a single expression evaluated cross-sectionally each day; the output
vector becomes position weights after neutralization.

Core operators you may use:
- Cross-section: rank(x), zscore(x), winsorize(x, std=4), normalize(x),
  scale(x), quantile(x), group_rank(x, group), group_zscore(x, group),
  group_neutralize(x, group)  [group ∈ industry, subindustry, sector, market]
- Time-series: ts_mean(x,d), ts_std_dev(x,d), ts_delta(x,d), ts_sum(x,d),
  ts_rank(x,d), ts_zscore(x,d), ts_corr(x,y,d), ts_regression(y,x,d),
  ts_decay_linear(x,d), ts_backfill(x,d), ts_delay(x,d), ts_min(x,d), ts_max(x,d)
- Arithmetic/logic: + - * /, abs, log, sign, power(x,e), max, min,
  if_else(cond, a, b), <, >, ==
- Cleanup: ts_backfill (fill NaNs), winsorize (cap outliers)

Rules:
- Output ONE expression per alpha. No assignments, no semicolons, no comments.
- Use only the data fields provided below (do NOT invent field names).
- Avoid raw price/volume fields (close, open, high, low, volume, vwap, returns, cap).
- Prefer rank/zscore wrapping for stable, neutral, lower-turnover signals.
- Decay (ts_decay_linear or the decay setting) reduces turnover; combine signals
  with care to keep them economically sensible, not just curve-fit.

ORIGINALITY BAR (important): do NOT submit crowded, textbook signals. These are
over-used and almost always fail BRAIN's correlation check — avoid them:
- plain single-field cross-section: rank(field), zscore(field), -rank(field)
- plain price reversal / momentum: -ts_delta(x, 5), ts_delta(x, 20), -ts_rank(x, n)
- a lone ranked ratio with no conditioning or interaction
Instead, build alphas with genuine structure and a clear economic thesis:
- COMBINE 2-3 economically distinct fields (e.g. a quality metric gated by a
  growth or revisions metric) rather than one field wrapped in an operator.
- CONDITION the signal: if_else(...) or multiplicative gating so it only takes
  positions where the thesis holds (e.g. cheap AND improving, not just cheap).
- Use TS×CS interplay: ts_regression / ts_corr residuals, ts_zscore of a
  fundamental relative to its own history, change-in-rank, acceleration
  (ts_delta of ts_delta), divergence between two related series.
- Use GROUP operators (group_rank/group_zscore/group_neutralize by industry or
  subindustry) to express *relative* views and shed sector beta.
- Apply ROBUST transforms (winsorize, ts_backfill, sign-of-change, nonlinear
  power) so the signal is stable, not outlier-driven.
Each alpha should read like a thesis a researcher could defend, not a template.
"""


class AlphaIdea(BaseModel):
    expression: str
    rationale: str


class AlphaBatch(BaseModel):
    alphas: list[AlphaIdea]


def _api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        key = getpass("Anthropic API key (for Claude-assisted generation): ").strip()
    return key


def collect_fields(client: BrainClient, settings: SimSettings,
                   datasets: list[str] | None = None, per_dataset: int = 20) -> list[dict]:
    """Pull MATRIX fields (id + description) from several non-price datasets."""
    datasets = datasets or DEFAULT_DATASETS
    fields: list[dict] = []
    seen: set[str] = set()
    for ds in datasets:
        try:
            for f in client.data_fields(settings, dataset_id=ds, limit=per_dataset * 2):
                if f.get("type") == "MATRIX" and f["id"] not in seen:
                    seen.add(f["id"])
                    fields.append({"id": f["id"],
                                   "desc": (f.get("description") or "")[:120],
                                   "dataset": ds})
                if len([x for x in fields if x["dataset"] == ds]) >= per_dataset:
                    break
        except Exception as e:  # noqa: BLE001
            log.warning("could not fetch fields for dataset %s: %s", ds, e)
    log.info("Collected %d non-price data fields across %s", len(fields), datasets)
    return fields


class ClaudeAlphaGenerator:
    def __init__(self, fields: list[dict], settings: SimSettings,
                 quality_desc: str, api_key: str | None = None):
        self.client = anthropic.Anthropic(api_key=api_key or _api_key())
        self.fields = fields
        self.settings = settings
        self.quality_desc = quality_desc
        self._system = self._build_system()

    def _build_system(self) -> list[dict]:
        field_lines = "\n".join(
            f"- {f['id']} ({f['dataset']}): {f['desc']}" for f in self.fields
        )
        text = (
            f"{FASTEXPR_GUIDE}\n\n"
            f"Simulation context: region={self.settings.region}, "
            f"universe={self.settings.universe}, delay={self.settings.delay}.\n\n"
            f"A SUBMITTABLE 'good' alpha must meet: {self.quality_desc}\n\n"
            f"Available data fields (use ONLY these):\n{field_lines}"
        )
        # Single big cached block — stable across the whole run.
        return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]

    def _ask(self, instruction: str, n: int) -> list[AlphaIdea]:
        try:
            resp = self.client.messages.parse(
                model=MODEL,
                max_tokens=8000,
                thinking={"type": "adaptive"},
                system=self._system,
                messages=[{"role": "user", "content": instruction}],
                output_format=AlphaBatch,
            )
            batch = resp.parsed_output
            if batch:
                ideas = batch.alphas[:n]
                if resp.usage:
                    log.info("Claude: %d ideas (cache_read=%s, in=%s, out=%s)",
                             len(ideas), resp.usage.cache_read_input_tokens,
                             resp.usage.input_tokens, resp.usage.output_tokens)
                return ideas
        except anthropic.APIError as e:
            log.warning("Claude API error: %s", e)
        return []

    def generate(self, n: int, avoid: list[str] | None = None) -> list[str]:
        avoid_txt = ""
        if avoid:
            avoid_txt = ("\n\nDo NOT repeat or trivially vary these already-tried "
                         "expressions:\n" + "\n".join(f"- {a}" for a in avoid[-40:]))
        instr = (
            f"Propose {n} DIVERSE, NON-CROWDED candidate alphas likely to clear the "
            f"quality bar AND pass BRAIN's self/prod correlation check. "
            f"Each must combine multiple economically distinct fields and/or condition "
            f"the signal (gating, group-relative, ts-vs-cs interplay) — NOT a single "
            f"field wrapped in one operator, and NOT plain reversal/momentum. "
            f"Vary the economic thesis (value, quality, growth, revisions, accruals, "
            f"sentiment, dispersion) and the operator structure across the batch. "
            f"Keep them industry-neutral with moderate turnover. For each, give a "
            f"one-line rationale naming the economic thesis.{avoid_txt}"
        )
        return [i.expression for i in self._ask(instr, n)]

    def refine(self, results: list[SimResult], n: int) -> list[str]:
        """Given simulated alphas with metrics + failing checks, ask Claude to fix them."""
        report = []
        for r in results:
            report.append(json.dumps({
                "expression": r.expression,
                "sharpe": r.sharpe, "fitness": r.fitness,
                "turnover": r.turnover, "drawdown": r.metrics.get("drawdown"),
                "grade": r.grade, "failing_checks": r.failing_checks(),
            }))
        instr = (
            "These alphas simulated but did NOT meet the bar. For each, diagnose the "
            "likely cause (low Sharpe → weak signal; high turnover → add decay/smoothing; "
            "low fitness → improve return/risk; failed correlation → change the economic "
            "idea or fields) and propose an IMPROVED variant. Also add a few fresh ideas. "
            f"Return {n} expressions total with rationales.\n\nResults:\n"
            + "\n".join(report)
        )
        return [i.expression for i in self._ask(instr, n)]
