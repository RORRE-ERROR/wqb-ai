#!/usr/bin/env python3
"""Standalone WorldQuant BRAIN alpha refiner — ONE self-contained file, NO AI.

Everything lives in this single file: the alphas you want to submit, the BRAIN
API client, and a deterministic refiner. It depends on nothing but `requests`.

WHAT IT DOES
  For each alpha in the ALPHAS list below, it:
    1. Simulates it on your BRAIN account.
    2. If it is already "good" -> submits it and records it (see below).
    3. Otherwise it *edits and refines* the expression with fixed, rule-based
       transforms (reduce turnover, tame outliers, neutralize, sector-neutralize)
       AND sweeps the simulation settings (decay x neutralization x truncation),
       re-simulating and keeping whatever scores best — until it's good,
       a round makes no progress, or MAX_ROUNDS is hit.

  A "good" alpha = COMPLETE and EVERY BRAIN check passes: 0 FAIL and 0 WARNING.
  When an alpha is good it SUBMITS the alpha for you automatically (set
  SUBMIT=False below to only flag it instead) AND appends a full record —
  expression, settings, metrics, checks, alpha id, submit status — to RECORD_FILE.

════════════════════════════════════════════════════════════════════════════
HOW TO RUN  (everything you need is in THIS one file — nothing else required)
════════════════════════════════════════════════════════════════════════════

STEP 0 — Requirements
  • Python 3.9+  and the `requests` package. Install it once if missing:
        pip install requests
  • A WorldQuant BRAIN account (https://platform.worldquantbrain.com).
  • OPTIONAL — to use AI refinement, the `anthropic` package and an Anthropic
    API key:   pip install anthropic
    (Not needed at all if you run in the built-in, no-AI mode.)
  • No other files, folders, or config. This script is fully self-contained.

STEP 1 — Run it
        python3 alpha_refiner.py
  (From any directory. If you made it executable with `chmod +x alpha_refiner.py`
   you can also run it as  ./alpha_refiner.py )

STEP 2 — Log in
  It asks for your BRAIN email, then your password (hidden while typing —
  never echoed, logged, or written to disk).
  To avoid the prompt, export the credentials first:
        export BRAIN_EMAIL=you@example.com
        export BRAIN_PASSWORD='your-password'
        python3 alpha_refiner.py
  NOTE: if your account needs biometric/persona verification, do it once in a
  browser, then re-run.

STEP 2.5 — Choose AI or built-in refinement
  It asks:  "Use AI (Claude) to refine the alphas? [y/N]".
    • y -> it asks for your Anthropic API key (hidden; or read from the
           ANTHROPIC_API_KEY env var), then Claude (claude-opus-4-8) proposes
           improved variants for each alpha — it sees the alpha's Sharpe/fitness/
           turnover/drawdown + failing/warning checks and reasons about fixes,
           grounded on your account's real (non price/volume) data fields. This
           mirrors the wq-brain-automation Claude workflow.
    • N -> the built-in deterministic refiner (rule-based edits, no AI, no key).
  Either way the settings sweep and BRAIN's own simulation decide the winner,
  and a good alpha is still defined the same way (0 FAIL, 0 WARNING). If an AI
  call fails, it automatically falls back to the rule-based edits for that round.

STEP 3 — Enter your alphas, one per line
  At each  `alpha #N>`  prompt, paste one expression and press Enter.
  When you have entered enough, type  done  (or  enough , or just press Enter
  on an empty line). Example session:
        alpha #1> ebit / (assets + 1e-6)
        alpha #2> (cashflow - debt) / (assets + 1e-6)
        alpha #3> done
  (If you enter nothing, it falls back to the example ALPHAS list below.)

STEP 4 — Let it work (no further input needed)
  For each alpha it simulates on BRAIN, and if the alpha is not yet "good" it
  refines it automatically: rule-based expression edits + a sweep over
  decay × neutralization × truncation, keeping whatever BRAIN scores best,
  for up to MAX_ROUNDS rounds.

  A "good" alpha = COMPLETE and EVERY BRAIN check passes: 0 FAIL and 0 WARNING.

STEP 5 — What happens to a good alpha (automatic)
  • It is NAMED in order: refined_1, refined_2, refined_3, ...
  • It is SUBMITTED for you automatically.
  • A full record is APPENDED to the record file (see OUTPUT below):
    name, input expression, refined expression, alpha id, submit status,
    full settings, metrics, grade, and every check.

WHEN THE PROGRAM STOPS EARLY
  Plain check FAILs/WARNINGs are normal — they just trigger more refining and
  never stop the run. But a REAL simulation error (unknown syntax, bad/unknown
  field, or an API failure) cannot be refined, so the program STOPS immediately,
  prints which alpha broke and why, and asks you to fix that alpha and re-run.

OUTPUT
  • Live progress is logged to the terminal as it runs.
  • Records of good alphas are appended (one JSON object per line) to:
        submitted_alphas.jsonl   (created next to this script)
  • A REFINEMENT REPORT is printed at the end summarizing every alpha.

SETTINGS YOU CAN CHANGE (all near the top of this file, no other files involved)
  REGION, UNIVERSE, DELAY ... which BRAIN universe to simulate on.
  MAX_ROUNDS ............... how hard to refine each alpha.
  SWEEP_SETTINGS .......... also sweep decay/neutralization/truncation (True/False).
  WORKERS ................. concurrent simulations (keep small; BRAIN throttles).
  SUBMIT .................. True = auto-submit good alphas; False = only flag+record.
  USE_AI .................. None = ask at runtime; True = always AI; False = never.
  AI_MODEL / AI_VARIANTS / AI_DATASETS ... Claude model, #variants/round, fields.
  NAME_PREFIX ............. base name for submitted alphas (refined_1, refined_2, ...).
  RECORD_FILE ............. where records are written.
  MIN_SHARPE / MIN_FITNESS / MAX_DRAWDOWN / MIN_GRADE ... only steer the refiner's
                           scoring; the submit gate is BRAIN's own checks.

IMPORTANT — SUBMITTING IS REAL AND COUNTS AGAINST YOUR DAILY BRAIN LIMIT.
  To test the whole flow WITHOUT submitting, set  SUBMIT = False  below; it will
  still refine, name, and record, just not submit.

There is NO language model anywhere. Every edit is a deterministic rule;
BRAIN's own simulation decides which edit wins.
"""

from __future__ import annotations

import os
import json
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from getpass import getpass
from typing import Any

import requests

# ════════════════════════════════════════════════════════════════════════════
# EDIT HERE — put the alphas you want to submit in this list (one per string).
# Fundamental fields only in the examples (no price/volume). Swap in your own.
# ════════════════════════════════════════════════════════════════════════════
ALPHAS = [
    "ebit / (assets + 1e-6)",                                    # value: earnings yield
    "(cashflow - debt) / (assets + 1e-6)",                       # quality: cash-rich, low-debt
    "ts_delta(sales, 60) / (ts_delay(sales, 60) + 1e-6)",        # growth: sales acceleration
]

# ── Config (edit freely) ────────────────────────────────────────────────────
REGION       = "USA"
UNIVERSE     = "TOP3000"
DELAY        = 1
MAX_ROUNDS   = 3        # refinement rounds per alpha
SWEEP_SETTINGS = True   # also sweep decay x neutralization x truncation
WORKERS      = 3        # concurrent simulations (BRAIN throttles; keep small)
SUBMIT       = True     # auto-submit good alphas; set False to only flag them
NAME_PREFIX  = "refined" # submitted alphas are named NAME_PREFIX_1, _2, _3, ... in order
RECORD_FILE  = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "submitted_alphas.jsonl")  # one JSON record per line

# ── AI (optional) ───────────────────────────────────────────────────────────
# USE_AI = None  -> ask at runtime ("Use AI? y/n").  True -> always AI.  False -> never.
USE_AI       = None
AI_MODEL     = "claude-opus-4-8"   # Anthropic model used when AI is on
AI_VARIANTS  = 6                   # how many refined candidates Claude proposes per round
AI_DATASETS  = ["fundamental6", "fundamental2", "analyst4", "analyst11"]  # non price/volume

# ── The submittable bar ─────────────────────────────────────────────────────
MIN_SHARPE   = 1.25
MIN_FITNESS  = 1.0
MAX_DRAWDOWN = 0.10
MIN_GRADE    = "GOOD"   # AVERAGE < GOOD < EXCELLENT < SPECTACULAR
# ════════════════════════════════════════════════════════════════════════════


API = "https://api.worldquantbrain.com"
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("refine")

GRADE_ORDER = {"INFERIOR": 0, "AVERAGE": 1, "GOOD": 2, "EXCELLENT": 3, "SPECTACULAR": 4}


def grade_rank(grade: str | None) -> int:
    return GRADE_ORDER.get((grade or "").upper(), -1)


class BrainError(RuntimeError):
    pass


# ─────────────────────────────────────────────────────────────────────────────
# Simulation settings + result containers
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class SimSettings:
    region: str = "USA"
    universe: str = "TOP3000"
    instrumentType: str = "EQUITY"
    delay: int = 1
    decay: int = 0
    neutralization: str = "INDUSTRY"
    truncation: float = 0.08
    pasteurization: str = "ON"
    unitHandling: str = "VERIFY"
    nanHandling: str = "ON"
    language: str = "FASTEXPR"
    visualization: bool = False
    testPeriod: str = "P0Y"

    def as_dict(self) -> dict[str, Any]:
        return {
            "instrumentType": self.instrumentType, "region": self.region,
            "universe": self.universe, "delay": self.delay, "decay": self.decay,
            "neutralization": self.neutralization, "truncation": self.truncation,
            "pasteurization": self.pasteurization, "unitHandling": self.unitHandling,
            "nanHandling": self.nanHandling, "language": self.language,
            "visualization": self.visualization, "testPeriod": self.testPeriod,
        }


@dataclass
class SimResult:
    expression: str
    settings: SimSettings
    alpha_id: str | None = None
    status: str = "PENDING"
    error: str | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    checks: list[dict] = field(default_factory=list)
    grade: str | None = None

    @property
    def sharpe(self) -> float | None:
        return self.metrics.get("sharpe")

    @property
    def fitness(self) -> float | None:
        return self.metrics.get("fitness")

    def failing_checks(self) -> list[str]:
        return [c.get("name", "?") for c in self.checks
                if (c.get("result") or "").upper() in ("FAIL", "ERROR")]

    def warning_checks(self) -> list[str]:
        return [c.get("name", "?") for c in self.checks
                if (c.get("result") or "").upper() == "WARNING"]

    def summary(self) -> str:
        if self.error:
            return f"ERROR: {self.error}"
        m = self.metrics
        if not m:
            return "no metrics"
        g = f" grade={self.grade}" if self.grade else ""
        return (f"sharpe={m.get('sharpe'):+.3f} fitness={m.get('fitness'):+.3f} "
                f"turnover={m.get('turnover'):.3f} returns={m.get('returns'):+.4f}{g}")


# ─────────────────────────────────────────────────────────────────────────────
# Minimal BRAIN REST client (auth, simulate+poll, checks)
# ─────────────────────────────────────────────────────────────────────────────
class BrainClient:
    def __init__(self) -> None:
        self.s = requests.Session()
        self.s.headers.update({"Content-Type": "application/json"})

    @classmethod
    def login(cls) -> "BrainClient":
        email = (os.environ.get("BRAIN_EMAIL") or input("BRAIN email: ")).strip()
        password = os.environ.get("BRAIN_PASSWORD") or getpass("BRAIN password: ")
        c = cls()
        r = c.s.post(f"{API}/authentication", auth=(email, password))
        if r.status_code == 201:
            log.info("Authenticated as %s", email)
            return c
        if r.status_code == 401:
            if "persona" in r.headers.get("WWW-Authenticate", "").lower() \
                    or "biometric" in r.text.lower():
                raise BrainError("Account requires biometric verification. Complete it "
                                 "in a browser once, then re-run.\n" + r.text[:300])
            raise BrainError("Login failed: bad email/password (401).")
        raise BrainError(f"Login failed: HTTP {r.status_code}: {r.text[:300]}")

    def _start_sim(self, expression: str, settings: SimSettings) -> str:
        payload = {"type": "REGULAR", "settings": settings.as_dict(), "regular": expression}
        r = self.s.post(f"{API}/simulations", json=payload)
        if r.status_code not in (200, 201):
            raise BrainError(f"submit failed HTTP {r.status_code}: {r.text[:300]}")
        loc = r.headers.get("Location")
        if not loc:
            raise BrainError(f"submit returned no Location header: {r.text[:300]}")
        return loc

    def _poll(self, progress_url: str, timeout: float = 600) -> str:
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = self.s.get(progress_url)
            if r.headers.get("Retry-After"):
                time.sleep(float(r.headers["Retry-After"]))
                continue
            r.raise_for_status()
            body = r.json()
            if body.get("status") == "COMPLETE" or body.get("alpha"):
                if not body.get("alpha"):
                    raise BrainError(f"complete but no alpha id: {body}")
                return body["alpha"]
            if body.get("status") in ("ERROR", "FAILED"):
                raise BrainError(f"simulation failed: {body.get('message', body)}")
            time.sleep(2)
        raise BrainError("simulation timed out")

    def _alpha(self, alpha_id: str) -> dict:
        r = self.s.get(f"{API}/alphas/{alpha_id}")
        r.raise_for_status()
        return r.json()

    def simulate(self, expression: str, settings: SimSettings,
                 timeout: float = 600) -> SimResult:
        res = SimResult(expression=expression, settings=settings)
        try:
            res.alpha_id = self._poll(self._start_sim(expression, settings), timeout)
            detail = self._alpha(res.alpha_id)
            is_ = detail.get("is", {}) or {}
            res.metrics = {k: is_.get(k) for k in
                           ("sharpe", "fitness", "turnover", "returns", "margin",
                            "drawdown", "longCount", "shortCount")}
            res.checks = is_.get("checks", []) or []
            res.grade = detail.get("grade")
            res.status = "COMPLETE"
        except Exception as e:  # noqa: BLE001 — record, don't crash the batch
            res.status, res.error = "ERROR", str(e)
            log.warning("simulate failed for %r: %s", expression, e)
        return res

    def submit(self, alpha_id: str, timeout: float = 600) -> dict:
        """Submit a finished alpha. BRAIN runs submission checks asynchronously and
        signals 'still working' with a Retry-After header; we poll until it settles.
        Returns the final response body (may include submission-check results)."""
        url = f"{API}/alphas/{alpha_id}/submit"
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = self.s.post(url)
            retry = r.headers.get("Retry-After")
            if retry:
                time.sleep(float(retry))
                continue
            if r.status_code in (200, 201):
                try:
                    return r.json() if r.text.strip() else {}
                except ValueError:
                    return {}
            raise BrainError(f"submit failed HTTP {r.status_code}: {r.text[:300]}")
        raise BrainError("submit timed out")

    def set_name(self, alpha_id: str, name: str) -> None:
        """Name the alpha on BRAIN (used to number submitted alphas in order)."""
        r = self.s.patch(f"{API}/alphas/{alpha_id}", json={"name": name})
        if r.status_code not in (200, 201, 204):
            raise BrainError(f"set name failed HTTP {r.status_code}: {r.text[:200]}")

    def data_fields(self, settings: SimSettings, dataset_id: str | None = None,
                    limit: int = 50) -> list[dict]:
        """List usable data fields for this region/universe/delay (for the AI prompt)."""
        params = {"instrumentType": settings.instrumentType, "region": settings.region,
                  "universe": settings.universe, "delay": settings.delay,
                  "limit": limit, "offset": 0}
        if dataset_id:
            params["dataset.id"] = dataset_id
        r = self.s.get(f"{API}/data-fields", params=params)
        r.raise_for_status()
        return r.json().get("results", [])


# ─────────────────────────────────────────────────────────────────────────────
# Concurrency + scoring + settings sweep
# ─────────────────────────────────────────────────────────────────────────────
def run_batch(client: BrainClient, expressions: list[str], settings: SimSettings,
              workers: int) -> list[SimResult]:
    out: list[SimResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(client.simulate, e, settings): e for e in expressions}
        for fut in as_completed(futs):
            r = fut.result()
            log.info("[%s] %s -> %s", r.alpha_id or "—", r.expression, r.summary())
            out.append(r)
    return out


def score(r: SimResult) -> float:
    if r.status != "COMPLETE":
        return float("-inf")
    base = r.fitness if r.fitness is not None else abs(r.sharpe or 0.0)
    # Push clean alphas above equally-fit ones with checks still failing/warning,
    # so the hill-climb aims for "0 FAIL, 0 WARNING", not just raw fitness.
    penalty = 1.0 * len(r.failing_checks()) + 0.5 * len(r.warning_checks())
    return base - penalty


def settings_sweep(client: BrainClient, base: SimResult, workers: int) -> list[SimResult]:
    grid = [replace(base.settings, decay=d, neutralization=n, truncation=t)
            for d in (0, 4, 8)
            for n in ("INDUSTRY", "SUBINDUSTRY", "MARKET")
            for t in (0.05, 0.08, 0.10)]
    log.info("│  sweeping %d setting combos for %r", len(grid), base.expression)
    out: list[SimResult] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(client.simulate, base.expression, s): s for s in grid}
        for fut in as_completed(futs):
            out.append(fut.result())
    return out


# ─────────────────────────────────────────────────────────────────────────────
# The submittable bar
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class Quality:
    min_sharpe: float = 1.25
    min_fitness: float = 1.0
    max_drawdown: float = 0.10
    min_grade: str = "GOOD"

    def meets_metrics(self, r: SimResult) -> bool:
        if r.status != "COMPLETE" or not r.metrics:
            return False
        dd = r.metrics.get("drawdown")
        return ((r.sharpe or 0) >= self.min_sharpe
                and (r.fitness or 0) >= self.min_fitness
                and (dd is None or abs(dd) <= self.max_drawdown)
                and grade_rank(r.grade) >= grade_rank(self.min_grade))

    def submittable(self, r: SimResult) -> bool:
        # "Good" = a completed sim where EVERY BRAIN check passes: 0 FAIL, 0 WARNING.
        # BRAIN's own checks are the authority; the metric thresholds above only
        # steer the refiner's scoring, they are not the submit gate.
        return (r.status == "COMPLETE" and bool(r.checks)
                and not r.failing_checks() and not r.warning_checks())

    def describe(self) -> str:
        return "every BRAIN check passes with 0 FAIL and 0 WARNING"


# ─────────────────────────────────────────────────────────────────────────────
# Deterministic, rule-based expression edits (no randomness, no AI).
# ─────────────────────────────────────────────────────────────────────────────
def _starts(expr: str, head: str) -> bool:
    return expr.lstrip().startswith(head)


def expression_variants(expr: str, decays=(3, 5, 10)) -> list[str]:
    e = expr.strip()
    cand: list[str] = []
    for d in decays:                                    # reduce turnover
        cand.append(f"ts_decay_linear({e}, {d})")
    if not _starts(e, "winsorize("):                    # tame outliers / fat tails
        cand.append(f"winsorize({e}, std=4)")
    if "ts_backfill(" not in e:                         # ensure daily coverage
        cand.append(f"ts_backfill({e}, 5)")
    if not _starts(e, "rank("):                         # cross-sectional normalise
        cand.append(f"rank({e})")
    if not _starts(e, "zscore("):
        cand.append(f"zscore({e})")
    if "group_neutralize(" not in e:                    # shed sector beta (correlation fix)
        for grp in ("industry", "subindustry"):
            cand.append(f"group_neutralize({e}, {grp})")
    seen, out = set(), []
    for c in cand:
        if c != e and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def _skey(s: SimSettings) -> tuple:
    return (s.decay, s.neutralization, s.truncation)


def submittable_banner(r: SimResult) -> None:
    """Loud, unambiguous banner when a good alpha (0 FAIL, 0 WARNING) is found."""
    print("\n" + "✅" * 23)
    print("✅ GOOD ALPHA — every check passes (0 FAIL, 0 WARNING)")
    print(f"   alpha id  : {r.alpha_id}")
    print(f"   expression: {r.expression}")
    print(f"   settings  : {r.settings.neutralization}, decay={r.settings.decay}, "
          f"trunc={r.settings.truncation}")
    print(f"   metrics   : {r.summary()}")
    print(f"   open in BRAIN: https://platform.worldquantbrain.com/alpha/{r.alpha_id}")
    print("✅" * 23)


def make_record(src: str, r: SimResult, submit_status: str, name: str) -> dict:
    """A complete, replayable record of a good alpha and how it was simulated."""
    return {
        "name": name,
        "input_expression": src,
        "final_expression": r.expression,
        "alpha_id": r.alpha_id,
        "submit_status": submit_status,
        "settings": r.settings.as_dict(),
        "metrics": r.metrics,
        "grade": r.grade,
        "checks": r.checks,
        "brain_link": f"https://platform.worldquantbrain.com/alpha/{r.alpha_id}",
    }


def record_submission(record: dict, path: str) -> None:
    """Append one JSON object per line (JSONL) — survives across runs."""
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, default=str) + "\n")
    log.info("recorded -> %s", path)


# ─────────────────────────────────────────────────────────────────────────────
# OPTIONAL AI MODE (imitates wq-brain-automation's Claude-assisted refinement).
# Only used if you choose "use AI". Imports `anthropic` lazily so the no-AI path
# needs nothing but `requests`. Claude sees each alpha's metrics + failing/warning
# checks and proposes improved FAST-expression variants; the settings sweep and
# BRAIN's own simulation still decide which variant actually wins.
# ─────────────────────────────────────────────────────────────────────────────
FASTEXPR_GUIDE = """\
You write alphas in WorldQuant BRAIN's FAST expression language (FASTEXPR).
An alpha is a single expression evaluated cross-sectionally each day; the output
vector becomes position weights after neutralization.

Core operators you may use:
- Cross-section: rank(x), zscore(x), winsorize(x, std=4), normalize(x), scale(x),
  quantile(x), group_rank(x, group), group_zscore(x, group),
  group_neutralize(x, group)  [group in industry, subindustry, sector, market]
- Time-series: ts_mean(x,d), ts_std_dev(x,d), ts_delta(x,d), ts_sum(x,d),
  ts_rank(x,d), ts_zscore(x,d), ts_corr(x,y,d), ts_regression(y,x,d),
  ts_decay_linear(x,d), ts_backfill(x,d), ts_delay(x,d), ts_min(x,d), ts_max(x,d)
- Arithmetic/logic: + - * /, abs, log, sign, power(x,e), max, min,
  if_else(cond, a, b), <, >, ==
- Cleanup: ts_backfill (fill NaNs), winsorize (cap outliers)

Rules:
- Output ONE expression per alpha. No assignments, no semicolons, no comments.
- Use ONLY data fields that already appear in the user's alpha or in the field
  list below (do NOT invent field names).
- Avoid raw price/volume fields (close, open, high, low, volume, vwap, returns, cap).
- Prefer rank/zscore wrapping and decay for stable, neutral, lower-turnover signals.

ORIGINALITY BAR: do NOT propose crowded, textbook signals (plain rank(field),
plain reversal/momentum, a lone ranked ratio). They fail BRAIN's correlation
check. Instead combine 2-3 economically distinct fields, CONDITION the signal
(if_else / multiplicative gating), use ts-vs-cs interplay (residuals, ts_zscore,
acceleration), use GROUP operators to shed sector beta, and apply ROBUST
transforms (winsorize, ts_backfill). Each alpha should read like a defensible
thesis, not a template.
"""


def collect_fields(client: "BrainClient", settings: "SimSettings",
                   datasets: list[str], per_dataset: int = 15) -> list[dict]:
    """Pull a handful of non-price MATRIX fields to ground the AI's suggestions."""
    fields: list[dict] = []
    seen: set[str] = set()
    for ds in datasets:
        try:
            for f in client.data_fields(settings, dataset_id=ds, limit=per_dataset * 2):
                if f.get("type") == "MATRIX" and f["id"] not in seen:
                    seen.add(f["id"])
                    fields.append({"id": f["id"], "dataset": ds,
                                   "desc": (f.get("description") or "")[:100]})
                if sum(1 for x in fields if x["dataset"] == ds) >= per_dataset:
                    break
        except Exception as e:  # noqa: BLE001 — fields are a nice-to-have, not required
            log.warning("could not fetch fields for dataset %s: %s", ds, e)
    log.info("AI grounded on %d real data fields", len(fields))
    return fields


class AIRefiner:
    """Claude-assisted refinement, mirroring wq-brain-automation/claude_alphas.py."""

    def __init__(self, api_key: str, settings: SimSettings, quality_desc: str,
                 fields: list[dict], model: str = AI_MODEL) -> None:
        import anthropic  # lazy: only needed when AI is chosen
        self._anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        field_lines = "\n".join(f"- {f['id']} ({f['dataset']}): {f['desc']}"
                                for f in fields) or "(none fetched — reuse the alpha's own fields)"
        text = (f"{FASTEXPR_GUIDE}\n\n"
                f"Simulation context: region={settings.region}, "
                f"universe={settings.universe}, delay={settings.delay}.\n\n"
                f"A SUBMITTABLE 'good' alpha must: {quality_desc}\n\n"
                f"Available data fields (prefer these):\n{field_lines}")
        # One big cached system block — reused cheaply across many refine calls.
        self._system = [{"type": "text", "text": text,
                         "cache_control": {"type": "ephemeral"}}]

    def _ask(self, instruction: str, n: int) -> list[str]:
        try:
            resp = self.client.messages.create(
                model=self.model, max_tokens=4000, system=self._system,
                messages=[{"role": "user", "content": instruction
                           + '\n\nReturn ONLY JSON: {"alphas": ["expr1", "expr2", ...]}'}],
            )
            txt = "".join(getattr(b, "text", "") for b in resp.content).strip()
            if txt.startswith("```"):
                txt = txt.strip("`")
                txt = txt[txt.find("{"):]
            start, end = txt.find("{"), txt.rfind("}")
            data = json.loads(txt[start:end + 1]) if start >= 0 else {}
            out = [str(a).strip() for a in data.get("alphas", []) if str(a).strip()]
            log.info("│  Claude proposed %d variant(s)", len(out))
            return out[:n]
        except Exception as e:  # noqa: BLE001 — AI is best-effort; fall back to rules
            log.warning("Claude call failed (%s); falling back to rule-based edits", e)
            return []

    def refine(self, r: SimResult, n: int) -> list[str]:
        """Feed one simulated alpha's metrics + failing/warning checks to Claude."""
        diag = json.dumps({
            "expression": r.expression, "sharpe": r.sharpe, "fitness": r.fitness,
            "turnover": r.metrics.get("turnover"), "drawdown": r.metrics.get("drawdown"),
            "grade": r.grade, "failing_checks": r.failing_checks(),
            "warning_checks": r.warning_checks(),
        })
        instr = ("This alpha simulated but is not yet 'good'. Diagnose why "
                 "(low Sharpe -> weak signal; high turnover -> add decay/smoothing; "
                 "failed/ warning correlation -> change the economic idea or fields) and "
                 f"propose {n} IMPROVED FASTEXPR variants that keep the economic thesis "
                 "but fix the problems. Vary the structure.\n\nResult:\n" + diag)
        return self._ask(instr, n)


# ─────────────────────────────────────────────────────────────────────────────
# Refine ONE alpha: hill-climb over (expression edits) x (settings sweep).
# ─────────────────────────────────────────────────────────────────────────────
def refine_one(client: BrainClient, expr: str, settings: SimSettings, q: Quality,
               max_rounds: int, sweep: bool, workers: int,
               ai: "AIRefiner | None" = None) -> SimResult:
    log.info("┌─ Refining: %s  (%s)", expr, "AI" if ai else "rule-based")
    best = client.simulate(expr, settings)
    if best.status != "COMPLETE":
        # A real error (bad syntax, unknown field, API failure) — NOT a fail/warning
        # count. We cannot refine what won't simulate, so stop and let the user fix it.
        raise BrainError(f"could not simulate {expr!r}: {best.error}")
    log.info("│  base -> %s  id=%s", best.summary(), best.alpha_id)
    tried: set[tuple[str, tuple]] = {(expr, _skey(settings))}

    if q.submittable(best):
        log.info("└─ already meets the bar, no edits needed.")
        return best

    for rnd in range(1, max_rounds + 1):
        pool: list[SimResult] = [best] if best.status == "COMPLETE" else []

        # AI mode asks Claude for improved variants; otherwise use deterministic rules.
        # If the AI call returns nothing, fall back to the rule-based edits.
        proposed = ai.refine(best, AI_VARIANTS) if ai else []
        if not proposed:
            proposed = expression_variants(best.expression)
        variants = [v for v in proposed if (v, _skey(best.settings)) not in tried]
        if variants:
            log.info("│  round %d: trying %d expression edits", rnd, len(variants))
            pool += [r for r in run_batch(client, variants, best.settings, workers)
                     if r.status == "COMPLETE"]
            for v in variants:
                tried.add((v, _skey(best.settings)))

        if sweep:
            log.info("│  round %d: sweeping simulation settings", rnd)
            pool += [r for r in settings_sweep(client, best, workers)
                     if r.status == "COMPLETE"]

        if not pool:
            log.info("└─ round %d produced no completed sims; stopping.", rnd)
            break

        new_best = max(pool, key=score)
        improved = score(new_best) > score(best) + 1e-9
        if improved:
            best = new_best
            log.info("│  round %d best -> %s  [%s decay=%s trunc=%s]  id=%s",
                     rnd, best.summary(), best.settings.neutralization,
                     best.settings.decay, best.settings.truncation, best.alpha_id)
        else:
            log.info("│  round %d: no improvement.", rnd)

        if q.submittable(best):
            log.info("└─ round %d: clears the bar. ✔", rnd)
            return best
        if not improved:
            log.info("└─ refinement stalled; keeping best so far.")
            break

    log.info("└─ done (best below bar): %s", best.summary())
    return best


def prompt_alphas() -> list[str]:
    """Ask the user for alpha expressions one at a time until they say 'enough'."""
    print("\nEnter your alpha expressions, ONE per line.")
    print("Type 'done' or 'enough' (or just press Enter on an empty line) when finished.\n")
    alphas: list[str] = []
    while True:
        try:
            line = input(f"  alpha #{len(alphas) + 1}> ").strip()
        except EOFError:
            break
        if line.lower() in ("", "done", "enough", "q", "quit"):
            if alphas:
                break
            print("  (enter at least one alpha first)")
            continue
        alphas.append(line)
        print(f"    ✓ added — {len(alphas)} alpha(s) so far")
    return alphas


def prompt_use_ai() -> bool:
    """Ask whether to use Claude (AI) or the built-in deterministic refiner."""
    if USE_AI is not None:
        return bool(USE_AI)
    while True:
        ans = input("\nUse AI (Claude) to refine the alphas? [y/N]: ").strip().lower()
        if ans in ("y", "yes"):
            return True
        if ans in ("", "n", "no"):
            return False
        print("  please answer y or n")


def build_ai(client: "BrainClient", settings: "SimSettings", q: "Quality") -> "AIRefiner":
    """Ask for the Anthropic API key and build the Claude-backed refiner."""
    api_key = os.environ.get("ANTHROPIC_API_KEY") or getpass("Anthropic API key: ").strip()
    if not api_key:
        raise SystemExit("No Anthropic API key provided — cannot use AI mode.")
    fields = collect_fields(client, settings, AI_DATASETS)
    return AIRefiner(api_key, settings, q.describe(), fields, model=AI_MODEL)


def main() -> None:
    q = Quality(MIN_SHARPE, MIN_FITNESS, MAX_DRAWDOWN, MIN_GRADE)
    settings = SimSettings(region=REGION, universe=UNIVERSE, delay=DELAY)

    # 1) Credentials first.
    log.info("Logging in to BRAIN...")
    client = BrainClient.login()

    # 2) AI or not? If yes, ask for the API key and ground Claude on real fields.
    ai = build_ai(client, settings, q) if prompt_use_ai() else None
    log.info("Mode: %s", "AI (Claude) refinement" if ai else "built-in rule-based refinement")

    # 3) Then collect alphas interactively (falls back to the ALPHAS list if you
    #    enter none, so the file's examples still work).
    alphas = prompt_alphas()
    if not alphas:
        alphas = [a.strip() for a in ALPHAS if a.strip()]
    if not alphas:
        raise SystemExit("No alphas entered — nothing to do.")

    log.info("Refining %d alpha(s). A good alpha = %s", len(alphas), q.describe())
    log.info("Auto-submit is %s. Records appended to %s",
             "ON" if SUBMIT else "OFF", RECORD_FILE)

    finals: list[SimResult] = []
    statuses: dict[str, str] = {}
    submitted_n = 0
    for expr in alphas:
        # 3) Refine. A hard simulation error (bad syntax, unknown field, API failure)
        #    is raised here and STOPS the whole program so you can fix that alpha.
        try:
            best = refine_one(client, expr, settings, q,
                              max_rounds=MAX_ROUNDS, sweep=SWEEP_SETTINGS,
                              workers=WORKERS, ai=ai)
        except BrainError as e:
            raise SystemExit(
                f"\n⛔ STOPPED on a simulation error (not a fail/warning):\n"
                f"    alpha : {expr}\n"
                f"    error : {e}\n"
                f"Check this alpha (syntax / field names) and run the program again."
            )

        if q.submittable(best):
            # 4) Good alpha: number it in order, submit, and record it with its settings.
            submitted_n += 1
            name = f"{NAME_PREFIX}_{submitted_n}"
            submittable_banner(best)
            if SUBMIT:
                try:
                    log.info("Submitting alpha %s as '%s' ...", best.alpha_id, name)
                    client.submit(best.alpha_id)
                    submit_status = "SUBMITTED"
                    log.info("✅ Submitted %s", best.alpha_id)
                except Exception as e:  # noqa: BLE001 — submit issue, record & continue
                    submit_status = f"SUBMIT_FAILED: {e}"
                    log.warning("✗ Submit failed for %s: %s", best.alpha_id, e)
                try:
                    client.set_name(best.alpha_id, name)
                except Exception as e:  # noqa: BLE001 — naming is best-effort
                    log.warning("could not set name '%s': %s", name, e)
            else:
                submit_status = "GOOD_NOT_SUBMITTED"
            record_submission(make_record(expr, best, submit_status, name), RECORD_FILE)
            statuses[expr] = f"{submit_status} ({name})"
        else:
            statuses[expr] = "BELOW_BAR"
            log.info("✗ Not good after refinement: %s", best.summary())
        finals.append(best)

    # ── final report ───────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("REFINEMENT REPORT")
    print("=" * 70)
    for src, r in zip(alphas, finals):
        st = statuses.get(src, "?")
        tag = "✅ " + st if q.submittable(r) else "below bar"
        print(f"\n[{tag}] input  : {src}")
        if r.expression != src:
            print(f"          refined: {r.expression}")
        print(f"          settings: {r.settings.neutralization}, decay={r.settings.decay}, "
              f"trunc={r.settings.truncation}")
        print(f"          {r.summary()}  id={r.alpha_id}")
        if q.submittable(r):
            print(f"          link: https://platform.worldquantbrain.com/alpha/{r.alpha_id}")
    if any(q.submittable(r) for r in finals):
        print(f"\nRecords written to: {RECORD_FILE}")
    print("=" * 70)


if __name__ == "__main__":
    main()
