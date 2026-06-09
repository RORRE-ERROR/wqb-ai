"""Round-by-round refined candidates, derived from ledger experience.

Round 2 thesis (see memory/correlation-constraint): the account already holds
short-term reversal alphas, so SELF_CORRELATION kills reversal signals even when
their fitness is high. Build signals ORTHOGONAL to reversal (price/volume
correlation, volatility, liquidity, longer-horizon momentum) and lift fitness with
the team's proven `signed_power(., 0.0027)` compression instead of via reversal
return. Structure mimics the team's winners (signed_power of a rank-product) but
with orthogonal base signals.
"""

from __future__ import annotations

ROUND2: list[dict] = []


def _a(id, expr, source, thesis, category):
    ROUND2.append({"id": id, "expression": " ".join(expr.split()),
                   "source": source, "thesis": thesis, "category": category})


# --- price/volume correlation bases, compressed (orthogonal to reversal) -----
_a("R2_44c",
   "signed_power(rank(-1 * ts_corr(high, rank(volume), 5)) * rank(ts_std_dev(returns, 20)), 0.0027)",
   "refine #44+compress", "High/volume divergence x volatility, sign-compressed for fitness.", "pv_corr")
_a("R2_6c",
   "signed_power(rank(-1 * ts_corr(open, volume, 10)) * rank(volume / adv20), 0.0027)",
   "refine #6+compress", "Open/volume divergence x relative liquidity, compressed.", "pv_corr")
_a("R2_mid_c",
   "signed_power(rank(-1 * ts_corr((high + low) / 2, volume, 10)) * rank(ts_rank(volume, 60)), 0.0027)",
   "refine mid/vol+compress", "Midprice/volume divergence x sustained volume, compressed.", "pv_corr")
_a("R2_40c",
   "signed_power((-1 * rank(ts_std_dev(high, 10))) * ts_corr(high, volume, 10), 0.0027)",
   "refine #40+compress", "Low-vol x high/volume corr, compressed (best raw margin).", "pv_vol")
_a("R2_13c",
   "signed_power(rank(-1 * ts_covariance(rank(close), rank(volume), 5)) * rank(ts_rank(volume, 40)), 0.0027)",
   "refine #13+compress", "Close/volume covariance reversal x volume persistence, compressed.", "pv_corr")
_a("R2_low_c",
   "signed_power(rank(-1 * ts_corr(low, rank(volume), 5)) * rank(volume / adv20), 0.0027)",
   "refine low/vol+compress", "Low/volume divergence x liquidity, compressed.", "pv_corr")

# --- volatility / liquidity factors (orthogonal to reversal) -----------------
_a("R2_lowvol",
   "signed_power((-1 * rank(ts_std_dev(returns, 60))) * rank(volume / adv20), 0.0027)",
   "low-vol anomaly", "Low realized-volatility names x liquidity (low-vol anomaly), compressed.", "vol_factor")
_a("R2_amihud",
   "signed_power(rank(ts_mean(abs(returns) / (volume + 1), 20)) * rank(ts_std_dev(returns, 20)), 0.0027)",
   "Amihud 2002 illiquidity", "Illiquidity premium (|ret|/volume) x volatility, compressed.", "liq_factor")

# --- longer-horizon momentum (orthogonal to SHORT reversal) ------------------
_a("R2_mom6",
   "signed_power(rank(ts_delta(close, 120) / (ts_delay(close, 120) + 0.0001)) * rank(volume / adv20), 0.0027)",
   "Jegadeesh-Titman 1993", "6-month price momentum x liquidity (orthogonal to short reversal), compressed.", "momentum")
_a("R2_mom_resid",
   "signed_power(-1 * ts_rank(ts_decay_linear(ts_corr(group_neutralize(vwap, industry), volume, 6), 12), 6) "
   "* rank(ts_rank(volume, 60)), 0.0027)",
   "refine #59+compress", "Industry-neutral vwap/volume corr (decayed) x volume rank, compressed.", "pv_neut")

# --- #35 composite (volume + range + low-return), compressed -----------------
_a("R2_35c",
   "signed_power(rank(ts_rank(volume, 32)) * rank(1 - ts_rank((close + high) - low, 16)) "
   "* rank(1 - ts_rank(returns, 32)), 0.0027)",
   "refine #35+compress", "Sustained volume + compressed range + low 32d return, compressed.", "pv_mom")

META = {a["expression"]: a for a in ROUND2}


def write_batch(path: str = "batch_lit2.json") -> int:
    import json
    json.dump({"expressions": [a["expression"] for a in ROUND2]},
              open(path, "w"), indent=2)
    return len(ROUND2)


if __name__ == "__main__":
    n = write_batch()
    print(f"Wrote {n} round-2 candidates to batch_lit2.json")
