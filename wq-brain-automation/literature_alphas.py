"""Sourced library of alphas from the academic / industry literature, translated
into WorldQuant BRAIN FASTEXPR using ONLY operators confirmed available on this
account (see operators.json). Each entry carries its source, economic thesis, and
category so the ledger can learn which kinds of ideas pay off.

Primary source — "101 Formulaic Alphas", Zura Kakushadze, 2016 (arXiv:1601.00991);
WorldQuant LLC. These are real production-style alphas; avg pairwise corr ~15.9%,
holding period 0.6-6.4 days. Translation map (paper -> FASTEXPR):
    delay->ts_delay, correlation->ts_corr, covariance->ts_covariance,
    delta->ts_delta, signedpower->signed_power, decay_linear->ts_decay_linear,
    indneutralize(x,IndClass.L)->group_neutralize(x,L), sum->ts_sum,
    stddev->ts_std_dev, product->ts_product, x^y->power(x,y), x?y:z->if_else,
    sqrt(high*low) for (high*low)^0.5, adv{d} and cap are native fields.
    NOTE: ts_min / ts_max are NOT accessible on this tier, so every formula that
    used them is excluded here.

Secondary sources — classic factor anomalies expressible from this account's
fundamental6 / analyst4 fields:
    Gross Profitability  -> Novy-Marx (2013), "The Other Side of Value"
    Accruals             -> Sloan (1996), "Do Stock Prices Fully Reflect ..."
    Asset Growth         -> Cooper, Gulen & Schill (2008)
    Quality-minus-Junk   -> Asness, Frazzini & Pedersen (2019, AQR)

`TEAM_SUBMITTED` lists the 19 alphas teammates have already submitted, so we can
steer away from correlated ideas (mostly short-term reversal x volume, intraday
position, and money-flow ((close-low)-(high-close))/(high-low)*volume).
"""

from __future__ import annotations

# Each: (id, expression, source, thesis, category)
ALPHAS: list[dict] = []


def _a(id, expr, source, thesis, category):
    ALPHAS.append({"id": id, "expression": " ".join(expr.split()),
                   "source": source, "thesis": thesis, "category": category})


# ---- Alpha101: price/volume correlation & covariance structures --------------
# (Distinct from the team's reversal/money-flow alphas.)
_a("A101_6", "-1 * ts_corr(open, volume, 10)",
   "Kakushadze101 #6", "Open-volume divergence: stocks where opening price and volume decouple revert.", "pv_corr")
_a("A101_3", "-1 * ts_corr(rank(open), rank(volume), 10)",
   "Kakushadze101 #3", "Rank open vs rank volume correlation, cross-sectionally robust.", "pv_corr")
_a("A101_13", "-1 * rank(ts_covariance(rank(close), rank(volume), 5))",
   "Kakushadze101 #13", "Price/volume co-movement reversal.", "pv_corr")
_a("A101_16", "-1 * rank(ts_covariance(rank(high), rank(volume), 5))",
   "Kakushadze101 #16", "High/volume co-movement reversal.", "pv_corr")
_a("A101_14", "(-1 * rank(ts_delta(returns, 3))) * ts_corr(open, volume, 10)",
   "Kakushadze101 #14", "Return acceleration gated by open-volume correlation.", "pv_corr")
_a("A101_22", "-1 * (ts_delta(ts_corr(high, volume, 5), 5) * rank(ts_std_dev(close, 20)))",
   "Kakushadze101 #22", "Change in high-volume correlation scaled by price volatility.", "pv_vol")
_a("A101_40", "(-1 * rank(ts_std_dev(high, 10))) * ts_corr(high, volume, 10)",
   "Kakushadze101 #40", "Low-volatility names with positive high-volume correlation.", "pv_vol")
_a("A101_44", "-1 * ts_corr(high, rank(volume), 5)",
   "Kakushadze101 #44", "High price vs ranked volume correlation reversal.", "pv_corr")
_a("A101_45",
   "-1 * (rank(ts_sum(ts_delay(close, 5), 20) / 20) * ts_corr(close, volume, 2) "
   "* rank(ts_corr(ts_sum(close, 5), ts_sum(close, 20), 2)))",
   "Kakushadze101 #45", "Lagged trend x price-volume x trend-consistency.", "pv_corr")
_a("A101_43", "ts_rank(volume / adv20, 20) * ts_rank(-1 * ts_delta(close, 7), 8)",
   "Kakushadze101 #43", "Short reversal confirmed by relative volume spike.", "pv_mom")
_a("A101_28", "scale((ts_corr(adv20, low, 5) + ((high + low) / 2)) - close)",
   "Kakushadze101 #28", "Close vs midprice + liquidity-low correlation (mean reversion).", "pv_revert")
_a("A101_32",
   "scale((ts_sum(close, 7) / 7) - close) + 20 * scale(ts_corr(vwap, ts_delay(close, 5), 230))",
   "Kakushadze101 #32", "Short mean-reversion plus long-horizon vwap/price lead-lag.", "pv_revert")
_a("A101_35",
   "ts_rank(volume, 32) * (1 - ts_rank((close + high) - low, 16)) * (1 - ts_rank(returns, 32))",
   "Kakushadze101 #35", "High volume, low recent range and low recent returns.", "pv_mom")
_a("A101_41", "sqrt(high * low) - vwap",
   "Kakushadze101 #41", "Geometric mid vs vwap: intraday pressure.", "pv_price")
_a("A101_54",
   "(-1 * ((low - close) * power(open, 5))) / ((low - high) * power(close, 5))",
   "Kakushadze101 #54", "Nonlinear intraday close position within range.", "pv_price")
_a("A101_74",
   "(rank(ts_corr(close, ts_sum(adv20, 37), 15)) < "
   "rank(ts_corr(rank((high * 0.0262) + (vwap * 0.9738)), rank(volume), 11))) * -1",
   "Kakushadze101 #74", "Liquidity-trend vs high/vwap-volume correlation crossover.", "pv_corr")
_a("A101_75",
   "rank(ts_corr(vwap, volume, 4)) < rank(ts_corr(rank(low), rank(adv20), 12))",
   "Kakushadze101 #75", "vwap-volume vs low-liquidity correlation ranking.", "pv_corr")
_a("A101_78",
   "power(rank(ts_corr(ts_sum((low * 0.3522) + (vwap * 0.6478), 20), ts_sum(adv20, 20), 7)), "
   "rank(ts_corr(rank(vwap), rank(volume), 6)))",
   "Kakushadze101 #78", "Low/vwap-liquidity correlation raised to vwap-volume rank correlation.", "pv_corr")
_a("A101_83",
   "(rank(ts_delay((high - low) / (ts_sum(close, 5) / 5), 2)) * rank(rank(volume))) "
   "/ (((high - low) / (ts_sum(close, 5) / 5)) / (vwap - close))",
   "Kakushadze101 #83", "Relative range x volume vs vwap-close spread.", "pv_price")
_a("A101_85",
   "power(rank(ts_corr((high * 0.8767) + (close * 0.1233), adv20, 9)), "
   "rank(ts_corr(ts_rank((high + low) / 2, 3), ts_rank(volume, 10), 7)))",
   "Kakushadze101 #85", "High/close-liquidity correlation x mid-volume rank correlation.", "pv_corr")
_a("A101_88",
   "min(rank(ts_decay_linear((rank(open) + rank(low)) - (rank(high) + rank(close)), 8)), "
   "ts_rank(ts_decay_linear(ts_corr(ts_rank(close, 8), ts_rank(adv20, 20), 8), 6), 3))",
   "Kakushadze101 #88", "Decayed intraday position vs decayed close-liquidity correlation.", "pv_mom")
_a("A101_99",
   "(rank(ts_corr(ts_sum((high + low) / 2, 19), ts_sum(adv20, 19), 8)) < "
   "rank(ts_corr(low, volume, 6))) * -1",
   "Kakushadze101 #99", "Mid-liquidity vs low-volume correlation crossover.", "pv_corr")
_a("A101_58",
   "-1 * ts_rank(ts_decay_linear(ts_corr(group_neutralize(vwap, sector), volume, 4), 8), 6)",
   "Kakushadze101 #58", "Sector-neutral vwap vs volume correlation, decayed (industry-neutral).", "pv_neut")
_a("A101_59",
   "-1 * ts_rank(ts_decay_linear(ts_corr(group_neutralize(vwap, industry), volume, 4), 16), 8)",
   "Kakushadze101 #59", "Industry-neutral vwap vs volume correlation, decayed.", "pv_neut")
_a("A101_36",
   "(2.21 * rank(ts_corr((close - open), ts_delay(volume, 1), 15))) "
   "+ (0.7 * rank(open - close)) "
   "+ (0.73 * rank(ts_rank(ts_delay(-1 * returns, 6), 5))) "
   "+ rank(abs(ts_corr(vwap, adv20, 6))) "
   "+ (0.6 * rank(((ts_sum(close, 200) / 200) - open) * (close - open)))",
   "Kakushadze101 #36", "Five-factor blend: intraday/volume corr, reversal, vwap-liquidity, long trend.", "pv_blend")

# ---- Classic factor anomalies (fundamentals) --------------------------------
_a("FF_GROSSPROFIT",
   "group_zscore((actual_sales_value_annual - cogs) / (assets + 0.0001), industry)",
   "Novy-Marx 2013", "Gross profitability (revenue - COGS)/assets predicts returns better than earnings.", "fund_quality")
_a("FF_ACCRUALS",
   "-1 * group_zscore((ebit - cashflow_op) / (assets + 0.0001), industry)",
   "Sloan 1996", "Low accruals (earnings backed by cash) outperform; short high-accrual names.", "fund_quality")
_a("FF_ASSETGROWTH",
   "-1 * group_zscore(ts_delta(assets, 250) / (ts_delay(assets, 250) + 0.0001), industry)",
   "Cooper-Gulen-Schill 2008", "Firms that grow assets aggressively subsequently underperform.", "fund_invest")
_a("FF_QMJ_LITE",
   "group_zscore(cashflow_op / (assets + 0.0001), industry) "
   "- 0.5 * group_zscore(debt / (assets + 0.0001), industry)",
   "Asness-Frazzini-Pedersen 2019", "Quality-minus-junk: profitable + safe (low leverage).", "fund_quality")
_a("FF_CAPEX_DISCIPLINE",
   "-1 * group_zscore(capex / (cashflow_op + 0.0001), industry)",
   "Titman-Wei-Xie 2004", "Capital-investment discipline: heavy capex relative to cash flow underperforms.", "fund_invest")


# 19 alphas teammates already submitted — steer away from correlated ideas.
TEAM_SUBMITTED: list[str] = [
    "rank(-ts_sum(returns, 3)) * rank(volume / ts_mean(volume, 20))",
    "rank(-ts_zscore(returns, 20) * ts_rank(volume, 8))",
    "rank((open - close) / close) * rank(volume / ts_mean(volume, 20))",
    "rank(-ts_zscore((close - vwap) / close, 20)) * rank(volume / ts_mean(volume, 60))",
    "rank(ts_zscore(((high - close) / (high - low)) * ((high - low) / close), 20))",
    "group_neutralize(-group_rank(ts_delta(close, 3) * ts_mean(volume, 10) / ts_std_dev(volume, 60), subindustry), subindustry)",
    "rank(sales / assets) * rank((open - close) / close)",
    "rank(-ts_zscore(ts_sum(returns, 5) / ts_sum(abs(returns), 5), 20)) * rank(volume / ts_mean(volume, 90))",
    "signed_power(rank(-ts_zscore((close - vwap) / close, 20)) * rank(volume / ts_mean(volume, 60)), 0.5)",
    "signed_power(rank((open - close) / close) * rank(volume / ts_mean(volume, 120)), 0.3)",
    "signed_power(rank(-ts_zscore(ts_sum((((close - low) - (high - close)) / (high - low)) * volume, 5), 80)) * rank((vwap - close) / close), 0.0001)",
    "rank(-ts_rank(ts_rank(close, 20), 252)) * rank(volume / ts_mean(volume, 60))",
    "signed_power(rank((open - close) / close) * rank(ts_rank(volume, 150)) * rank((high - close) / close), 0.0027)",
    "signed_power(rank(((open - close) + (high - close)) / vwap) * rank((ts_rank(volume, 220) + ts_rank(volume / ts_mean(volume, 60), 220)) / 2), 0.0027)",
    "signed_power(rank(((vwap - close) + (high - close)) / close) * rank((ts_rank(volume, 220) + ts_rank(volume / ts_mean(volume, 60), 220)) / 2), 0.0027)",
    "signed_power(rank(-ts_zscore(ts_delta(returns, 5), 30)) * rank((ts_rank(volume, 220) + ts_rank(volume / ts_mean(volume, 60), 220)) / 2), 0.0027)",
    "winsorize(-ts_regression(returns, group_mean(returns, 1, sector), 10, lag=0, rettype=0) * rank(-abs(volume / adv20 - 1)), std=4)",
]

META_BY_EXPR = {a["expression"]: a for a in ALPHAS}


def batch(categories: list[str] | None = None, exclude: set[str] | None = None) -> list[str]:
    """Return expressions, optionally filtered by category and excluding any
    already-tried expressions."""
    exclude = exclude or set()
    out = []
    for a in ALPHAS:
        if categories and a["category"] not in categories:
            continue
        if a["expression"] in exclude:
            continue
        out.append(a["expression"])
    return out


if __name__ == "__main__":
    import json, sys
    if len(sys.argv) > 1 and sys.argv[1] == "batch":
        json.dump({"expressions": batch()}, open("batch_lit1.json", "w"), indent=2)
        print(f"Wrote {len(ALPHAS)} alphas to batch_lit1.json")
    else:
        for a in ALPHAS:
            print(f"{a['id']:20} [{a['category']:12}] {a['expression']}")
