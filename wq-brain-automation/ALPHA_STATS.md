# Empirical alpha stats (auto-generated from ledger.jsonl)

Generated 2026-06-06 09:24:44 · 251 completed sims · 1 submitted.

Criterion: PASS = Sharpe≥1.25 & fitness≥1.0 & 0.01≤turnover≤0.70.

## Pass-rate by category (which theses clear the bar)

| category | pass | n | pass% | best fitness |
|---|---|---|---|---|
| submitted | 2 | 2 | 100% | +1.50 |
| pv_revert | 3 | 4 | 75% | +1.50 |
| ensemble | 20 | 38 | 53% | +1.55 |
| pv_mom | 3 | 71 | 4% | +1.06 |
| fund_value | 0 | 60 | 0% | +0.22 |
| mean_rev | 0 | 27 | 0% | +0.72 |
| pv_corr | 0 | 15 | 0% | +0.38 |
| disc | 0 | 12 | 0% | +0.25 |
| model_orth | 0 | 6 | 0% | +0.14 |
| model16_orth | 0 | 4 | 0% | -0.20 |
| pv_price | 0 | 3 | 0% | +0.47 |
| news_orth | 0 | 3 | 0% | -0.01 |
| model_ens | 0 | 3 | 0% | +0.62 |
| pv_vol | 0 | 2 | 0% | +0.32 |
| pv_neut | 0 | 1 | 0% | -9.00 |

## Pass-rate by settings (decay / neut / trunc)

| decay | neut | trunc | pass | n | pass% |
|---|---|---|---|---|---|
| 4 | MARKET | 0.05 | 2 | 2 | 100% |
| 0 | MARKET | 0.1 | 1 | 1 | 100% |
| 8 | SUBINDUSTRY | 0.005 | 20 | 34 | 59% |
| 8 | SUBINDUSTRY | 0.01 | 2 | 6 | 33% |
| 10 | SUBINDUSTRY | 0.01 | 2 | 23 | 9% |
| 0 | INDUSTRY | 0.08 | 1 | 18 | 6% |
| 0 | MARKET | 0.01 | 0 | 18 | 0% |
| 4 | SUBINDUSTRY | 0.01 | 0 | 15 | 0% |
| 6 | SUBINDUSTRY | 0.01 | 0 | 13 | 0% |
| 0 | SUBINDUSTRY | 0.01 | 0 | 12 | 0% |
| 20 | MARKET | 0.01 | 0 | 11 | 0% |
| 10 | MARKET | 0.01 | 0 | 11 | 0% |
| 0 | NONE | 0.05 | 0 | 11 | 0% |
| 0 | INDUSTRY | 0.01 | 0 | 11 | 0% |
| 8 | INDUSTRY | 0.05 | 0 | 10 | 0% |
| 12 | MARKET | 0.01 | 0 | 6 | 0% |
| 4 | MARKET | 0.08 | 0 | 6 | 0% |
| 10 | MARKET | 0.1 | 0 | 5 | 0% |
| 5 | SUBINDUSTRY | 0.01 | 0 | 5 | 0% |
| 0 | SECTOR | 0.01 | 0 | 5 | 0% |

## Top structures by best fitness achieved

| fitness | sharpe | turnover | settings | source | expression |
|---|---|---|---|---|---|
| +1.55 | +1.83 | 0.155 | d8/SUBINDUSTRY/0.005 | ens-LW+m16x2 | `0.4 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20` |
| +1.50 | +1.35 | 0.146 | d4/MARKET/0.05 | Kakushadze101 #32 | `scale((ts_sum(close, 7) / 7) - close) + 20 * scale(ts_corr(vwap, ts_de` |
| +1.48 | +2.22 | 0.323 | d8/SUBINDUSTRY/0.005 | ens-dualcore+m16 | `0.35 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 2` |
| +1.48 | +2.07 | 0.206 | d8/SUBINDUSTRY/0.005 | ens-LW+eps+anlrev | `0.45 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 2` |
| +1.46 | +2.20 | 0.323 | d8/SUBINDUSTRY/0.005 | ens-dual+cfeff | `0.35 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 2` |
| +1.38 | +2.15 | 0.274 | d8/SUBINDUSTRY/0.005 | ens-CMP20+comp+eps | `0.5 * rank(ts_rank(volume, 20) * (1 - ts_rank((close + high) - low, 10` |
| +1.32 | +1.60 | 0.169 | d8/SUBINDUSTRY/0.005 | ens-LW35+relval40+amom | `0.35 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 2` |
| +1.26 | +1.62 | 0.193 | d8/SUBINDUSTRY/0.005 | ens-LW+relval+amom | `0.4 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20` |
| +1.24 | +2.21 | 0.334 | d8/SUBINDUSTRY/0.005 | ens-cmp20+pead+m16 | `0.4 * rank(ts_rank(volume, 20) * (1 - ts_rank((close + high) - low, 10` |
| +1.14 | +1.38 | 0.154 | d8/SUBINDUSTRY/0.005 | ens-LW30+relval+amom | `0.3 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20` |
| +1.12 | +1.44 | 0.172 | d8/SUBINDUSTRY/0.005 | ens-LW30+relval40+pmom | `0.3 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20` |
| +1.07 | +1.89 | 0.335 | d8/SUBINDUSTRY/0.005 | ens-multidiluter | `0.5 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20` |
| +1.06 | +1.53 | 0.263 | d10/SUBINDUSTRY/0.01 | comp35-longwin | `ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20)) * (1 - t` |
| +1.05 | +1.88 | 0.311 | d8/SUBINDUSTRY/0.005 | ens-LW45+eps30+pead | `0.45 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 2` |
| +1.04 | +1.90 | 0.363 | d8/SUBINDUSTRY/0.005 | ens-longwin+peadflip | `0.6 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20` |
| +1.04 | +1.81 | 0.321 | d8/SUBINDUSTRY/0.005 | ens-LW80+eps+pead | `0.5 * rank(ts_rank(volume, 80) * (1 - ts_rank((close + high) - low, 30` |
| +1.04 | +1.38 | 0.178 | d8/SUBINDUSTRY/0.005 | ens-CMP32lo+relval+pmom | `0.3 * rank(ts_rank(volume, 32) * (1 - ts_rank((close + high) - low, 16` |
| +1.04 | +1.31 | 0.160 | d8/SUBINDUSTRY/0.005 | ens-CMP32lo+relval+amom | `0.3 * rank(ts_rank(volume, 32) * (1 - ts_rank((close + high) - low, 16` |
| +1.03 | +1.51 | 0.265 | d10/SUBINDUSTRY/0.01 | longwin35-vneut | `vector_neut(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 2` |
| +1.02 | +1.47 | 0.220 | d8/SUBINDUSTRY/0.005 | ens-CMP32+relval+pmom | `0.4 * rank(ts_rank(volume, 32) * (1 - ts_rank((close + high) - low, 16` |
| +1.01 | +1.92 | 0.335 | d8/SUBINDUSTRY/0.005 | ens-longwin+peadflip50 | `0.5 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20` |
| +1.00 | +1.59 | 0.225 | d8/SUBINDUSTRY/0.01 | ens-longwin+eps | `0.6 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20` |
| +0.99 | +1.68 | 0.299 | d6/SUBINDUSTRY/0.005 | ens-longwin+eps | `0.65 * rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 2` |
| +0.98 | +1.88 | 0.338 | d8/SUBINDUSTRY/0.01 | ens-longwin+PEAD | `rank(ts_rank(volume, 60) * (1 - ts_rank((close + high) - low, 20)) * (` |
| +0.95 | +1.48 | 0.288 | d10/SUBINDUSTRY/0.01 | comp35 w32 | `ts_rank(volume, 32) * (1 - ts_rank((close + high) - low, 16)) * (1 - t` |
