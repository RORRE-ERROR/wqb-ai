"""Overnight submittable-alpha harvester.

ONE goal: submit as many alphas as possible (target 50) before a morning deadline.

Real BRAIN submission bar (verified on this account, USA/TOP3000/delay1):
  Sharpe >= 1.25, fitness >= 1.0, turnover <= 0.7, sub-universe Sharpe ok,
  correlation < 0.7 vs LIVE alphas.  (Spurious SELF_CORRELATION vs your own
  unsubmitted copies does NOT block — autorun.try_submit handles that.)

Master lever: turnover. So every diverse, orthogonal base signal is swept across
decay x neutralization; lowering turnover under 0.7 simultaneously raises fitness.
For each base we submit only the single best qualifying setting (siblings would be
self-correlated). Different bases that still correlate are rejected by BRAIN's real
gate (caught), so the live set stays decorrelated automatically.

Resumable: skips (expression, settings) already in the ledger; stops at the target
or the deadline. Run in the background:
  set -a && . ./secrets.env && set +a && source .venv/bin/activate && \
    python3 overnight.py --target 50 --until 08:00 --workers 2
"""
from __future__ import annotations

import time
import argparse
import logging
from datetime import datetime, timedelta
from dataclasses import replace

from brain_client import BrainClient, SimSettings, SimResult
from pipeline import run_batch, score
from autorun import Quality, try_submit
import ledger
import literature_alphas as LIT
import refinements as REF

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger("overnight")


# ---------------------------------------------------------------------------
# Candidate pool: diverse base signals orthogonal to short reversal.
# Each is rank/scale-wrapped (stable, decay-controllable). The sweep adds decay.
# ---------------------------------------------------------------------------
def build_pool() -> list[dict]:
    pool: list[dict] = []
    seen: set[str] = set()

    def add(expr, source, thesis, category):
        e = " ".join(expr.split())
        if e not in seen:
            seen.add(e)
            pool.append({"expression": e, "source": source, "thesis": thesis, "category": category})

    # ===================================================================
    # PROVEN structures from a real quant's submitted-alpha list (jglazar/notes)
    # + community tips. Simple fundamental ratios with LOW truncation pass with
    # tiny turnover and are orthogonal to reversal -> ideal for many submissions.
    # ===================================================================
    add("-1 * rank(ebit / (capex + 0.0001))", "jglazar ebit/capex",
        "Earnings vs capex — proven Sharpe 1.6-2.3, fitness 1.5-2.3, turnover ~2%.", "fund_value")
    add("zscore(cash_st / (debt_st + 0.0001))", "jglazar cash/debt",
        "Liquidity: cash vs short-term debt (proven 1.27/1.29).", "fund_quality")
    add("rank(ts_rank(ebit / (assets + 0.0001), 40))", "ROA ts_rank",
        "Return on assets, time-ranked.", "fund_quality")
    add("-1 * ts_zscore(ebitda / (assets + 0.0001), 63)", "ebitda/assets z",
        "Profitability z-score reversal.", "fund_quality")
    add("-1 * ts_zscore(debt / (ebitda + 0.0001), 63)", "debt/ebitda z",
        "Leverage-to-earnings z-score (safety).", "fund_quality")
    add("rank(actual_sales_value_annual / (assets + 0.0001))", "asset turnover",
        "Asset turnover (sales/assets).", "fund_quality")
    add("rank((actual_sales_value_annual - cogs) / (assets + 0.0001))", "gross profit",
        "Gross profitability (Novy-Marx).", "fund_quality")
    add("-1 * ts_rank(debt / (assets + 0.0001), 500)", "leverage tsrank",
        "Low leverage anomaly.", "fund_quality")
    add("zscore(cashflow_op / (debt + 0.0001))", "cfo/debt",
        "Cash-flow debt coverage.", "fund_quality")
    add("rank(ebit / (assets + 0.0001))", "ROA rank", "Return on assets.", "fund_quality")
    add("-1 * rank(capex / (assets + 0.0001))", "capex/assets",
        "Investment discipline (asset growth proxy).", "fund_invest")
    add("zscore(current_ratio)", "current ratio", "Liquidity (current ratio).", "fund_quality")
    add("rank(bookvalue_ps / (close + 0.0001))", "book/price",
        "Value: book-to-price.", "fund_value")
    add("-1 * ts_zscore(ebit / (ebitda + 0.0001), 63)", "ebit/ebitda z",
        "Earnings quality z-score.", "fund_quality")
    add("rank(ebitda / (assets + 0.0001))", "ebitda/assets rank",
        "EBITDA profitability.", "fund_quality")
    add("rank(cashflow_op / (assets + 0.0001))", "cfo/assets",
        "Cash-flow profitability.", "fund_quality")
    add("-1 * rank((debt - cash_st) / (assets + 0.0001))", "net debt/assets",
        "Net leverage (debt minus cash).", "fund_quality")
    add("rank(bookvalue_ps / (close + 0.0001)) * rank(ebit / (assets + 0.0001))", "value x quality",
        "Cheap AND profitable (value x quality interaction).", "fund_value")
    # proven simple price/volume (high decay + market neut + low trunc)
    add("-1 * ts_delta(close, 5)", "jglazar -delta5",
        "5d reversal (proven 1.25/1.10 at decay20/MARKET/0.01).", "pv_revert")
    add("(high + low) / 2 - close", "jglazar mid-close",
        "Midprice vs close (proven 1.80/1.03 at decay10/MARKET).", "pv_revert")

    # ===================================================================
    # HIGH-YIELD FIRST: structures with high returns -> can reach fitness>=1.0.
    # fitness = sharpe*sqrt(returns/turnover); low-return signals never clear.
    # These mean-reversion / signed-power structures carry real return.
    # ===================================================================
    # mean-reversion of price vs its moving average (the #32 family) ---------
    for w in (5, 7, 10, 15, 20, 30):
        add(f"scale((ts_sum(close, {w}) / {w}) - close)", f"mr-ma w{w}",
            f"Mean reversion: {w}d MA minus close.", "mean_rev")
        add(f"scale((ts_sum(close, {w}) / {w}) - close) "
            f"+ 20 * scale(ts_corr(vwap, ts_delay(close, 5), 230))", f"mr-ma+leadlag w{w}",
            f"{w}d mean reversion + long-horizon vwap/price lead-lag (#32 family).", "mean_rev")
    add("scale((ts_sum(vwap, 10) / 10) - vwap)", "mr-vwap w10",
        "VWAP mean reversion.", "mean_rev")
    # signed-power reversal x volume (high-return team structure, varied) -----
    for d in (3, 5, 7, 10):
        add(f"signed_power(rank(-1 * ts_delta(close, {d})) * rank(volume / adv20), 0.0027)",
            f"sp delta{d} x liq", f"{d}d price reversal x liquidity, compressed.", "sp_rev")
        add(f"signed_power(rank(-1 * ts_sum(returns, {d})) * rank(ts_rank(volume, 40)), 0.0027)",
            f"sp ret{d} x vol", f"{d}d return reversal x sustained volume, compressed.", "sp_rev")
    add("signed_power(rank(-1 * ts_zscore(returns, 20)) * rank(volume / adv20), 0.0027)",
        "sp zret20 x liq", "20d return z-score reversal x liquidity, compressed.", "sp_rev")
    # intraday structure (high-return) --------------------------------------
    add("(-1 * ((low - close) * power(open, 5))) / ((low - high) * power(close, 5))",
        "intraday #54", "Nonlinear intraday close position (#54).", "intraday")
    add("rank((close - open) / ((high - low) + 0.001))", "intraday #101",
        "Intraday body vs range (#101).", "intraday")
    add("ts_rank(volume, 32) * (1 - ts_rank((close + high) - low, 16)) * (1 - ts_rank(returns, 32))",
        "comp35 w32", "Sustained volume + low range + low return (#35).", "pv_mom")
    add("ts_rank(volume, 20) * (1 - ts_rank((close + high) - low, 10)) * (1 - ts_rank(returns, 20))",
        "comp35 w20", "Faster #35 composite.", "pv_mom")
    # longer-horizon momentum x liquidity (orthogonal to short reversal) -----
    for d in (60, 120, 250):
        add(f"signed_power(rank(ts_delta(close, {d}) / (ts_delay(close, {d}) + 0.0001)) "
            f"* rank(volume / adv20), 0.0027)", f"sp mom{d} x liq",
            f"{d}d momentum x liquidity, compressed.", "momentum")

    # MORE high-return variants (so the pool doesn't run out) -----------------
    # #32 lead-lag mean reversion family (the proven fitness>=1.0 structure)
    for w in (5, 7, 10, 15, 20):
        for lag in (5, 10):
            for D in (120, 230):
                add(f"scale((ts_sum(close, {w}) / {w}) - close) "
                    f"+ 20 * scale(ts_corr(vwap, ts_delay(close, {lag}), {D}))",
                    f"mr-ll w{w} l{lag} D{D}",
                    f"{w}d mean reversion + vwap/price lead-lag (l{lag},{D}).", "mean_rev")
    # reversal x volume, Kakushadze/team structure, varied measures
    for d in (2, 4, 6, 10):
        add(f"signed_power(rank(-1 * (close - ts_delay(close, {d}))) * rank(ts_rank(volume, 60)), 0.0027)",
            f"sp px-rev{d} x vol60", f"{d}d price reversal x sustained volume.", "sp_rev")
        add(f"signed_power(rank(-1 * ts_zscore(close - vwap, {d*5})) * rank(volume / adv20), 0.0027)",
            f"sp vwapdev{d*5} x liq", f"{d*5}d close-vwap deviation reversal x liquidity.", "sp_rev")
    # intraday / range structures (Kakushadze 101) ---------------------------
    add("rank(-1 * (1 - (open / close)))", "k33 open/close", "Open/close intraday (#33).", "intraday")
    add("(-1 * rank(ts_rank(close, 10))) * rank(close / open)", "k38 rev x intraday",
        "10d reversal x close/open (#38).", "intraday")
    add("rank((1 - rank(ts_std_dev(returns, 2) / (ts_std_dev(returns, 5) + 0.0001))) "
        "+ (1 - rank(ts_delta(close, 1))))", "k34 volratio+rev",
        "Vol-ratio + 1d reversal (#34).", "intraday")
    add("sign(ts_delta(volume, 1)) * (-1 * ts_delta(close, 1))", "k12 volsign x rev",
        "Volume-change sign x 1d reversal (#12).", "intraday")
    add("-1 * sign((close - ts_delay(close, 7)) + ts_delta(close, 7)) * (1 + rank(1 + ts_sum(returns, 250)))",
        "k19 trend x annual", "7d trend sign x annual return (#19).", "momentum")
    add("rank(ts_corr(ts_delay(open - close, 1), close, 200)) + rank(open - close)",
        "k37 intraday-corr", "Lagged intraday/close correlation + body (#37).", "intraday")
    # scaled reversal of cumulative return ----------------------------------
    for d in (5, 10, 21):
        add(f"signed_power(rank(-1 * ts_sum(returns, {d})) * rank(volume / adv20), 0.0027)",
            f"sp cumret{d} x liq", f"{d}d cumulative-return reversal x liquidity.", "sp_rev")

    # price/volume correlation & covariance (the live winning vein) ----------
    for d in (5, 10, 20):
        add(f"rank(-1 * ts_corr(open, volume, {d}))", f"corr open/vol d{d}",
            "Open-volume divergence reversal.", "pv_corr")
        add(f"rank(-1 * ts_corr(close, volume, {d}))", f"corr close/vol d{d}",
            "Close-volume divergence reversal.", "pv_corr")
        add(f"rank(-1 * ts_corr(vwap, volume, {d}))", f"corr vwap/vol d{d}",
            "VWAP-volume divergence reversal.", "pv_corr")
    for d in (5, 10):
        add(f"rank(-1 * ts_corr(high, rank(volume), {d}))", f"corr high/rkvol d{d}",
            "High vs ranked-volume divergence.", "pv_corr")
        add(f"rank(-1 * ts_corr(low, rank(volume), {d}))", f"corr low/rkvol d{d}",
            "Low vs ranked-volume divergence.", "pv_corr")
        add(f"rank(-1 * ts_corr((high + low) / 2, volume, {d}))", f"corr mid/vol d{d}",
            "Midprice-volume divergence.", "pv_corr")
        add(f"rank(-1 * ts_covariance(rank(close), rank(volume), {d}))", f"cov close/vol d{d}",
            "Close-volume covariance reversal.", "pv_corr")
        add(f"rank(-1 * ts_covariance(rank(high), rank(volume), {d}))", f"cov high/vol d{d}",
            "High-volume covariance reversal.", "pv_corr")
        add(f"rank(-1 * ts_corr(high - low, volume, {d}))", f"corr range/vol d{d}",
            "Range-volume divergence.", "pv_corr")

    # volatility-gated correlation (#40 family) ------------------------------
    for d in (10, 20):
        add(f"(-1 * rank(ts_std_dev(high, {d}))) * ts_corr(high, volume, {d})",
            f"volgate high/vol d{d}", "Low-vol x high-volume corr.", "pv_vol")
        add(f"(-1 * rank(ts_std_dev(close, {d}))) * ts_corr(close, volume, {d})",
            f"volgate close/vol d{d}", "Low-vol x close-volume corr.", "pv_vol")

    # low-volatility anomaly & liquidity -------------------------------------
    for d in (20, 60, 120):
        add(f"rank(-1 * ts_std_dev(returns, {d}))", f"lowvol d{d}",
            "Low realized-volatility anomaly.", "vol_factor")
    add("rank(ts_mean(abs(returns) / (volume + 1), 20))", "amihud d20",
        "Amihud illiquidity premium.", "liq_factor")
    add("rank(ts_mean(abs(returns) / (volume + 1), 60))", "amihud d60",
        "Amihud illiquidity premium (slow).", "liq_factor")

    # longer-horizon momentum (orthogonal to SHORT reversal) -----------------
    for d in (60, 120, 250):
        add(f"rank(ts_delta(close, {d}) / (ts_delay(close, {d}) + 0.0001))", f"mom d{d}",
            "Price momentum (months) — orthogonal to short reversal.", "momentum")
    add("rank(ts_delta(ts_mean(close, 20), 60))", "mom of MA",
        "Momentum of the 20d moving average.", "momentum")

    # #35 composite (volume + range + low return) ----------------------------
    for w in (20, 32):
        add(f"ts_rank(volume, {w}) * (1 - ts_rank((close + high) - low, {w//2})) "
            f"* (1 - ts_rank(returns, {w}))", f"comp35 w{w}",
            "Sustained volume + low range + low return.", "pv_mom")

    # liquidity-trend vs volume-trend divergence -----------------------------
    add("rank(ts_corr(close, adv20, 10)) - rank(ts_corr(close, volume, 10))",
        "trend-div", "Price-vs-dollar-liquidity minus price-vs-raw-volume trend.", "pv_corr")
    add("rank(ts_corr(vwap, adv20, 10)) - rank(ts_corr(vwap, volume, 10))",
        "trend-div vwap", "VWAP trend divergence (liquidity vs raw volume).", "pv_corr")

    # intraday price-structure (#41, #54) ------------------------------------
    add("rank(sqrt(high * low) - vwap)", "geo-mid vs vwap",
        "Geometric mid vs VWAP intraday pressure.", "pv_price")
    add("(-1 * ((low - close) * power(open, 5))) / ((low - high) * power(close, 5))",
        "intraday nonlinear #54", "Nonlinear intraday close position.", "pv_price")

    # ts_zscore of price/volume relationships --------------------------------
    for d in (20, 40):
        add(f"rank(-1 * ts_zscore(ts_corr(close, volume, 5), {d}))", f"zcorr close/vol d{d}",
            "Z-scored close-volume correlation reversal.", "pv_corr")

    # compressed variants (team's signed_power trick) on top bases -----------
    add("signed_power(rank(-1 * ts_corr(open, volume, 10)) * rank(volume / adv20), 0.0027)",
        "compress open/vol", "Open-volume divergence x liquidity, sign-compressed.", "pv_corr")
    add("signed_power(rank(-1 * ts_corr(high, rank(volume), 5)) * rank(ts_rank(volume, 60)), 0.0027)",
        "compress high/vol", "High-volume divergence x sustained volume, compressed.", "pv_corr")

    # include the curated literature + round-2 library too -------------------
    for a in LIT.ALPHAS + REF.ROUND2:
        add(a["expression"], a.get("source", "lib"), a.get("thesis", ""), a.get("category", "lib"))

    # Re-prioritize by what EMPIRICALLY clears the bar on THIS account:
    # high-return mean-reversion / reversal structures first (the #32 family hit
    # fitness 1.5); fundamentals LAST (they posted Sharpe <0.5 here — jglazar's
    # results did not transfer to this account/period). See ALPHA_PLAYBOOK.md.
    # mean-reversion is CORRELATION-CAPPED (every variant ~0.98 corr vs the live
    # #32 KPLYaLAk → SELF_CORRELATION FAIL), so deprioritize it; lead with
    # DECORRELATED high-Sharpe structures (#35/#43 composites, momentum, intraday)
    # that have a chance of being both submittable AND <0.7 correlated. [SIM 2026-06-06]
    PRIORITY = {
        "pv_mom": 0, "momentum": 1, "intraday": 1, "sp_rev": 2, "pv_price": 2,
        "pv_corr": 3, "pv_vol": 3, "vol_factor": 4, "liq_factor": 4, "pv_neut": 4,
        "pv_blend": 4, "lib": 4,
        "mean_rev": 6, "pv_revert": 6,
        "fund_value": 9, "fund_quality": 10, "fund_invest": 10,
    }
    pool.sort(key=lambda c: PRIORITY.get(c["category"], 7))
    return pool


def seconds_until(hhmm: str) -> float:
    hh, mm = (int(x) for x in hhmm.split(":"))
    now = datetime.now()
    t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if t <= now:
        t += timedelta(days=1)
    return (t - now).total_seconds()


def account_submitted_count(client: BrainClient) -> int:
    from brain_client import API
    try:
        r = client.s.get(f"{API}/users/self/alphas?status=ACTIVE&limit=100")
        if r.status_code == 200:
            d = r.json()
            return d.get("count", len(d.get("results", [])))
    except Exception:
        pass
    return ledger.submitted_count()


import re
from concurrent.futures import ThreadPoolExecutor, as_completed


# Broad candidate spaces — each region/universe/delay is its own correlation pool.
CANDIDATE_SPACES = [
    ("USA", "TOP3000", 1), ("USA", "TOP1000", 1), ("USA", "TOP500", 1),
    ("USA", "TOP3000", 0), ("USA", "TOP1000", 0), ("USA", "TOP200", 1),
    ("GLB", "TOP3000", 1), ("GLB", "MINVOL1M", 1), ("GLB", "TOP1200", 1),
    ("EUR", "TOP2500", 1), ("EUR", "TOP1200", 1), ("EUR", "TOP800", 1),
    ("ASI", "MINVOL1M", 1), ("ASI", "TOP1500", 1), ("ASI", "TOP2500", 1),
    ("CHN", "TOP2000U", 1), ("JPN", "TOP1600", 1), ("JPN", "TOP1200", 1),
    ("HKG", "TOP800", 1), ("KOR", "TOP600", 1), ("TWN", "TOP500", 1), ("AMR", "TOP600", 1),
]


def load_spaces(client) -> list[tuple[str, str, int]]:
    """Discover which region/universe/delay spaces this account can actually
    simulate, by running ONE trivial sim in each (sequential, so we don't trip the
    concurrency cap). Cached to spaces.json so re-runs skip re-validation."""
    import json, os
    if os.path.exists("spaces.json"):
        try:
            sp = [tuple(x) for x in json.load(open("spaces.json"))]
            if sp:
                log.info("Loaded %d validated spaces from spaces.json", len(sp))
                return sp
        except Exception:
            pass
    valid = []
    for reg, uni, dl in CANDIDATE_SPACES:
        s = SimSettings(region=reg, universe=uni, delay=dl,
                        decay=0, neutralization="INDUSTRY", truncation=0.08)
        res = client.simulate("rank(close)", s, timeout=300)
        if res.status == "COMPLETE":
            valid.append((reg, uni, dl))
            log.info("space OK: %s/%s/d%d", reg, uni, dl)
        else:
            log.info("space SKIP: %s/%s/d%d (%s)", reg, uni, dl, str(res.error)[:60])
        time.sleep(2)
    if not valid:
        valid = [("USA", "TOP3000", 1), ("USA", "TOP1000", 1), ("USA", "TOP500", 1)]
    json.dump(valid, open("spaces.json", "w"))
    log.info("Validated %d spaces -> spaces.json", len(valid))
    return valid


def _run_and_submit(client, items, cand, space, q, args, done):
    """Simulate a list of (expression, SimSettings); log all; submit+name the best
    qualifier (Sharpe>=1.25, fitness>=1.0, turnover<=0.7, passes BRAIN). Returns
    (alpha_id_or_None, best_completed_result)."""
    reg, uni, dl = space
    items = [(e, s) for (e, s) in items
             if (e, reg, uni, dl, s.decay, s.neutralization, s.truncation) not in done]
    if not items:
        return None, None
    results = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool_ex:
        futs = {pool_ex.submit(client.simulate, e, s): e for (e, s) in items}
        for fut in as_completed(futs):
            results.append(fut.result())

    rows = []
    for res in results:
        rows.append({
            "expression": res.expression, "alpha_id": res.alpha_id, "status": res.status,
            "error": res.error, "sharpe": res.sharpe, "fitness": res.fitness,
            "turnover": res.turnover, "drawdown": res.metrics.get("drawdown"),
            "returns": res.metrics.get("returns"), "margin": res.metrics.get("margin"),
            "grade": res.grade, "failing_checks": res.failing_checks(),
            "region": reg, "universe": uni, "delay": dl,
            "settings": {"decay": res.settings.decay, "neutralization": res.settings.neutralization,
                         "truncation": res.settings.truncation},
            "submitted": False, "source": cand["source"],
            "thesis": cand["thesis"], "category": cand["category"],
        })
        done.add((res.expression, reg, uni, dl, res.settings.decay,
                  res.settings.neutralization, res.settings.truncation))
    ledger.append(rows)

    ok = sorted((r for r in results if r.status == "COMPLETE"), key=score, reverse=True)
    best = ok[0] if ok else None
    for res in ok:
        if not q.meets_metrics(res) or (res.turnover or 1.0) > 0.7:
            continue
        if try_submit(client, res, q):
            slug = re.sub(r"[^a-zA-Z0-9]+", "_", cand["source"]).strip("_")
            name = f"{reg}{uni}-{cand['category']}-{slug}"[:90]
            client.set_name(res.alpha_id, name)
            ledger.record_submitted([{
                "expression": res.expression, "alpha_id": res.alpha_id, "submitted": True,
                "sharpe": res.sharpe, "fitness": res.fitness, "turnover": res.turnover,
                "drawdown": res.metrics.get("drawdown"), "grade": res.grade,
                "region": reg, "universe": uni, "delay": dl,
                "settings": {"decay": res.settings.decay,
                             "neutralization": res.settings.neutralization,
                             "truncation": res.settings.truncation},
                "source": cand["source"], "name": name,
            }])
            log.info("   ✅ SUBMITTED %s in %s/%s/d%d | %s | fit=%.2f sh=%.2f",
                     res.alpha_id, reg, uni, dl, name, res.fitness or 0, res.sharpe or 0)
            return res.alpha_id, best
    return None, best


def _ledger_best(expr):
    """Best completed prior result for an expression (so refinement can re-trigger
    after a restart even when the main grid is already done)."""
    from types import SimpleNamespace
    best = None
    for r in ledger.load():
        if r.get("expression") != expr or r.get("status") != "COMPLETE":
            continue
        if r.get("fitness") is None:
            continue
        if best is None or (r.get("fitness") or -9) > (best.fitness or -9):
            best = SimpleNamespace(status="COMPLETE", sharpe=r.get("sharpe"),
                                   fitness=r.get("fitness"), turnover=r.get("turnover"))
    return best


def _is_close(r) -> bool:
    """A near-miss worth refining: strong Sharpe but blocked by turnover/fitness."""
    if r is None or r.status != "COMPLETE":
        return False
    sh, fi, to = (r.sharpe or 0), (r.fitness or 0), (r.turnover or 9)
    # refine aggressively: strong Sharpe but blocked by fitness/turnover
    return (sh >= 1.0 and fi >= 0.45 and fi < 1.0) or (sh >= 1.25 and to > 0.7)


# The live reversal signal (#32 core) to neutralize AGAINST for decorrelation.
LIVE_RISK = "scale((ts_sum(close, 7) / 7) - close)"


def _refinements(expr, base):
    """~16 targeted variations to (a) raise FITNESS and (b) lower CORRELATION:
    - hump(): cut turnover hard w/o killing signal -> fitness up (best lever)
    - vector_neut(expr, LIVE_RISK): make residual orthogonal to the live #32 ->
      passes SELF_CORRELATION while keeping own fitness (the 'neutralize the risk
      factor so the residual clears' method)
    - raise decay, vary neutralization, transform wraps (z-score/rank/winsorize)."""
    items = []
    # FITNESS via LOW TRUNCATION (concentration -> returns up -> fitness up) at the
    # SUBINDUSTRY/decay-10 sweet spot. [SIM: hump CRASHED Sharpe here, so dropped it.]
    for (d, n, t) in [(10, "SUBINDUSTRY", 0.005), (8, "SUBINDUSTRY", 0.005),
                      (10, "SUBINDUSTRY", 0.003), (6, "SUBINDUSTRY", 0.005),
                      (10, "MARKET", 0.005)]:
        items.append((expr, replace(base, decay=d, neutralization=n, truncation=t)))
    # FITNESS via fine decay at trunc 0.01
    for (d, n, t) in [(8, "SUBINDUSTRY", 0.01), (12, "SUBINDUSTRY", 0.01),
                      (10, "INDUSTRY", 0.01), (14, "MARKET", 0.01)]:
        items.append((expr, replace(base, decay=d, neutralization=n, truncation=t)))
    # CORRELATION: orthogonalize against the live #32 reversal (residual signal)
    items.append((f"vector_neut({expr}, {LIVE_RISK})", replace(base, decay=6, neutralization="SUBINDUSTRY", truncation=0.01)))
    items.append((f"vector_neut({expr}, {LIVE_RISK})", replace(base, decay=0, neutralization="MARKET", truncation=0.01)))
    # transform wraps (gentle)
    items += [
        (f"zscore({expr})", replace(base, decay=8, neutralization="SUBINDUSTRY", truncation=0.005)),
        (f"signed_power({expr}, 0.5)", replace(base, decay=8, neutralization="SUBINDUSTRY", truncation=0.01)),
    ]
    return items


def process_base(client, cand, space, grid, q, args, done, deadline) -> str | None:
    """Sweep one base across the grid; if it lands CLOSE, run a ~13-sim refinement
    battery (decay/neutralization/transform) to nudge it over — then move on."""
    reg, uni, dl = space
    expr = cand["expression"]
    base = SimSettings(region=reg, universe=uni, delay=dl)

    items = [(expr, replace(base, decay=d, neutralization=n, truncation=t)) for (d, n, t) in grid]
    aid, best = _run_and_submit(client, items, cand, space, q, args, done)
    if aid:
        return aid
    if best is None:                      # main grid already swept -> use ledger
        best = _ledger_best(expr)

    # Close but not submittable -> refine (the user's nudge-it-over methods).
    if _is_close(best) and time.monotonic() < deadline:
        log.info("   ~close (sh=%.2f fit=%.2f turn=%.2f) -> refining %s",
                 best.sharpe or 0, best.fitness or 0, best.turnover or 0, cand["source"])
        aid, _ = _run_and_submit(client, _refinements(expr, base), cand, space, q, args, done)
        if aid:
            return aid
    return None


def _row(res, cand, space):
    reg, uni, dl = space
    return {
        "expression": res.expression, "alpha_id": res.alpha_id, "status": res.status,
        "error": res.error, "sharpe": res.sharpe, "fitness": res.fitness,
        "turnover": res.turnover, "drawdown": res.metrics.get("drawdown"),
        "returns": res.metrics.get("returns"), "margin": res.metrics.get("margin"),
        "grade": res.grade, "failing_checks": res.failing_checks(),
        "region": reg, "universe": uni, "delay": dl,
        "settings": {"decay": res.settings.decay, "neutralization": res.settings.neutralization,
                     "truncation": res.settings.truncation},
        "submitted": False, "source": cand["source"],
        "thesis": cand["thesis"], "category": cand["category"],
    }


def _submit_result(client, res, cand, space, q):
    """Gate + submit + name a single result. Returns alpha_id on success."""
    if res.status != "COMPLETE" or not q.meets_metrics(res) or (res.turnover or 9) > 0.7:
        return None
    if not try_submit(client, res, q):
        return None
    reg, uni, dl = space
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", cand["source"]).strip("_")
    name = f"{reg}{uni}-{cand['category']}-{slug}"[:90]
    client.set_name(res.alpha_id, name)
    ledger.record_submitted([{
        "expression": res.expression, "alpha_id": res.alpha_id, "submitted": True,
        "sharpe": res.sharpe, "fitness": res.fitness, "turnover": res.turnover,
        "drawdown": res.metrics.get("drawdown"), "grade": res.grade,
        "region": reg, "universe": uni, "delay": dl,
        "settings": {"decay": res.settings.decay, "neutralization": res.settings.neutralization,
                     "truncation": res.settings.truncation},
        "source": cand["source"], "name": name,
    }])
    return res.alpha_id


def main() -> None:
    """STREAMING model: a pool of `--workers` (=account concurrent cap, ~3) runs
    DIFFERENT alphas at the same time from a continuous queue; each result is logged
    and judged as it arrives (no batch barrier), and a close alpha's refinement
    variations are enqueued dynamically. Submits + names qualifiers immediately."""
    import threading
    from concurrent.futures import wait, FIRST_COMPLETED

    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=50)
    ap.add_argument("--until", default="08:00")
    ap.add_argument("--workers", type=int, default=3)   # account concurrent cap ~3
    args = ap.parse_args()

    q = Quality(min_sharpe=1.25, min_fitness=1.0, max_drawdown=1.0, min_grade="AVERAGE")
    deadline = time.monotonic() + seconds_until(args.until)
    client = BrainClient.login()
    pool = build_pool()
    spaces = load_spaces(client)
    grid = [(0, "MARKET", 0.01), (10, "MARKET", 0.01), (20, "MARKET", 0.01),
            (0, "SUBINDUSTRY", 0.01), (10, "SUBINDUSTRY", 0.01),
            (0, "INDUSTRY", 0.01), (8, "INDUSTRY", 0.05), (0, "NONE", 0.05)]
    log.info("STREAMING: %d bases x %d spaces, cap=%d. Target %d by %s.",
             len(pool), len(spaces), args.workers, args.target, args.until)

    done = set()
    for r in ledger.load():
        s = r.get("settings") or {}
        done.add((r.get("expression"), r.get("region", "USA"), r.get("universe", "TOP3000"),
                  r.get("delay", 1), s.get("decay"), s.get("neutralization"), s.get("truncation")))

    submitted = account_submitted_count(client)
    log.info("Starting from %d live alphas.", submitted)

    ex = ThreadPoolExecutor(max_workers=args.workers)
    groups, fut2g, pending = {}, {}, set()
    gseq = [0]

    def enqueue(cand, space, items, refine):
        reg, uni, dl = space
        fresh = [(e, s) for (e, s) in items
                 if (e, reg, uni, dl, s.decay, s.neutralization, s.truncation) not in done]
        if not fresh:
            return
        gseq[0] += 1
        gid = gseq[0]
        groups[gid] = {"cand": cand, "space": space, "exp": len(fresh), "res": [],
                       "refine": refine, "handled": False}
        for (e, s) in fresh:
            fut = ex.submit(client.simulate, e, s)
            fut2g[fut] = gid
            pending.add(fut)

    init = [(cand, sp) for cand in pool for sp in spaces]
    it = iter(init)

    def top_up():
        while len(pending) < args.workers * 4:
            try:
                cand, sp = next(it)
            except StopIteration:
                return
            b = SimSettings(region=sp[0], universe=sp[1], delay=sp[2])
            items = [(cand["expression"], replace(b, decay=d, neutralization=n, truncation=t))
                     for (d, n, t) in grid]
            enqueue(cand, sp, items, False)

    top_up()
    while pending and submitted < args.target and time.monotonic() < deadline:
        d_set, _ = wait(pending, timeout=60, return_when=FIRST_COMPLETED)
        for fut in d_set:
            pending.discard(fut)
            gid = fut2g.pop(fut, None)
            try:
                res = fut.result()
            except Exception as e:  # noqa: BLE001
                log.warning("sim error: %s", str(e)[:80]); continue
            g = groups[gid]
            reg, uni, dl = g["space"]
            ledger.append([_row(res, g["cand"], g["space"])])
            done.add((res.expression, reg, uni, dl, res.settings.decay,
                      res.settings.neutralization, res.settings.truncation))
            g["res"].append(res)
            if len(g["res"]) >= g["exp"] and not g["handled"]:
                g["handled"] = True
                ok = sorted((r for r in g["res"] if r.status == "COMPLETE"), key=score, reverse=True)
                got = None
                for r in ok:
                    aid = _submit_result(client, r, g["cand"], g["space"], q)
                    if aid:
                        submitted += 1; got = aid
                        log.info("   ✅ SUBMITTED %s (%d/%d) %s/%s/d%d | fit=%.2f sh=%.2f",
                                 aid, submitted, args.target, reg, uni, dl,
                                 r.fitness or 0, r.sharpe or 0)
                        break
                if not got and not g["refine"] and ok and _is_close(ok[0]):
                    b = SimSettings(region=reg, universe=uni, delay=dl)
                    log.info("   ~close [%s in %s/%s/d%d] sh=%.2f fit=%.2f -> refining",
                             g["cand"]["source"], reg, uni, dl,
                             ok[0].sharpe or 0, ok[0].fitness or 0)
                    enqueue(g["cand"], g["space"], _refinements(g["cand"]["expression"], b), True)
        top_up()
        log.info("pending=%d | submitted=%d/%d | %.0f min left",
                 len(pending), submitted, args.target, (deadline - time.monotonic()) / 60)

    log.info("STREAMING run done. Live alphas now: %d / %d.", submitted, args.target)


if __name__ == "__main__":
    main()
