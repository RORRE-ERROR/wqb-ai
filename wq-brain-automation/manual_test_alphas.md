# 5 alphas to test manually (BRAIN web UI)

Region **USA** · Universe **TOP3000** · Delay **1** · Neutralization/decay/truncation per row.
All use the proven `signed_power(…, 0.0027)` compression (near-sign signal → low
turnover, high fitness) applied to the high/mid/low × volume correlation vein that
is working live on this account. Decorrelated from the team's 19 (corr-based, not
reversal/money-flow). If you simulate these, paste the metrics back and I'll log
them to the ledger.

| # | Expression | decay | neutralization | truncation | Thesis |
|---|-----------|-------|----------------|------------|--------|
| M1 | `signed_power(-ts_corr(high, rank(volume), 5), 0.0027)` | 4 | INDUSTRY | 0.05 | Compress the live winner #44 (Sharpe 1.27 raw); decay cuts turnover, compression lifts fitness. |
| M2 | `signed_power(-rank(ts_std_dev(high, 10)) * ts_corr(high, volume, 10), 0.0027)` | 0 | INDUSTRY | 0.08 | Vol-gated high/volume corr (#40 had best margin, low turnover); compression boosts fitness. |
| M3 | `signed_power(-ts_corr(low, rank(volume), 5), 0.0027)` | 4 | SUBINDUSTRY | 0.05 | Same divergence thesis on lows; subindustry-neutral to diversify. |
| M4 | `signed_power(rank(ts_corr(close, adv20, 10)) - rank(ts_corr(close, volume, 10)), 0.0027)` | 6 | INDUSTRY | 0.08 | Price-vs-dollar-liquidity trend minus price-vs-raw-volume trend (orthogonal structure). |
| M5 | `signed_power(-ts_corr((high + low) / 2, volume, 10) * rank(ts_std_dev(returns, 20)), 0.0027)` | 4 | SUBINDUSTRY | 0.05 | Midprice/volume divergence amplified where realized vol is high. |

Bar to submit (USA delay1): Sharpe ≥ 1.25, fitness ≥ 1.0, turnover in range,
self/prod correlation < 0.7. If fitness is close but turnover high, raise decay
(8→12); if Sharpe drops too much from compression, raise the exponent (0.0027 → 0.05).
